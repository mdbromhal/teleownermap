"""Negative controls: run the metrics on legitimate carriers' FRNs and report what the tool says.

Inputs (ground_truth/):
- negative_controls.csv: one row per control, with the expected top parent.
- negative_control_frns.csv: every FRN of each control, one per row (docs/decisions.md),
  drafted from current-license names and verified by the user (`verified` column).

For each FRN this reports, in all three views (documented; including unverified top matches;
with Form 602 named upstream parties counted as modeled links of 0 up to their stated share):
the known owners with their probability ranges, the unknown and public shares, entropy,
anonymity set size and control reach, and whether any owner's name contains the expected
top parent's name. It does not decide pass/fail; the pass criteria are a separate decision.
The summary also marks over-allocation (owners summing over 100%) per view, whether Form
602 proposed (P) filings were used (the C/P rule in metrics/from_db.py), and splits the
counts into FRNs with and without active licenses (inactive FRNs are included but reported
separately, docs/decisions.md).

Run `python -m teleownermap.negative_controls --db PATH` to write results/negative_controls.md.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

import duckdb

from teleownermap.api import NAME_ORDER
from teleownermap.metrics.from_db import (
    PROPOSED_LABEL,
    FilingRule,
    LicenseeResult,
    analyze_entity,
    filing_rule,
)
from teleownermap.metrics.ownership import (
    ClosedOwnershipLoopError,
    analyze_range,
    unknown_owner,
)

ROOT = Path(__file__).resolve().parents[2]
CONTROLS = ROOT / "ground_truth" / "negative_controls.csv"
FRNS = ROOT / "ground_truth" / "negative_control_frns.csv"
OUT = ROOT / "results" / "negative_controls.md"
DEFAULT_DB = ROOT / "data" / "teleownermap.duckdb"
LEGAL_FORMS = re.compile(r"\b(INC|INCORPORATED|LLC|L L C|LP|L P|CORP|CORPORATION|CO|COMPANY|AG)\b")


@dataclass(frozen=True)
class ControlFrn:
    control_id: str
    frn: str
    licensee_names: str
    expected_top_parent: str
    include: str
    verified: str
    active_licenses: int = 1
    """Active licenses at the snapshot (from the FRN table); 0 means inactive."""


def _core(name: str) -> str:
    """Uppercase, punctuation and legal form removed, for a loose 'contains' check."""
    s = re.sub(r"[^A-Z0-9& ]", " ", name.upper())
    return " ".join(LEGAL_FORMS.sub(" ", s).split())


def control_parents(controls: Path = CONTROLS) -> dict[str, str]:
    """control_id -> expected top parent, for every control in the answer key."""
    with controls.open(newline="") as f:
        return {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(f)}


def frn_parents(frns: Path = FRNS) -> dict[str, str]:
    """FRN -> expected top parent where the FRN table overrides its control's answer (e.g. a
    unit sold after the answer key was written; `parent_source` gives the evidence)."""
    with frns.open(newline="") as f:
        return {r["frn"]: r["expected_top_parent"] for r in csv.DictReader(f)
                if r["frn"] and r.get("expected_top_parent")}  # fmt: skip


def load(include: set[str], controls: Path = CONTROLS, frns: Path = FRNS) -> list[ControlFrn]:
    parents = control_parents(controls)
    out = []
    for r in csv.DictReader(frns.open()):
        if r["draft_include"] in include and r["frn"]:
            out.append(
                ControlFrn(
                    r["control_id"],
                    r["frn"],
                    r["licensee_names"],
                    r.get("expected_top_parent") or parents.get(r["control_id"], ""),
                    r["draft_include"],
                    r.get("verified", ""),
                    int(r.get("active_licenses") or 0) if "active_licenses" in r else 1,
                )
            )
    return out


def entity_names(con: duckdb.DuckDBPyConnection, ids: list[str]) -> dict[str, str]:
    """One name per entity, chosen as in `api` (NAME_ORDER), so reruns print the same name."""
    rows = con.execute(
        "SELECT entity_id, value FROM attributes "
        "WHERE name = 'name' AND value IS NOT NULL AND list_contains(?, entity_id) "
        "GROUP BY entity_id, value "
        f"QUALIFY row_number() OVER (PARTITION BY entity_id ORDER BY {NAME_ORDER}) = 1",
        [ids],
    ).fetchall()
    return dict(rows)


def snapshot_date(con: duckdb.DuckDBPyConnection) -> dt.date:
    """Latest FCC snapshot label in the database."""
    row = con.execute(
        "SELECT max(snapshot_label) FROM sources WHERE source_id LIKE 'fcc_uls_bulk/%'"
    ).fetchone()
    if not row or not row[0]:
        raise SystemExit("no FCC snapshot in the database")
    return dt.date.fromisoformat(row[0])


def named_upstream(
    con: duckdb.DuckDBPyConnection,
    nodes: list[str],
    snapshot: dt.date,
    dropped: frozenset[str] = frozenset(),
) -> dict[str, float | None]:
    """Named indirect holders and named holdings above any walked node (decision: shown, not
    counted): owner -> largest upper-bound share stated, as of the snapshot. Links the C/P
    rule drops (`dropped`) are left out."""
    rows = con.execute(
        """
        SELECT rel_id, interested_party_id, share_max FROM relationships
        WHERE list_contains(?, subject_entity_id)
          AND interest_type IN ('named_indirect_holder', 'named_holding')
          AND (filing_date IS NULL OR filing_date <= ?)
          AND (end_date IS NULL OR end_date > ?)
        """,
        [nodes, snapshot, snapshot],
    ).fetchall()
    out: dict[str, float | None] = {}
    for rel_id, owner, share in rows:
        if rel_id in dropped or owner in nodes:
            continue
        shares = [x for x in (out.get(owner), share) if x is not None]
        out[owner] = max(shares) if shares else None  # largest stated share, as before
    return out


def c_start(c: ControlFrn) -> str:
    return f"frn:{c.frn}"


def share_through(stakes: list, start: str, party: str, entity_types: dict[str, str]) -> float:
    """Upper bound of the start's ownership that flows through `party`: the party's own owner
    links are cut, so everything reaching it ends there (at itself or its unknown owner)."""
    cut = [s for s in stakes if s.owned != party]
    try:
        r = analyze_range(cut, start, entity_types)
    except ClosedOwnershipLoopError:
        return 0.0
    return max(r.probabilities.get(k, (0.0, 0.0))[1] for k in (party, unknown_owner(party)))


def _rng(lo: float, hi: float) -> str:
    return f"{lo:.0%}" if abs(hi - lo) < 0.005 else f"{lo:.0%}–{hi:.0%}"


def summarize(
    c: ControlFrn,
    res: dict[str, LicenseeResult],
    names: dict[str, str],
    upstream: dict[str, dict[str, float | None]],
    loop_names: dict[str, str] | None = None,
) -> list[str]:
    """`loop_names` names the merged entities of a view with a closed loop; it is kept apart
    from `names`, which decides which owners count as the expected parent."""
    lines = [
        f"### Control {c.control_id} · FRN {c.frn}",
        f"- Licensee: {c.licensee_names[:160]}",
        f"- Expected top parent: {c.expected_top_parent}  "
        f"(row status: {c.include}{', verified' if c.verified else ', not verified'})",
    ]
    target = _core(c.expected_top_parent)
    for view, r in res.items():
        o = r.ownership
        if o is None:
            ln = loop_names or {}
            merged = "; ".join(
                f"{ln.get(a.record, a.record)} (`{a.record}`) into "
                f"{ln.get(a.node, a.node)} (`{a.node}`), score {a.score:.3f}"
                for a in sorted(r.graph.aliases, key=lambda a: (a.node, a.record))
            )
            lines.append(
                f"- **{view}**: {len(r.graph.stakes)} links walked; closed ownership loop: "
                "every share combination keeps ownership circling between companies, so no "
                "ownership metrics for this view (the unverified matches likely merge a "
                f"company with its owner). Matches merged here: {merged or 'none'}"
            )
            continue
        known = {k: v for k, v in o.probabilities.items() if not k.startswith("unknown")}
        # Ties keep the walk's order: known_parties scores the owners printed here, so a
        # different tie-break would change which owners are scored (checked 2026-12-04).
        top = sorted(known.items(), key=lambda kv: -kv[1][1])[:5]
        hit = [k for k in known if target and target in _core(names.get(k, k))]
        named = upstream[view]
        named_hit = [k for k in named if target and target in _core(names.get(k, k))]
        lines.append(
            f"- **{view}**: {len(r.graph.stakes)} links walked; unknown {_rng(*o.unknown_share)}, "
            f"public {_rng(*o.public_share)}, entropy {o.entropy_bits[0]:.2f}–"
            f"{o.entropy_bits[1]:.2f} bits, anonymity set {o.anonymity_set_size[0]}–"
            f"{o.anonymity_set_size[1]}; expected parent reached by the equity walk: "
            f"{'yes' if hit else 'no'}; named upstream: {'yes' if named_hit else 'no'}"
        )
        if o.overallocated:
            lines.append(
                f"  - over-allocated (owners summed over 100%): "
                f"{', '.join(names.get(k, k) for k in o.overallocated[:5])}"
            )
        for k, (lo, hi) in top:
            lines.append(f"  - {names.get(k, k)} (`{k}`): {_rng(lo, hi)}")
        if named:
            shown = sorted(
                named.items(), key=lambda kv: (-(kv[1] or 0), names.get(kv[0], kv[0]), kv[0])
            )[:6]
            lines.append(
                "  - named upstream (not counted): "
                + ", ".join(
                    f"{names.get(k, k)} (≤{s:.0%})" if s is not None else names.get(k, k)
                    for k, s in shown
                )
            )
        if r.control:
            ctl = ", ".join(
                f"{names.get(k, k)} ({h} hops)"
                for k, h in sorted(
                    r.control.items(), key=lambda kv: (kv[1], names.get(kv[0], kv[0]), kv[0])
                )[:5]
            )
            lines.append(f"  - control reach: {ctl}")
        for n in r.graph.notes[:3]:
            lines.append(f"  - note: {n}")
    return lines


def proposed_use(res: dict[str, LicenseeResult], start: str, rule: FilingRule) -> str:
    """Where Form 602 proposed (P) filings feed this FRN's results: "licensee" (the licensee
    has only P filings), "documented" (some walked link in the documented view comes from
    one), "named-upstream only" (only the named-upstream view's modeled links), or "no"."""
    if start in rule.p_only_filers:
        return "licensee"

    def uses(view: str) -> bool:
        stakes = res[view].graph.stakes if view in res else []
        return any(PROPOSED_LABEL in n for st in stakes for n in st.notes)

    if uses("documented"):
        return "documented"
    if uses("named_upstream"):
        return "named-upstream only"
    return "no"


def _counts(summary: list[tuple], label: str) -> str:
    n = len(summary)
    return (
        f"{label}: {n} FRNs. Parent reached by the documented equity walk: "
        f"{sum(r[5] == 'yes' for r in summary)}; named upstream (documented view): "
        f"{sum(r[6] == 'yes' for r in summary)}; reached in the named-upstream view: "
        f"{sum(r[7] == 'yes' for r in summary)}; over-allocated (documented / named-upstream): "
        f"{sum(r[10] == 'yes' for r in summary)} / {sum(r[11] == 'yes' for r in summary)}; "
        f"proposed (P) filings used: {sum(r[12] != 'no' for r in summary)} "
        f"({sum(r[12] == 'licensee' for r in summary)} for the licensee itself, "
        f"{sum(r[12] == 'documented' for r in summary)} in the documented view, "
        f"{sum(r[12] == 'named-upstream only' for r in summary)} only in the named-upstream view)."
    )


def run(
    con: duckdb.DuckDBPyConnection,
    rows: list[ControlFrn],
    snapshot: dt.date,
    controls: dict[str, str] | None = None,
) -> str:
    out = [
        "# Negative controls",
        "",
        f"Snapshot {snapshot}. Generated by `python -m teleownermap.negative_controls`. "
        "Rows come from `ground_truth/negative_control_frns.csv`; pass/fail criteria are "
        "not applied here.",
        "",
    ]
    summary = []
    rule = filing_rule(con)
    for c in rows:
        start = f"frn:{c.frn}"
        if not con.execute("SELECT 1 FROM entities WHERE entity_id = ?", [start]).fetchone():
            out += [f"### Control {c.control_id} · FRN {c.frn}", "- not in the database", ""]
            continue
        # A closed loop in the unverified view is reported, not raised (user, 2026-12-04).
        res = analyze_entity(con, start, snapshot, rule=rule, loop_views=("unverified",))
        ids, upstream, loop_ids = {start}, {}, set()
        for view, r in res.items():
            nodes = sorted(
                {start} | {s.owner for s in r.graph.stakes} | {a.record for a in r.graph.aliases}
            )
            upstream[view] = named_upstream(con, nodes, snapshot, rule.dropped)
            owners = set(r.ownership.probabilities) if r.ownership else set()
            if r.ownership is None:
                loop_ids |= {x for a in r.graph.aliases for x in (a.record, a.node)}
            ids |= owners | set(r.control) | set(upstream[view])
        # "Reached in the named-upstream view" checks every walked owner's name, so all of
        # them need one (before 2026-12-04 only printed owners were named, missing 4 FRNs).
        ids |= {st.owner for st in res["named_upstream"].graph.stakes}
        names = entity_names(con, sorted(ids))
        # Separate lookup, so the loop message never decides which owners count as the
        # parent (it did on variant B before the line above existed; 2026-12-04).
        loop_names = entity_names(con, sorted(loop_ids)) if loop_ids else {}
        out += summarize(c, res, names, upstream, loop_names) + [""]
        d, m = res["documented"].ownership, res["named_upstream"].ownership
        target = _core(c.expected_top_parent)

        def hit(keys, target=target, names=names) -> bool:
            return any(target and target in _core(names.get(k, k)) for k in keys)

        g = res["named_upstream"].graph
        parents = sorted({st.owner for st in g.stakes if hit([st.owner])})
        ends = {pid: share_through(g.stakes, c_start(c), pid, g.entity_types) for pid in parents}
        reached_m = [p for p in parents if ends[p] > 0]
        summary.append(
            (
                c.control_id,
                c.frn,
                len(res["documented"].graph.stakes),
                _rng(*d.unknown_share),
                d.anonymity_set_size[1],
                "yes" if hit(d.probabilities) else "no",
                "yes" if hit(upstream["documented"]) else "no",
                "yes" if reached_m else "no",
                _rng(*m.unknown_share),
                max((ends[p] for p in reached_m), default=0.0),
                "yes" if d.overallocated else "no",
                "yes" if m.overallocated else "no",
                proposed_use(res, start, rule),
                "active" if c.active_licenses > 0 else "inactive",
            )
        )
    n = len(summary)
    active = [r for r in summary if r[13] == "active"]
    inactive = [r for r in summary if r[13] == "inactive"]
    counts = [
        f"FRNs run: {n}. Expected parent reached by the documented equity walk: "
        f"{sum(r[5] == 'yes' for r in summary)}; named upstream (documented view): "
        f"{sum(r[6] == 'yes' for r in summary)}; reached in the named-upstream view: "
        f"{sum(r[7] == 'yes' for r in summary)}.",
        "",
        "- " + _counts(active, "Active FRNs (active licenses at the snapshot)"),
        "- " + _counts(inactive, "Inactive FRNs (no active licenses; their records may be old)"),
        "",
    ]
    if controls is not None:
        run_ids = {c.control_id for c in rows}
        empty = [f"{cid} ({p})" for cid, p in controls.items() if cid not in run_ids]
        if empty:
            counts += [f"Controls with no FRNs run: {', '.join(empty)}.", ""]
    table = [
        "| Control | FRN | Links walked | Unknown share | Max anonymity set "
        "| Parent reached | Parent named upstream | Reached (named-upstream view) "
        "| Unknown (named-upstream view) | Parent's max probability (named-upstream view) "
        "| Over-allocated (documented) | Over-allocated (named-upstream) "
        "| Proposed (P) filing used | Activity |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    table += [
        "| " + " | ".join(f"{x:.0%}" if isinstance(x, float) else str(x) for x in row) + " |"
        for row in summary
    ]
    return "\n".join(
        out[:4]
        + ["## Summary", "", *counts]
        + [
            "Columns 3–7 are the documented view; the last three the named-upstream view, "
            "whose named links are modeled (0 up to the stated share). Its parent share is "
            "the largest upper bound among the walk's endpoints at the parent (the parent, "
            "its unknown owner or its public shareholders). Over-allocated: some walked "
            "company's owners sum over 100% at the high end and were scaled down together. "
            'Proposed (P) filing used: "licensee" if the licensee has only proposed Form 602 '
            'filings (deal may not have closed); "documented" if a documented-view link comes '
            'from one; "named-upstream only" if only the named-upstream view\'s modeled links '
            "do.",
            "",
        ]
        + [*table, "", "## Details", "", *out[4:]]
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    p.add_argument(
        "--snapshot",
        type=dt.date.fromisoformat,
        help="date to evaluate at (default: latest FCC snapshot in the database)",
    )
    p.add_argument(
        "--include",
        default="yes",
        help="comma-separated draft_include values to run (default: yes)",
    )
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args(argv)
    con = duckdb.connect(str(a.db), read_only=True)
    rows = load(set(a.include.split(",")))
    text = run(con, rows, a.snapshot or snapshot_date(con), control_parents())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text + "\n")
    print(f"wrote {a.out} ({len(rows)} FRNs)")


if __name__ == "__main__":
    main()

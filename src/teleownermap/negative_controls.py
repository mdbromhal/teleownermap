"""Negative controls: run the metrics on legitimate carriers' FRNs and report what the tool says.

Inputs (ground_truth/):
- negative_controls.csv: one row per control, with the expected top parent.
- negative_control_frns.csv: every FRN of each control, one per row (docs/decisions.md),
  drafted from current-license names and verified by the user (`verified` column).

For each FRN this reports, in both views (documented; including unverified top matches):
the known owners with their probability ranges, the unknown and public shares, entropy,
anonymity set size and control reach, and whether any owner's name contains the expected
top parent's name. It does not decide pass/fail; the pass criteria are a separate decision.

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

from teleownermap.metrics.from_db import LicenseeResult, analyze_entity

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


def _core(name: str) -> str:
    """Uppercase, punctuation and legal form removed, for a loose 'contains' check."""
    s = re.sub(r"[^A-Z0-9& ]", " ", name.upper())
    return " ".join(LEGAL_FORMS.sub(" ", s).split())


def load(include: set[str], controls: Path = CONTROLS, frns: Path = FRNS) -> list[ControlFrn]:
    parents = {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(controls.open())}
    out = []
    for r in csv.DictReader(frns.open()):
        if r["draft_include"] in include and r["frn"]:
            out.append(
                ControlFrn(
                    r["control_id"],
                    r["frn"],
                    r["licensee_names"],
                    parents.get(r["control_id"], ""),
                    r["draft_include"],
                    r.get("verified", ""),
                )
            )
    return out


def entity_names(con: duckdb.DuckDBPyConnection, ids: list[str]) -> dict[str, str]:
    rows = con.execute(
        "SELECT entity_id, mode(value) FROM attributes "
        "WHERE name = 'name' AND list_contains(?, entity_id) GROUP BY 1",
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
    con: duckdb.DuckDBPyConnection, nodes: list[str], snapshot: dt.date
) -> dict[str, float | None]:
    """Named indirect holders and named holdings above any walked node (decision: shown, not
    counted): owner -> largest upper-bound share stated, as of the snapshot."""
    rows = con.execute(
        """
        SELECT interested_party_id, max(share_max) FROM relationships
        WHERE list_contains(?, subject_entity_id)
          AND interest_type IN ('named_indirect_holder', 'named_holding')
          AND (filing_date IS NULL OR filing_date <= ?)
          AND (end_date IS NULL OR end_date > ?)
        GROUP BY 1
        """,
        [nodes, snapshot, snapshot],
    ).fetchall()
    return {o: s for o, s in rows if o not in nodes}


def _rng(lo: float, hi: float) -> str:
    return f"{lo:.0%}" if abs(hi - lo) < 0.005 else f"{lo:.0%}–{hi:.0%}"


def summarize(
    c: ControlFrn,
    res: dict[str, LicenseeResult],
    names: dict[str, str],
    upstream: dict[str, dict[str, float | None]],
) -> list[str]:
    lines = [
        f"### Control {c.control_id} · FRN {c.frn}",
        f"- Licensee: {c.licensee_names[:160]}",
        f"- Expected top parent: {c.expected_top_parent}  "
        f"(row status: {c.include}{', verified' if c.verified else ', not verified'})",
    ]
    target = _core(c.expected_top_parent)
    for view, r in res.items():
        o = r.ownership
        known = {k: v for k, v in o.probabilities.items() if not k.startswith("unknown")}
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
            shown = sorted(named.items(), key=lambda kv: -(kv[1] or 0))[:6]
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
                for k, h in sorted(r.control.items(), key=lambda kv: kv[1])[:5]
            )
            lines.append(f"  - control reach: {ctl}")
        for n in r.graph.notes[:3]:
            lines.append(f"  - note: {n}")
    return lines


def run(con: duckdb.DuckDBPyConnection, rows: list[ControlFrn], snapshot: dt.date) -> str:
    out = [
        "# Negative controls",
        "",
        f"Snapshot {snapshot}. Generated by `python -m teleownermap.negative_controls`. "
        "Rows come from `ground_truth/negative_control_frns.csv`; pass/fail criteria are "
        "not applied here.",
        "",
    ]
    summary = []
    for c in rows:
        start = f"frn:{c.frn}"
        if not con.execute("SELECT 1 FROM entities WHERE entity_id = ?", [start]).fetchone():
            out += [f"### Control {c.control_id} · FRN {c.frn}", "- not in the database", ""]
            continue
        res = analyze_entity(con, start, snapshot)
        ids, upstream = {start}, {}
        for view, r in res.items():
            nodes = sorted(
                {start} | {s.owner for s in r.graph.stakes} | {a.record for a in r.graph.aliases}
            )
            upstream[view] = named_upstream(con, nodes, snapshot)
            ids |= set(r.ownership.probabilities) | set(r.control) | set(upstream[view])
        names = entity_names(con, sorted(ids))
        out += summarize(c, res, names, upstream) + [""]
        d = res["documented"].ownership
        target = _core(c.expected_top_parent)
        reached = any(target and target in _core(names.get(k, k)) for k in d.probabilities)
        named = any(target and target in _core(names.get(k, k)) for k in upstream["documented"])
        summary.append(
            (
                c.control_id,
                c.frn,
                len(res["documented"].graph.stakes),
                _rng(*d.unknown_share),
                d.anonymity_set_size[1],
                "yes" if reached else "no",
                "yes" if named else "no",
            )
        )
    table = [
        "| Control | FRN | Links walked | Unknown share | Max anonymity set "
        "| Parent reached | Parent named upstream |",
        "|---|---|---|---|---|---|---|",
    ]
    table += ["| " + " | ".join(str(x) for x in row) + " |" for row in summary]
    return "\n".join(
        out[:4] + ["## Summary (documented view)", "", *table, "", "## Details", "", *out[4:]]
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
    text = run(con, rows, a.snapshot or snapshot_date(con))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text + "\n")
    print(f"wrote {a.out} ({len(rows)} FRNs)")


if __name__ == "__main__":
    main()

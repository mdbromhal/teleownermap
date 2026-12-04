"""Held-out case-study reconstruction (P1, P2, P10–P12): hand-built graphs and a tool run.

Scored as a hybrid (decisions 2026-11-23 and 2026-12-04):

- Hand-built graphs in ground_truth/graphs/held_out/: the "disclosed" view (companies' own
  filings and publications) against the "full" view (plus hidden links from court, DOJ and SEC
  documents) at each case's snapshot date, as for the development cases.
- Tool run on the FCC data (P1, P2 only; P10–P12 have no FCC data): what the tool shows for
  each licensee from the bulk files alone (no court documents are loaded) at the database's
  snapshot, as a four-item checklist per licensee:
  (a) U.S. Cellular / TDS reached as an owner (share of the licensee flowing through them);
  (b) the disclosed controller (Vail for P1, DiNardo for P2) shown, as controller or owner;
  (c) DiNardo shown across the P2 partnerships (case level);
  (d) the equity/control mismatch shown: the disclosed controller has control while U.S.
      Cellular carries more of the equity than the controller does.
  The bulk file holds only each filer's newest filing, so this run uses present-day filings,
  not the case dates.

    python -m teleownermap.case_study [--db PATH] [--no-db] [--out PATH]

Writes results/case_study.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap import ground_truth as gt
from teleownermap.metrics.from_db import VIEWS, LicenseeResult, analyze_entity, filing_rule
from teleownermap.metrics.ownership import unknown_owner
from teleownermap.negative_controls import (
    DEFAULT_DB,
    ROOT,
    entity_names,
    share_through,
    snapshot_date,
)

HELD_OUT = gt.DEFAULT_DIR / "held_out"
OUT = ROOT / "results" / "case_study.md"

# Entity IDs confirmed by the records' own names (2026-12-04): frn:0004372322 carries
# "United States Cellular Corporation" and "Array Digital Infrastructure, Inc."; frn:0004943528
# carries "Telephone and Data Systems, Inc." variants.
US_CELLULAR = "frn:0004372322"
TDS = "frn:0004943528"
VAIL = "frn:0024274771"
DINARDO = "frn:0012863643"


@dataclass(frozen=True)
class Licensee:
    case: str
    entity_id: str
    label: str
    controller: str  # the disclosed controller's entity ID


# FCC records found by library search for the case licensees (two FRNs each where the
# licensee filed under two).
LICENSEES = [
    Licensee("P1", "frn:0023909104", "Advantage Spectrum, L.P.", VAIL),
    Licensee("P1", "frn:0024393464", "Advantage Spectrum, L.P. (second FRN)", VAIL),
    Licensee("P2", "frn:0012184834", "Carroll Wireless, L.P.", DINARDO),
    Licensee("P2", "frn:0003930401", "Carroll Wireless, LP (second FRN)", DINARDO),
    Licensee("P2", "frn:0015019003", "Barat Wireless, L.P.", DINARDO),
    Licensee("P2", "frn:0017169327", "King Street Wireless, L.P.", DINARDO),
]


@dataclass
class Check:
    licensee: Licensee
    view: str
    links: int
    us_cellular: float  # upper bound of the licensee's ownership flowing through U.S. Cellular
    tds: float
    controller_control: int | None  # hops, if the disclosed controller has control
    controller_share: float  # upper bound of the controller's ownership
    dinardo: bool  # DiNardo shown as owner or controller
    notes: list[str] = field(default_factory=list)

    @property
    def a(self) -> bool:
        return self.us_cellular > 0

    @property
    def b(self) -> bool:
        return self.controller_control is not None or self.controller_share > 0

    @property
    def d(self) -> bool:
        return self.controller_control is not None and self.us_cellular > self.controller_share


def check(lic: Licensee, view: str, r: LicenseeResult) -> Check:
    g = r.graph
    probs = r.ownership.probabilities

    def top(party: str) -> float:
        return max(probs.get(k, (0.0, 0.0))[1] for k in (party, unknown_owner(party)))

    return Check(
        licensee=lic,
        view=view,
        links=len(g.stakes),
        us_cellular=share_through(g.stakes, lic.entity_id, US_CELLULAR, g.entity_types),
        tds=share_through(g.stakes, lic.entity_id, TDS, g.entity_types),
        controller_control=r.control.get(lic.controller),
        controller_share=top(lic.controller),
        dinardo=DINARDO in r.control or top(DINARDO) > 0,
    )


def tool_run(con: duckdb.DuckDBPyConnection) -> tuple[dt.date, list[Check]]:
    snapshot = snapshot_date(con)
    rule = filing_rule(con)
    checks = []
    for lic in LICENSEES:
        res = analyze_entity(con, lic.entity_id, snapshot, rule=rule)
        checks += [check(lic, view, res[view]) for view in VIEWS]
    return snapshot, checks


def _yn(v: bool) -> str:
    return "yes" if v else "no"


def _p(x: float) -> str:
    return f"{x:.0%}"


def checklist_md(snapshot: dt.date, checks: list[Check], names: dict[str, str]) -> list[str]:
    out = [
        "## Tool run on the FCC data (P1, P2)",
        "",
        f"Snapshot {snapshot} (the database's newest FCC files; the bulk file holds only each "
        "filer's newest filing, so this is present-day data, not the case dates). No court "
        "document is loaded, so the owner-revealing documents are hidden by construction.",
        "",
        f"U.S. Cellular = `{US_CELLULAR}` ({names.get(US_CELLULAR, '?')}); TDS = `{TDS}` "
        f"({names.get(TDS, '?')}). Shares are upper bounds of the licensee's ownership flowing "
        "through the party. (a) U.S. Cellular reached; (b) disclosed controller shown; "
        "(d) mismatch: the disclosed controller has control while U.S. Cellular carries more "
        "equity than the controller.",
        "",
        "| Case | Licensee | View | Links | Through U.S. Cellular | Through TDS | (a) | "
        "Disclosed controller | Controller's control (hops) | Controller's share | (b) | (d) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in checks:
        lic = c.licensee
        hops = "—" if c.controller_control is None else str(c.controller_control)
        out.append(
            f"| {lic.case} | {lic.label} (`{lic.entity_id}`) | {c.view} | {c.links} | "
            f"{_p(c.us_cellular)} | {_p(c.tds)} | {_yn(c.a)} | "
            f"{names.get(lic.controller, lic.controller)} | {hops} | "
            f"{_p(c.controller_share)} | {_yn(c.b)} | {_yn(c.d)} |"
        )
    p2 = [c for c in checks if c.licensee.case == "P2"]
    out += ["", "### (c) DiNardo across the P2 partnerships", ""]
    for view in VIEWS:
        shown = sorted({c.licensee.label for c in p2 if c.view == view and c.dinardo})
        total = len({c.licensee.label for c in p2})
        out.append(f"- {view}: {len(shown)} of {total} P2 licensee records"
                   + (f" ({'; '.join(shown)})" if shown else ""))  # fmt: skip
    out += ["", "### Summary per view (licensee records)", "",
            "| View | (a) U.S. Cellular reached | (b) disclosed controller shown | "
            "(d) mismatch shown |", "|---|---|---|---|"]  # fmt: skip
    for view in VIEWS:
        cs = [c for c in checks if c.view == view]
        out.append(f"| {view} | {sum(c.a for c in cs)} of {len(cs)} | "
                   f"{sum(c.b for c in cs)} of {len(cs)} | {sum(c.d for c in cs)} of "
                   f"{len(cs)} |")  # fmt: skip
    return out + [""]


def report(con: duckdb.DuckDBPyConnection | None, graphs_dir: Path = HELD_OUT) -> str:
    hand = gt.report(graphs_dir, title="Held-out case results",
                     command="python -m teleownermap.case_study")  # fmt: skip
    head, _, body = hand.partition("\n## ")
    out = [head.rstrip(), ""]
    if con is not None:
        snapshot, checks = tool_run(con)
        names = entity_names(con, [US_CELLULAR, TDS, VAIL, DINARDO])
        out += checklist_md(snapshot, checks, names)
    out += ["# Hand-built graphs: disclosed vs full view", "",
            "Each case at its own snapshot date (ground_truth/graphs/held_out/cases.csv). "
            "P10 and P11 use only user-verified hops; the unopened DOJ/SEC hops are gaps "
            "(decision 2026-12-04).", "", "## " + body]  # fmt: skip
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    p.add_argument("--no-db", action="store_true", help="hand-built graphs only")
    p.add_argument("--out", type=Path, default=OUT, help=f"report path (default: {OUT})")
    args = p.parse_args(argv)
    con = None if args.no_db else duckdb.connect(str(args.db), read_only=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(con))
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

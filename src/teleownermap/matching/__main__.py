"""Entity matching.

    python -m teleownermap.matching run [--only org_fcc org_gleif person_fcc]
    python -m teleownermap.matching sample [--n 200]   # draw the hand-labeling sample once
    python -m teleownermap.matching label              # label pairs (resumable)
    python -m teleownermap.matching label --review     # round two: unsure and skipped pairs
    python -m teleownermap.matching evaluate           # writes results/match_eval.md
    python -m teleownermap.matching timing MATCH_ID (--auction ID | --service CODE)
                                           [--types form_175_filing ...]

All take --db (default data/teleownermap.duckdb). For a merged variant, `run --model-dir DIR`
saves the models elsewhere and `evaluate --out PATH` writes the report elsewhere (defaults:
results/ and results/match_eval.md); `evaluate --rescore` places each labeled pair by the
database's own scores rather than the stratum it was drawn from.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from teleownermap.ground_truth import DEFAULT_DIR, load_cases, load_links
from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.matching import label, shared
from teleownermap.matching.names import normalize_company, normalize_person
from teleownermap.matching.prepare import build_inputs, latest_gleif_sources
from teleownermap.matching.run import run_all
from teleownermap.metrics.from_db import group_by_license, match_timing
from teleownermap.metrics.timing import SMALL_GROUP
from teleownermap.schema import connect

RESULTS = Path(__file__).resolve().parents[3] / "results"


def dev_case_entities(con) -> list[str]:
    """FRN entities whose normalized name equals a development-case party's name."""
    cores = set()
    for case in load_cases():
        for link in load_links(DEFAULT_DIR / f"{case.case}.csv"):
            for name, etype in ((link.owner, link.owner_type), (link.owned, link.owned_type)):
                if etype == "person":
                    cores.add(normalize_person(name))
                else:
                    cores.add(normalize_company(name)[0])
    cores.discard(None)
    rows = con.execute(
        "SELECT DISTINCT entity_id FROM match_input_fcc_org WHERE list_contains(?, name_core) "
        "UNION SELECT DISTINCT entity_id FROM match_input_fcc_person "
        "WHERE list_contains(?, name_core)",
        [sorted(cores), sorted(cores)],
    ).fetchall()
    return [e for (e,) in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "sample", "label", "evaluate", "timing"))
    parser.add_argument("match_id", nargs="?", help="for timing: the match link")
    parser.add_argument("--db", type=Path, default=DEFAULT_DATA_DIR / "teleownermap.duckdb")
    parser.add_argument("--only", nargs="*", help="runs to train (default: all)")
    parser.add_argument("--n", type=int, default=200, help="sample size")
    parser.add_argument("--auction", help="timing: compare with this auction's licensees")
    parser.add_argument("--service", help="timing: compare with this radio service's licensees")
    parser.add_argument("--types", nargs="*", help="timing: event types (default: all)")
    parser.add_argument(
        "--review", action="store_true", help="label: only the pairs answered unsure or skipped"
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=RESULTS,
        help="run: where to save the models (default: results/)",
    )
    parser.add_argument(
        "--rescore",
        action="store_true",
        help="evaluate: place labeled pairs by this database's own scores",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=RESULTS / "match_eval.md",
        help="evaluate: report path (default: results/match_eval.md)",
    )
    args = parser.parse_args()
    con = connect(args.db)
    if args.command == "run":
        start = time.monotonic()
        sources = latest_gleif_sources(con)
        counts = build_inputs(con, gleif_lei2=sources["lei2"] if sources else None)
        print(f"inputs: {counts} ({time.monotonic() - start:.0f} s)")
        report = run_all(con, args.only, model_dir=args.model_dir)
        print(json.dumps(report, indent=2))
        print(f"shared contact details: {shared.build(con)}")
        print(f"matching done in {time.monotonic() - start:.0f} s")
    elif args.command == "sample":
        if label.LABELS_PATH.exists():
            raise SystemExit(f"{label.LABELS_PATH} exists; the sample is drawn only once")
        rows = label.draw_sample(con, args.n, extra_entities=dev_case_entities(con))
        label.write_labels(rows)
        print(f"wrote {len(rows)} pairs to {label.LABELS_PATH}")
    elif args.command == "label":
        label.label_cli(con, review=args.review)
    elif args.command == "timing":
        if not args.match_id or not (args.auction or args.service):
            raise SystemExit("timing needs MATCH_ID and --auction or --service")
        group = group_by_license(con, auction=args.auction, service=args.service)
        try:
            res = match_timing(con, args.match_id, group, args.types)
        except KeyError as err:
            raise SystemExit(f"Unknown match id: {args.match_id}") from err
        if res is None:
            print("No events to compare for this pair in this group.")
        else:
            print(
                f"Closest events {res.days} days apart; {res.percentile:.1f}% of other pairs "
                f"in the group were as close or closer ({res.entities} entities, "
                f"{res.comparisons} pairs{', sampled' if res.sampled else ''})."
            )
            if res.small_group:
                print(
                    f"Small group: fewer than {SMALL_GROUP} entities, so this percentile "
                    "is unreliable."
                )
            print(res.caveat)
            print("Timing is shown as evidence only; it never changes match scores or metrics.")
    else:
        report = label.evaluate(con, rescore=args.rescore)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report)
        print(report)
    con.close()


if __name__ == "__main__":
    main()

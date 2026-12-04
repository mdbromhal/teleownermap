"""Precision of the staging-file name links (NANP and RMD) from the user's hand labels.

Reads `ground_truth/staging_match_labels.csv` (format posted by U1 in docs/coordination.md)
and prints, per sample, precision = same / (same + different) with a Wilson 95% interval,
"unsure" left out as in results/match_eval.md, plus a worst case counting "unsure" as
different (decision 2026-12-04). Each sample is a simple random sample, so no weighting.

A sample's numbers are shown only once every row in it has a label; before that, only a
progress count (no override), so nothing is seen mid-labeling.

    python -m teleownermap.matching.staging_eval [--labels PATH]
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

from teleownermap.matching.label import wilson

ROOT = Path(__file__).resolve().parents[3]
LABELS = ROOT / "ground_truth" / "staging_match_labels.csv"
COLUMNS = ["sample", "pair_id", "left_id", "right_id", "right_source", "score", "exact_name",
           "label", "note", "labeled_at"]  # fmt: skip
VALID = {"", "same", "different", "unsure"}
SAMPLES = {
    "nanp": "NANP exact-cleaned-name links",
    "rmd": "RMD → FCC/GLEIF links, rank 1, score ≥ 0.9",
}
NOTES = {
    "nanp": "Sampling: 30 linked OCNs drawn at random, then one of each OCN's exact-name "
    "partners at random (seed 1204), so this is per-OCN precision: OCNs with many "
    "partners count once.",
}


@dataclass
class Result:
    sample: str
    total: int
    same: int
    different: int
    unsure: int

    @property
    def labeled(self) -> int:
        return self.same + self.different + self.unsure

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.labeled == self.total


def read(path: Path = LABELS) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise SystemExit(f"{path}: unexpected header {reader.fieldnames}")
        rows = list(reader)
    seen = set()
    for r in rows:
        if r["label"] not in VALID:
            raise SystemExit(f"{path}: {r['pair_id']} has unknown label {r['label']!r}")
        if r["pair_id"] in seen:
            raise SystemExit(f"{path}: duplicate pair_id {r['pair_id']}")
        seen.add(r["pair_id"])
    return rows


def evaluate(rows: list[dict[str, str]]) -> dict[str, Result]:
    out: dict[str, Result] = {}
    for r in rows:
        res = out.setdefault(r["sample"], Result(r["sample"], 0, 0, 0, 0))
        res.total += 1
        if r["label"]:
            setattr(res, r["label"], getattr(res, r["label"]) + 1)
    return out


def _rate(k: int, n: int) -> str:
    if n == 0:
        return "— (no rows)"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} (95% CI {lo:.0%}–{hi:.0%})"


def section(r: Result) -> list[str]:
    """Bullet lines for one sample (also used by the RMD and NANP reports)."""
    if not r.complete:
        return [f"- {r.labeled}/{r.total} labeled; precision is shown once all are."]
    lines = [
        f"- Labeled: {r.total} (same {r.same}, different {r.different}, unsure {r.unsure})",
        f"- Precision (unsure left out): {_rate(r.same, r.same + r.different)}",
        f"- Worst case (unsure counted as different): {_rate(r.same, r.total)}",
    ]
    if r.sample in NOTES:
        lines.append(f"- {NOTES[r.sample]}")
    return lines + ["- All other links in the staging file stay unverified."]


def report(results: dict[str, Result]) -> str:
    lines = ["# Staging link precision (hand labels)", ""]
    order = [s for s in SAMPLES if s in results] + sorted(set(results) - set(SAMPLES))
    for name in order:
        lines += [f"## {SAMPLES.get(name, name)} (`{name}`)", *section(results[name]), ""]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--labels", type=Path, default=LABELS)
    a = p.parse_args(argv)
    if not a.labels.exists():
        raise SystemExit(f"{a.labels} not found (the labeler creates it)")
    print(report(evaluate(read(a.labels))), end="")


if __name__ == "__main__":
    main()

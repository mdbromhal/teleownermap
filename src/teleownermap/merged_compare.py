"""Compare the paper tables of the current results with the NANP/RMD merge variants.

Decided 2026-12-04 (docs/decisions.md): variant A loads the existing staging links into a
copy of the database, variant B reruns all matching in another copy; both are reported
next to the current numbers. Every number the paper reports is in `paper_tables.md`, so
this compares those tables cell by cell (and each table's notes), per variant against the
baseline: the current database rerun with the same code (`results/merged_current/`), so
that a difference comes from the merge and not from a code change since the committed
reports were made.

    python -m teleownermap.merged_compare [--current results/merged_current]
        [--a results/merged_a] [--b results/merged_b] [--out results/merged_vs_current.md]
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
OUT = RESULTS / "merged_vs_current.md"


@dataclass
class PaperTable:
    label: str
    caption: str
    header: list[str]
    rows: list[list[str]]
    notes: list[str] = field(default_factory=list)


def parse(text: str) -> dict[str, PaperTable]:
    """{label: table} from a `paper_tables.md` (## caption, `label`, table, *notes*)."""
    out: dict[str, PaperTable] = {}
    cur: PaperTable | None = None
    caption = ""
    for line in text.splitlines():
        if line.startswith("## "):
            caption, cur = line[3:], None
        elif line.startswith("`tab:") and line.endswith("`"):
            cur = PaperTable(line.strip("`"), caption, [], [])
            out[cur.label] = cur
        elif cur is not None and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not cur.header:
                cur.header = cells
            elif not all(set(c) <= set("-: ") for c in cells):
                cur.rows.append(cells)
        elif cur is not None and line.startswith("*") and line.endswith("*"):
            cur.notes.append(line.strip("*"))
    return out


@dataclass
class Diff:
    table: str
    row: str
    column: str
    values: dict[str, str]  # variant -> value ("" when missing)


def _keyed(t: PaperTable) -> dict[str, list[str]]:
    """Rows by identity: the first cell, or the first two cells when the first repeats in
    the table (e.g. a case with several licensees)."""
    firsts = [r[0] for r in t.rows]
    two = len(set(firsts)) < len(firsts) and len(t.header) > 1
    return {(" / ".join(r[:2]) if two else r[0]): r for r in t.rows}


def compare(tables: dict[str, dict[str, PaperTable]]) -> tuple[list[Diff], list[str]]:
    """Cells (and notes) that differ between the variants; tables found identical."""
    names = list(tables)
    base = tables[names[0]]
    diffs: list[Diff] = []
    same: list[str] = []
    for label, t in base.items():
        before = len(diffs)
        others = {n: tables[n].get(label) for n in names}
        keyed = {n: (_keyed(o) if o else {}) for n, o in others.items()}
        keys = list(dict.fromkeys(k for n in names for k in keyed[n]))
        for k in keys:
            for i, col in enumerate(t.header):
                vals = {n: (keyed[n][k][i] if k in keyed[n] and i < len(keyed[n][k]) else "")
                        for n in names}  # fmt: skip
                if len(set(vals.values())) > 1:
                    diffs.append(Diff(label, k, col, vals))
        for i in range(max(len(o.notes) if o else 0 for o in others.values())):
            vals = {n: (o.notes[i] if o and i < len(o.notes) else "") for n, o in others.items()}
            if len(set(vals.values())) > 1:
                diffs.append(Diff(label, "(table note)", "", vals))
        if len(diffs) == before:
            same.append(label)
    return diffs, same


def _rel(p: Path) -> Path:
    return p.relative_to(ROOT) if p.is_relative_to(ROOT) else p


VERSIONS = {"current": "merged_current", "A": "merged_a", "B": "merged_b"}
_CANDIDATES = re.compile(r"([\d,]+) stored \"possibly same\" match candidates")
_PREC = re.compile(r"^(\d+)% \((\d+)%–(\d+)%; (\d+) labeled\)")


def merge_facts(results: Path = RESULTS) -> dict | None:
    """Per version: database counts and match accuracy from its `paper_tables.md`, plus the
    paper tables identical in all versions; None until all three folders have tables."""
    folders = {v: results / d for v, d in VERSIONS.items()}
    if not all((f / "paper_tables.md").exists() for f in folders.values()):
        return None
    tables = {v: parse((f / "paper_tables.md").read_text()) for v, f in folders.items()}
    out: dict = {"versions": {}}
    for v, t in tables.items():
        data, match = t["tab:data"], t["tab:match"]
        records = {r[0]: r[2] for r in data.rows}
        gleif = next(n for k, n in records.items() if k.startswith("GLEIF"))
        nanp = next(n for k, n in records.items() if k.startswith("NANPA"))
        m = _CANDIDATES.search(" ".join(data.notes))
        runs = {}
        for r in match.rows:
            pm = _PREC.match(r[1])
            if not pm:
                raise ValueError(f"tab:match ({v}): unexpected precision cell {r[1]!r}")
            runs[r[0]] = {"precision": r[1], "p": int(pm.group(1)) / 100,
                          "lo": int(pm.group(2)) / 100, "hi": int(pm.group(3)) / 100,
                          "n": int(pm.group(4)), "links": r[2]}  # fmt: skip
        out["versions"][v] = {"gleif": gleif, "nanp_in_db": "staging" not in nanp,
                              "candidates": m.group(1) if m else "", "runs": runs}  # fmt: skip
    _, same = compare({v: {k: x for k, x in t.items() if k != "tab:merge"}
                       for v, t in tables.items()})  # fmt: skip
    out["identical"] = same
    return out


def report(folders: dict[str, Path]) -> str:
    present = {n: p for n, p in folders.items() if (p / "paper_tables.md").exists()}
    missing = [n for n in folders if n not in present]
    tables = {n: {k: t for k, t in parse((p / "paper_tables.md").read_text()).items()
                  if k != "tab:merge"} for n, p in present.items()}  # fmt: skip
    names = list(present)
    lines = ["# Paper tables: current vs NANP/RMD merge variants", "",
             "Generated by `python -m teleownermap.merged_compare`. Variant A: the existing NANP "
             "and RMD staging links loaded into a copy of the database (no retraining). "
             "Variant B: all matching rerun in another copy with the RMD and NANP names. The "
             "baseline is the current database rerun with the same code, so differences come "
             "from the merge. Only rank-1 links at score ≥ 0.9 enter the unverified-matches "
             "view in every version.", "",
             "Folders: "
             + "; ".join(f"{n} = `{_rel(p)}`" for n, p in present.items()) + "."]  # fmt: skip
    if missing:
        lines += ["", f"Not available yet: {', '.join(missing)} (no `paper_tables.md`)."]
    if len(names) < 2:
        return "\n".join(lines + ["", "Nothing to compare yet.", ""])
    diffs, same = compare(tables)
    lines += ["", f"## Unchanged tables ({len(same)})", "",
              ", ".join(f"`{s}`" for s in same) or "none", "",
              f"## Changed cells ({len(diffs)})", ""]  # fmt: skip
    if diffs:
        lines += ["| Table | Row | Column | " + " | ".join(names) + " |",
                  "|---|---|---|" + "---|" * len(names)]  # fmt: skip
        for d in diffs:
            vals = [d.values[n].replace("|", "\\|") or "—" for n in names]
            lines.append(f"| `{d.table}` | {d.row} | {d.column} | " + " | ".join(vals) + " |")
    else:
        lines.append("None.")
    return "\n".join(lines + [""])


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--current", type=Path, default=RESULTS / "merged_current")
    p.add_argument("--a", type=Path, default=RESULTS / "merged_a")
    p.add_argument("--b", type=Path, default=RESULTS / "merged_b")
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args(argv)
    text = report({"current": args.current.resolve(), "A": args.a.resolve(),
                   "B": args.b.resolve()})  # fmt: skip
    args.out.write_text(text)
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

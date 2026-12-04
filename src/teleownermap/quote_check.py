"""Walk the user through verifying answer-key quotes against imported exhibit text.

For each row listed in a CSV (case, row, source, frn, file_num), this shows every quoted
passage from that row of ground_truth/cases.md, searches the imported exhibit text of that
filing for it (whitespace-insensitive; "..." splits a quote into parts that must appear in
order), and prints the matching passage with its page number. The user types y (verified),
n (doesn't match; asked why), s (skip) or q (quit). y and n are written into the row's
check column in cases.md. The search only helps the user look; the user's answer decides.

    python -m teleownermap.quote_check [ground_truth/quote_checks.csv]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import textwrap
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb

from teleownermap.exhibits import RULE, list_exhibits
from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.schema import connect

GROUND_TRUTH = Path(__file__).resolve().parents[2] / "ground_truth"
CASES_MD = GROUND_TRUTH / "cases.md"
PENDING = "[ ] user to verify"
QUOTE = re.compile(r'"([^"]+)"')
CONTEXT = 120  # characters of exhibit text shown on each side of a match


@dataclass(frozen=True)
class Match:
    page: str
    before: str
    text: str
    after: str


def row_line(lines: list[str], case: str, row: str) -> int:
    """Index of the table line for `row` within the `## <case>.` section of cases.md."""
    start = next(i for i, line in enumerate(lines) if line.startswith(f"## {case}."))
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            break
        if re.match(rf"\|\s*{re.escape(row)}\s*\|", lines[i]):
            return i
    raise ValueError(f"row {row} not found in {case}'s table")


def quotes_in(line: str) -> list[str]:
    """Quoted passages in the row's Quote column (the 7th cell)."""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return QUOTE.findall(cells[6]) if len(cells) > 6 else []


def _norm(text: str) -> tuple[str, list[int]]:
    """Text with runs of whitespace collapsed to one space, plus each kept character's
    position in the original, so a match can be mapped back for display."""
    out, pos, space = [], [], False
    for i, ch in enumerate(text):
        if ch.isspace():
            if not space and out:
                out.append(" ")
                pos.append(i)
            space = True
        else:
            out.append(ch)
            pos.append(i)
            space = False
    return "".join(out), pos


def find_quote(quote: str, pages: list[tuple[str, str]]) -> Match | None:
    """First page where every '...'-separated part of the quote appears in order."""
    parts = [_norm(p)[0].strip() for p in re.split(r"\s*(?:\.\.\.|…)\s*", quote)]
    parts = [p for p in parts if p]
    if not parts:  # a quote of only "..." matches nothing
        return None
    for locator, text in pages:
        flat, pos = _norm(text)
        at, first = 0, None
        for part in parts:
            hit = flat.find(part, at)
            if hit < 0:
                break
            first = hit if first is None else first
            at = hit + len(part)
        else:
            a, b = pos[first], pos[at - 1] + 1
            squash = lambda s: " ".join(s.split())  # noqa: E731
            return Match(
                locator,
                squash(text[max(0, a - CONTEXT) : a]),
                squash(text[a:b]),
                squash(text[b : b + CONTEXT]),
            )
    return None


def exhibit_pages(con: duckdb.DuckDBPyConnection, frn: str, file_num: str) -> list[tuple[str, str]]:
    """(where, text) for every page of every imported exhibit of this filing, where `where`
    names the exhibit and page (a filing can have several exhibits)."""
    ids = [e.record_id for e in list_exhibits(con, frn) if e.read and e.file_num == file_num]
    if not ids:
        return []
    rows = con.execute(
        """
        SELECT DISTINCT s.title, r.locator, json_extract_string(r.raw, 'text'),
               try_cast(split_part(r.locator, ' ', 2) AS INTEGER) AS n
        FROM exhibit_files x
        JOIN records r ON r.source_id = x.source_id
        JOIN sources s ON s.source_id = x.source_id
        WHERE x.exhibit_record_id IN (SELECT unnest(?))
        ORDER BY s.title, n
        """,
        [ids],
    ).fetchall()
    return [(f'"{title}", {locator}', text) for title, locator, text, _ in rows]


def _show(match: Match, bold: bool) -> str:
    on, off = ("\033[1;4m", "\033[0m") if bold else (">>", "<<")
    body = f"...{match.before} {on}{match.text}{off} {match.after}..."
    return textwrap.fill(body, width=76, initial_indent="      ", subsequent_indent="      ")


def mark(lines: list[str], i: int, status: str) -> None:
    if PENDING not in lines[i]:
        raise ValueError("row is no longer marked as waiting for verification")
    lines[i] = lines[i].replace(PENDING, status)


def run(
    con: duckdb.DuckDBPyConnection,
    checks: list[dict[str, str]],
    cases_md: Path = CASES_MD,
    ask=input,
    bold: bool = False,
) -> None:
    lines = cases_md.read_text().split("\n")
    todo = [c for c in checks if PENDING in lines[row_line(lines, c["case"], c["row"])]]
    if not todo:
        print("Nothing to verify: every listed row is already checked.")
        return
    print(f"\n{len(todo)} rows to verify. Compare each quote with the exhibit passage below it.")
    for n, c in enumerate(todo, 1):
        i = row_line(lines, c["case"], c["row"])
        quotes = quotes_in(lines[i])
        pages = exhibit_pages(con, c["frn"], c["file_num"])
        print(f"\n\n{RULE}\n  {c['case']} row {c['row']}   source {c['source']}   "
              f"FRN {c['frn']}, file {c['file_num']}   [{n} of {len(todo)}]\n{RULE}")  # fmt: skip
        if not pages:
            print("\n  No imported exhibit text for this filing; import it first.")
        found = 0
        for q, quote in enumerate(quotes, 1):
            print(f"\n  Quote {q} of {len(quotes)}:")
            print(textwrap.fill(f'"{quote}"', width=76, initial_indent="    ",
                                subsequent_indent="     "))  # fmt: skip
            match = find_quote(quote, pages)
            if match:
                found += 1
                print(f"\n    FOUND on {match.page}:")
                print(_show(match, bold))
            else:
                print("\n    NOT FOUND word for word; check the PDF by hand.")
        print(f"\n  {found} of {len(quotes)} quotes found in the exhibit text.\n")
        while True:
            try:
                answer = ask("  y = verified, n = doesn't match, s = skip, q = quit: ")
            except EOFError:
                answer = "q"
            answer = answer.strip().lower()
            if answer in ("y", "n", "s", "q"):
                break
        if answer == "q":
            print("\nStopped. Rerun later; checked rows won't show again.")
            return
        if answer == "s":
            continue
        today = date.today().isoformat()
        if answer == "y":
            status = f"[x] verified by user {today} against {c['source']}"
        else:
            reason = ask("  What doesn't match? ").strip().replace("|", "/") or "no reason given"
            status = f"[ ] user flagged {today}: {reason}"
        mark(lines, i, status)
        cases_md.write_text("\n".join(lines))
        print(f"  Saved to {cases_md}: {status}")
    print(f"\n{RULE}\n  Done.\n{RULE}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify answer-key quotes against exhibits.")
    parser.add_argument("csv", type=Path, nargs="?", default=GROUND_TRUTH / "quote_checks.csv")
    parser.add_argument("--cases", type=Path, default=CASES_MD)
    parser.add_argument("--db", type=Path, default=DEFAULT_DATA_DIR / "teleownermap.duckdb")
    args = parser.parse_args()
    with args.csv.open(newline="") as f:
        checks = [r for r in csv.DictReader(f) if (r.get("case") or "").strip()]
    run(connect(args.db, read_only=True), checks, args.cases, bold=sys.stdout.isatty())


if __name__ == "__main__":
    main()

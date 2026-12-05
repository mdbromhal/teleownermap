"""User review of "possibly same" matches: confirm, reject or mark unsure, with an audit trail.

Decided 2026-12-05 (docs/decisions.md): a quick version, from the command line and (opt-in)
the web app. Decisions go in the existing `reviews` table, which the metrics and the
library already read: a confirmed match counts in the documented view; a rejected one is
left out of the unverified view; "unsure" puts a match back to its unreviewed default.

- Append-only: a decision is never updated or deleted; a newer one for the same match wins.
- `export` writes every decision, oldest first, as a CSV audit trail.
- Not encrypted (future work). Notes are free text: don't put personal details in them.

    python -m teleownermap.review confirm MATCH_ID [--note TEXT] [--db PATH]
    python -m teleownermap.review reject MATCH_ID [--note TEXT]
    python -m teleownermap.review unsure MATCH_ID
    python -m teleownermap.review list [--all]
    python -m teleownermap.review export OUT.csv

Recording a decision opens the database read-write, so nothing else may have it open, and it
changes the documented view (and so any report rerun afterwards) for the entities involved.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import duckdb

from teleownermap.schema import REVIEW_STATUSES

DEFAULT_DB = Path("data/teleownermap.duckdb")
COMMANDS = {"confirm": "confirmed", "reject": "rejected", "unsure": "unsure"}
EXPORT_COLUMNS = ("review_id", "created_at", "match_id", "status", "entity_a", "entity_b",
                  "score", "rank", "model_version", "note")  # fmt: skip


@dataclass
class Review:
    review_id: str
    created_at: dt.datetime
    match_id: str
    status: str
    entity_a: str | None
    entity_b: str | None
    score: float | None
    rank: int | None
    model_version: str | None
    note: str | None


def record(con: duckdb.DuckDBPyConnection, match_id: str, status: str,
           note: str | None = None) -> str:  # fmt: skip
    """Append one decision for a stored match; returns its review_id."""
    if status not in REVIEW_STATUSES:
        raise ValueError(f"status must be one of {', '.join(REVIEW_STATUSES)}")
    if not con.execute("SELECT 1 FROM match_links WHERE match_id = ?", [match_id]).fetchone():
        raise KeyError(f"No stored match {match_id!r}.")
    review_id = f"review:{uuid.uuid4().hex}"
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)  # stored as UTC
    note = (note or "").strip() or None
    con.execute(
        "INSERT INTO reviews VALUES (?, 'match', ?, ?, ?, ?)",
        [review_id, match_id, status, note, now],
    )
    return review_id


_SELECT = """
    SELECT r.review_id, r.created_at, r.target_id, r.status, m.entity_a, m.entity_b,
           m.score, m.rank, m.model_version, r.note
    FROM reviews r LEFT JOIN match_links m ON m.match_id = r.target_id
    WHERE r.target_type = 'match'
"""


def history(con: duckdb.DuckDBPyConnection) -> list[Review]:
    """Every decision, oldest first (the audit trail)."""
    rows = con.execute(_SELECT + " ORDER BY r.created_at, r.review_id").fetchall()
    return [Review(*row) for row in rows]


def current(con: duckdb.DuckDBPyConnection) -> list[Review]:
    """The newest decision per match, as the metrics use them."""
    rows = con.execute(
        _SELECT + " QUALIFY row_number() OVER (PARTITION BY r.target_id "
        "ORDER BY r.created_at DESC, r.review_id DESC) = 1 ORDER BY r.created_at"
    ).fetchall()
    return [Review(*row) for row in rows]


def export_csv(con: duckdb.DuckDBPyConnection, path: str | Path) -> int:
    """Write the audit trail to `path`; returns the number of decisions written."""
    rows = history(con)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(EXPORT_COLUMNS)
        for r in rows:
            w.writerow([r.review_id, r.created_at.isoformat(timespec="seconds"), r.match_id,
                        r.status, r.entity_a, r.entity_b,
                        "" if r.score is None else f"{r.score:.6f}", r.rank, r.model_version,
                        r.note or ""])  # fmt: skip
    return len(rows)


def _line(r: Review) -> str:
    score = "" if r.score is None else f" score {r.score:.3f}"
    note = f"  ({r.note})" if r.note else ""
    when = r.created_at.isoformat(sep=" ", timespec="seconds")
    return f"{when}  {r.status:<9} {r.match_id}: {r.entity_a} ~ {r.entity_b}{score}{note}"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Confirm or reject 'possibly same' matches.")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="database path")
    sub = ap.add_subparsers(dest="command", required=True)
    for command, status in COMMANDS.items():
        p = sub.add_parser(command, help=f"record '{status}' for a match")
        p.add_argument("match_id")
        p.add_argument("--note", help="short reason (no personal details)")
    p = sub.add_parser("list", help="current decisions (newest per match)")
    p.add_argument("--all", action="store_true", help="every decision, oldest first")
    p = sub.add_parser("export", help="write the audit trail as CSV")
    p.add_argument("out")
    args = ap.parse_args(argv)

    if not Path(args.db).is_file():
        raise SystemExit(f"No database at {args.db}.")
    writes = args.command in COMMANDS
    try:
        con = duckdb.connect(args.db, read_only=not writes)
    except duckdb.IOException as e:
        raise SystemExit(f"Could not open {args.db} (is another program using it?): {e}") from None
    try:
        if writes:
            try:
                rid = record(con, args.match_id, COMMANDS[args.command], args.note)
            except KeyError as e:
                raise SystemExit(str(e.args[0])) from None
            print(f"Recorded {COMMANDS[args.command]} for {args.match_id} ({rid}).")
        elif args.command == "list":
            rows = history(con) if args.all else current(con)
            print("\n".join(_line(r) for r in rows) if rows else "No decisions yet.")
        else:
            n = export_csv(con, args.out)
            print(f"Wrote {n} decisions to {args.out}.", file=sys.stderr)
    finally:
        con.close()


if __name__ == "__main__":
    main()

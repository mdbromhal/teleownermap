"""Walk the user through checking the negative-control FRN list, one FRN at a time.

Reads ground_truth/negative_control_frns.csv, shows each row still marked `check` (rows
with a specific question first, then the rest grouped by reason) with its control's
expected parent, the FRN's licensee names and license counts, and the parties named in the
FRN's newest Form 602 filing. The user types y (include as a negative control), n (exclude;
asked why), m (move to another control), s (skip) or q (quit). The answer is saved right
away: draft_include becomes yes/no, `verified` gets the date, and an n's reason goes into
user_notes.

    python -m teleownermap.frn_check
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
import textwrap
from pathlib import Path

import duckdb

from teleownermap.exhibits import RULE
from teleownermap.negative_controls import CONTROLS, DEFAULT_DB, FRNS, _core

NO_ACTIVE = "no active licenses at the 2026-10 snapshot"
MAX_PARTIES = 8


PartyInfo = tuple[str | None, list[tuple[str, str, str]]]


def newest_form602_parties(con: duckdb.DuckDBPyConnection, frns: list[str]) -> dict[str, PartyInfo]:
    """For each FRN: (date filed, [(name, percent, direct/indirect)]) from the newest Form 602
    it filed in the latest ownership snapshot, largest interests first. One query for all
    FRNs, since each scan of the ownership records takes about a second."""
    rows = con.execute(
        """
        WITH latest AS (
            SELECT source_id FROM sources WHERE title = 'owner.zip'
            ORDER BY snapshot_label DESC LIMIT 1
        ),
        own AS (
            SELECT r.raw FROM records r JOIN latest USING (source_id)
            WHERE json_extract_string(r.raw, 'record_type') IN ('O', 'D')
        ),
        o AS (
            SELECT json_extract_string(raw, 'frn_filer') AS frn,
                   json_extract_string(raw, 'unique_system_identifier') AS usi,
                   try_strptime(json_extract_string(raw, 'date_entered'), '%m/%d/%Y') AS d
            FROM own
            WHERE json_extract_string(raw, 'record_type') = 'O'
              AND list_contains(?, json_extract_string(raw, 'frn_filer'))
            QUALIFY row_number() OVER (PARTITION BY frn ORDER BY d DESC NULLS LAST) = 1
        )
        SELECT o.frn, strftime(o.d, '%Y-%m-%d'),
               coalesce(json_extract_string(d.raw, 'entity_name'),
                        concat_ws(' ', json_extract_string(d.raw, 'fname'),
                                  json_extract_string(d.raw, 'lname'))),
               json_extract_string(d.raw, 'pct_interest'),
               json_extract_string(d.raw, 'interest_direct'),
               json_extract_string(d.raw, 'interest_indirect')
        FROM o JOIN own d
          ON json_extract_string(d.raw, 'unique_system_identifier') = o.usi
         AND json_extract_string(d.raw, 'record_type') = 'D'
        """,
        [list(frns)],
    ).fetchall()
    out: dict[str, PartyInfo] = {f: (None, []) for f in frns}
    for frn, filed, name, pct, direct, indirect in rows:
        kind = "direct" if direct == "Y" else "indirect" if indirect == "Y" else "officer/other"
        out[frn] = (filed, out[frn][1] + [(name or "(no name)", pct or "", kind)])
    for _, parties in out.values():
        parties.sort(key=lambda p: -float(p[1] or 0))
    return out


def _order(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Rows needing a specific judgment first, then the rest grouped by reason."""
    return sorted(rows, key=lambda r: (r["draft_reason"] == NO_ACTIVE, r["draft_reason"],
                                       int(r["control_id"])))  # fmt: skip


def _wrap(text: str, indent: str = "    ") -> str:
    return textwrap.fill(text, width=76, initial_indent=indent, subsequent_indent=indent)


def _source(control: dict[str, str]) -> str:
    """The control's source link, or its citation when it has no link (e.g. a court opinion)."""
    return control.get("source_url") or control.get("source_as_of") or "no source recorded"


def parent_named(parent: str, owners: list[str]) -> list[str]:
    """Owners whose name contains (a part of) the expected parent's name, loosely compared
    (case, punctuation and legal form ignored). "Leap / Cingular (AT&T)" has three parts."""
    pieces = [_core(p) for p in re.split(r"[/;()]", parent)]
    pieces = [p for p in pieces if len(p) >= 3]
    return [o for o in owners if any(p in _core(o) for p in pieces)]


def show(row: dict[str, str], control: dict[str, str], party_info, n: int, total: int) -> None:
    parent = control.get("expected_top_parent", "?")
    filed, parties = party_info
    print(f"\n\n{RULE}\n  FRN {row['frn']}   [{n} of {total}]\n{RULE}")
    print(f"\n  DECIDE: should this FRN be tested as part of control {row['control_id']}, "
          f"{parent}?")  # fmt: skip
    print("    The one question: does it belong to that company's family?")
    print("    (Inactive FRNs are included too; see the note on activity below.)")
    print("\n  Flagged because:")
    reason = row["draft_reason"] or (
        f"drafted as '{row['draft_include']}' from a licensee-name match "
        f"({row['selected_by']}); confirm it"
    )
    print(_wrap(reason, "    "))

    print(f"\n  --- Does it belong to {parent}? ---")
    print(_wrap(f"The answer key says control {row['control_id']} is "
                f"{control.get('licensee', '')}, top parent {parent} "
                f"(source: {control.get('source_as_of', '')}).", "    "))  # fmt: skip
    print("\n    Names this FRN is licensed under:")
    for name in row["licensee_names"].split(" | "):
        print(f"      - {name}")
    if parties:
        hits = parent_named(parent, [p[0] for p in parties])
        print(f"\n    Owners named in its newest Form 602 (filed {filed}):")
        for name, pct, kind in parties[:MAX_PARTIES]:
            share = f"{float(pct):g}%" if pct else "no %"
            tag = "   <- matches the parent's name" if name in hits else ""
            print(f"      - {name}  ({share}, {kind}){tag}")
        if len(parties) > MAX_PARTIES:
            print(f"      ... and {len(parties) - MAX_PARTIES} more")
        exact = [h for h in hits if _core(h) == _core(parent)]
        source = _source(control)
        verdict = (
            f"YES: {(exact or hits)[0].rstrip('.')}."
            if hits
            else f"NO. Check its source ({source}) or search the company's history "
            "(the parent may have been renamed or sold this unit)."
        )
        print(_wrap(f"Form 602 names the expected parent? {verdict}", "    "))
    else:
        print("\n    It filed no Form 602 in the current ownership file, so check the source:")
        print(_wrap(_source(control), "      "))

    print("\n  --- Activity (for your information) ---")
    active = int(row["active_licenses"] or 0)
    print(f"    {active} active licenses of {row['all_licenses']}; "
          f"last filing {row['last_filing'] or 'none'}.")  # fmt: skip
    if not active:
        print(_wrap("No active licenses. Inactive FRNs are tested too (user decision "
                    "2026-11-23), so answer by family membership only; the report marks "
                    "them as inactive.", "    "))  # fmt: skip

    print("\n  ANSWER:")
    print(f"    y  yes: it belongs to {parent}'s family")
    print(
        "    n  no: it isn't part of the family, e.g. a same-named or sold-off company"
        " (you'll be asked why)"
    )
    print("    m  it's legitimate but belongs to a different control (you'll be asked which)")
    print("    s  skip for now      q  quit (answers so far are saved)")
    print()


def save(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(
    con, frns: Path = FRNS, controls: Path = CONTROLS, ask=input, status: str = "check"
) -> None:
    with frns.open(newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    with controls.open(newline="") as f:
        by_id = {r["control_id"]: r for r in csv.DictReader(f)}
    todo = _order([r for r in rows if r["draft_include"] == status and not r["verified"]])
    if not todo:
        print(f"Nothing to check: every '{status}' row has been decided.")
        return
    # Read everything up front and close the database, so it isn't locked while the
    # user is answering (DuckDB allows one writing process at a time).
    print("Loading each FRN's Form 602 owners from the database (usually under 10 seconds)...",
          flush=True)  # fmt: skip
    info = newest_form602_parties(con, [r["frn"] for r in todo if r["frn"]])
    info[""] = (None, [])
    if con is not None:  # tests pass None
        con.close()
    specific = sum(r["draft_reason"] != NO_ACTIVE for r in todo)
    if status == "check":
        print(f"\n{len(todo)} FRNs to check: {specific} with a specific question first, then "
              f"{len(todo) - specific} with \"{NO_ACTIVE}\".")  # fmt: skip
    else:
        print(f"\n{len(todo)} FRNs drafted as '{status}', to confirm.")
    print("Negative controls are legitimate carriers with known owners; the tool should not "
          "raise alarms on them.")  # fmt: skip
    print("For each FRN, decide whether it should be tested as one.")
    for n, row in enumerate(todo, 1):
        show(row, by_id.get(row["control_id"], {}), info[row["frn"]], n, len(todo))
        while True:
            try:
                answer = ask("  Your answer (y/n/m/s/q): ")
            except EOFError:
                answer = "q"
            answer = answer.strip().lower()
            if answer == "m":
                target = ask("  Move to which control number? ").strip()
                if target in by_id:
                    break
                print(f"  No control {target!r}; controls are {', '.join(by_id)}.")
                continue
            if answer in ("y", "n", "s", "q"):
                break
        if answer == "q":
            print("\nStopped. Rerun later; decided rows won't show again.")
            return
        if answer == "s":
            continue
        note = ""
        if answer == "n":
            note = ask("  Why exclude it? ").strip() or "excluded by user"
        elif answer == "m":
            note = f"moved by user from control {row['control_id']} to {target}"
            row["control_id"] = target
        row["verified"] = f"user {dt.date.today().isoformat()}"
        row["draft_include"] = "no" if answer == "n" else "yes"
        if note:
            row["user_notes"] = "; ".join(x for x in (row["user_notes"], note) if x)
        save(frns, fields, rows)
        print(f"  Saved: {row['draft_include']}, control {row['control_id']}")
    print(f"\n{RULE}\n  Done.\n{RULE}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the negative-control FRN list.")
    parser.add_argument("--frns", type=Path, default=FRNS)
    parser.add_argument("--controls", type=Path, default=CONTROLS)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument(
        "--status",
        default="check",
        help="which unverified draft_include rows to walk: check (default), yes or no",
    )
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print("(reading answers from piped input)")
    print("Opening the database...", flush=True)
    try:
        con = duckdb.connect(str(args.db), read_only=True)
    except duckdb.IOException as err:
        raise SystemExit(
            f"Couldn't open {args.db}: another program is using it ({err}).\n"
            "Close any other teleownermap command and try again."
        ) from err
    run(con, args.frns, args.controls, status=args.status)


if __name__ == "__main__":
    main()

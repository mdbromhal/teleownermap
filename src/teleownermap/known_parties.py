"""Label the owners that trigger negative-control alarms, one owner at a time.

An alarm is raised when an owner outside a control's known parties gets more than 10% of a
negative-control FRN (docs/decisions.md). The answer key only names each control's top parent,
so subsidiaries, former names and known major shareholders look like outsiders. This module:

- `build`: reads results/negative_controls.md and lists every owner that, in the documented or
  named-upstream view, gets more than 10% of some FRN and whose name doesn't contain the
  control's parent name. New ones are added to ground_truth/negative_control_known_parties.csv;
  existing answers are kept.
- `walk` (default): shows each unlabeled owner with everything needed to answer one question,
  and saves the answer right away. (Paused 2026-11-30: labels are now drafted under the
  user's six rules in docs/decisions.md and checked with `check`.)
- `check`: shows each drafted, unchecked label with its rule, cited source and quote, and
  records whether the user confirms it (`verified`) or rejects it (label cleared, reason kept).

    python -m teleownermap.known_parties build
    python -m teleownermap.known_parties check
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap.exhibits import RULE
from teleownermap.frn_check import newest_form602_parties, parent_named
from teleownermap.negative_controls import CONTROLS, DEFAULT_DB, FRNS, OUT, ROOT, frn_parents

PARTIES = ROOT / "ground_truth" / "negative_control_known_parties.csv"
THRESHOLD = 10.0  # percent; FCC's Form 602 disclosure threshold
FIELDS = [
    "control_id",
    "owner",
    "owner_id",
    "role",
    "rule",
    "source",
    "quote",
    "note",
    "drafted",
    "verified",
]
ROLES = {
    "f": ("family", "part of the parent's corporate family (a subsidiary, the parent "
                    "itself, or a former name of either)"),
    "h": ("known_holder", "a publicly disclosed major shareholder of the parent"),
    "o": ("actual_owner", "a real outsider that public sources show owns these FRNs now "
                          "(the answer key is out of date, e.g. the unit was sold)"),
    "u": ("outsider", "a real outsider with no public explanation (a true false alarm)"),
    "e": ("data_error", "not a real owner: the data or the tool got it wrong (e.g. an officer "
                        "or trustee listed as a holder, or two different parties mixed up)"),
}  # fmt: skip
# Labels added with the rules of 2026-11-30 (docs/decisions.md); drafted, then user-checked.
MEANINGS = {role: meaning for role, meaning in ROLES.values()} | {
    "stale_filing": "named only in a filing made before the parent bought the company; no "
                    "newer filing replaced it (rule 1: counts as a false alarm, reported by cause)",
    "wrong_frn": "the alarm shows the FRN belongs to a different company than the control "
                 "(rule 5: remove the FRN from the negative-control list and rerun)",
    "unresolved": "no rule clearly fits; counted in the upper bound",
}  # fmt: skip
VIEWS = {"documented": "documented", "named_upstream": "named-upstream"}
OWNER = re.compile(r"\n  - ([^\n]*?) \(`([^`]*)`\): ([\d.]+)%(?:–([\d.]+)%)?")


@dataclass
class Sighting:
    frn: str
    view: str
    share: str  # as printed, e.g. "32%" or "2%–42%"
    top: float


@dataclass
class Candidate:
    control_id: str
    owner: str
    owner_id: str
    sightings: list[Sighting] = field(default_factory=list)


def candidates(report: str, parents: dict[str, str],
               frn_parents: dict[str, str] | None = None) -> list[Candidate]:  # fmt: skip
    """Owners above THRESHOLD in the documented or named-upstream view whose name doesn't
    contain their control's parent name, grouped by (control, owner)."""
    details = report.split("\n## Details", 1)[1]
    parts = re.split(r"\n### Control (\d+) · FRN (\d+)\n", details)[1:]
    found: dict[tuple[str, str], Candidate] = {}
    for i in range(0, len(parts), 3):
        cid, frn, body = parts[i], parts[i + 1], parts[i + 2]
        for m in re.finditer(r"- \*\*(\w+)\*\*: (.*?)(?=\n- \*\*|\Z)", body, re.S):
            view, block = m.group(1), m.group(2)
            if view not in VIEWS:
                continue
            for o in OWNER.finditer(block):
                name, oid, low, high = o.group(1), o.group(2), o.group(3), o.group(4)
                top = float(high or low)
                parent = (frn_parents or {}).get(frn) or parents.get(cid, "")
                if top <= THRESHOLD or parent_named(parent, [name]):
                    continue
                c = found.setdefault((cid, oid), Candidate(cid, name, oid))
                share = f"{low}%–{high}%" if high else f"{low}%"
                c.sightings.append(Sighting(frn, VIEWS[view], share, top))
    return sorted(found.values(), key=lambda c: (int(c.control_id), -len(c.sightings), c.owner))


def read_parties(path: Path = PARTIES) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return [{k: r.get(k) or "" for k in FIELDS} for r in csv.DictReader(f)]


def write_parties(rows: list[dict[str, str]], path: Path = PARTIES) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def build(report: Path = OUT, controls: Path = CONTROLS, path: Path = PARTIES) -> int:
    """Add new candidates to the known-parties CSV; returns how many were added."""
    with controls.open(newline="") as f:
        parents = {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(f)}
    rows = read_parties(path)
    have = {(r["control_id"], r["owner_id"]) for r in rows}
    new = [c for c in candidates(report.read_text(), parents, frn_parents())
           if (c.control_id, c.owner_id) not in have]  # fmt: skip
    rows += [{**dict.fromkeys(FIELDS, ""), "control_id": c.control_id, "owner": c.owner,
              "owner_id": c.owner_id} for c in new]  # fmt: skip
    write_parties(rows, path)
    return len(new)


def _wrap(text: str, indent: str = "    ", hang: str | None = None) -> str:
    """Wrap to 78 columns; `hang` indents continuation lines (defaults to `indent`)."""
    return textwrap.fill(text, width=78, initial_indent=indent,
                         subsequent_indent=hang if hang is not None else indent)  # fmt: skip


def show(c: Candidate, control: dict[str, str], licensees: dict[str, str],
         own_filing, n: int, total: int) -> None:  # fmt: skip
    parent = control.get("expected_top_parent", "?")
    print(f"\n\n{RULE}\n  OWNER {n} of {total}:  {c.owner}\n{RULE}")
    print("\n  THE QUESTION")
    print(_wrap(f"Who is {c.owner} in relation to {parent}?", "    "))
    print(_wrap("The tool flagged it as an outsider holding more than 10% of "
                f"{parent}'s licensees. Is that really an outsider, or someone we "
                "should have expected?", "    "))  # fmt: skip

    print(f"\n  --- Where it shows up (control {c.control_id}: {parent}) ---")
    by_frn: dict[str, list[Sighting]] = {}
    for s in c.sightings:
        by_frn.setdefault(s.frn, []).append(s)
    for frn, ss in by_frn.items():
        shares = ", ".join(f"{s.share} in the {s.view} view" for s in ss)
        print(_wrap(f"FRN {frn} ({licensees.get(frn, '?')}): {shares}", "    - ", "      "))
    print(_wrap("The documented view uses shares as filed; the named-upstream view models "
                "named owners from 0% up to their stated maximum, so its ranges are wider.",
                "    "))  # fmt: skip

    print("\n  --- What the FCC data says about this owner ---")
    filed, parties = own_filing
    if parties:
        hits = parent_named(parent, [p[0] for p in parties])
        print(f"    Its own newest Form 602 (filed {filed}) names these owners:")
        for name, pct, kind in parties[:6]:
            share = f"{float(pct):g}%" if pct else "no %"
            tag = "   <- matches the parent's name" if name in hits else ""
            print(f"      - {name}  ({share}, {kind}){tag}")
        if hits:
            print(_wrap(f"Hint: its own filing names {hits[0].rstrip('.')}, so it is "
                        "probably part of the family (f).", "    "))  # fmt: skip
    else:
        print("    It filed no Form 602 of its own (common for people and foreign holders).")

    print("\n  --- How to check ---")
    src = control.get("source_url") or control.get("source_as_of") or "no source recorded"
    print(_wrap(f'1. Search the control\'s source for "{c.owner}":', "    ", "       "))
    print(f"       {src}")
    print(_wrap(f"2. Or web-search \"{c.owner}\" together with \"{parent}\" (look for "
                "subsidiary lists, mergers, sales, or proxy statements naming major "
                "shareholders).", "    ", "       "))  # fmt: skip

    print("\n  ANSWER (pick the one that fits):")
    for key, (_, meaning) in ROLES.items():
        print(textwrap.fill(f"{key}  {meaning}", width=78, initial_indent="    ",
                            subsequent_indent="       "))  # fmt: skip
    print("    s  skip for now      q  quit (answers so far are saved)")
    print()


def walk(con, path: Path = PARTIES, report: Path = OUT, controls: Path = CONTROLS,
         frns: Path = FRNS, ask=input) -> None:  # fmt: skip
    rows = read_parties(path)
    todo = [r for r in rows if not r["role"]]
    if not todo:
        print("Nothing to label. (Run `build` first if the report changed.)")
        return
    with controls.open(newline="") as f:
        by_id = {r["control_id"]: r for r in csv.DictReader(f)}
    with frns.open(newline="") as f:
        licensees = {r["frn"]: r["licensee_names"].split(" | ")[0] for r in csv.DictReader(f)}
    parents = {k: v["expected_top_parent"] for k, v in by_id.items()}
    cands = {(c.control_id, c.owner_id): c
             for c in candidates(report.read_text(), parents, frn_parents(frns))}  # fmt: skip
    print("Loading each owner's own Form 602 from the database...", flush=True)
    owner_frns = [r["owner_id"].removeprefix("frn:") for r in todo]
    info = newest_form602_parties(con, owner_frns) if con is not None else {}
    if con is not None:
        con.close()
    print(f"\n{len(todo)} owners to label. Each one triggered an alarm on a legitimate "
          "carrier; you decide whether it's really an outsider.")  # fmt: skip
    for n, row in enumerate(todo, 1):
        c = cands.get((row["control_id"], row["owner_id"]))
        if c is None:  # no longer in the report; keep the row, skip it
            continue
        own = info.get(row["owner_id"].removeprefix("frn:"), (None, []))
        show(c, by_id.get(row["control_id"], {}), licensees, own, n, len(todo))
        while True:
            try:
                answer = ask("  Your answer (f/h/o/u/e/s/q): ").strip().lower()
            except EOFError:
                answer = "q"
            if answer in (*ROLES, "s", "q"):
                break
        if answer == "q":
            print("\nStopped. Rerun later; labeled owners won't show again.")
            return
        if answer == "s":
            continue
        row["role"] = ROLES[answer][0]
        row["source"] = ask(
            "  Where did you confirm it? (paste a link or name the source): "
        ).strip()
        if answer in ("o", "u", "e"):
            row["note"] = ask("  Briefly, what did you find? ").strip()
        row["verified"] = f"user {dt.date.today().isoformat()}"
        write_parties(rows, path)
        print(f"  Saved: {row['role']}")
    print(f"\n{RULE}\n  Done.\n{RULE}")


def check(path: Path = PARTIES, controls: Path = CONTROLS, ask=input) -> None:
    """Show each drafted, unchecked label and record the user's verdict."""
    rows = read_parties(path)
    todo = [r for r in rows if r["drafted"] and r["role"] and not r["verified"]]
    if not todo:
        print("No drafted labels waiting to be checked.")
        return
    with controls.open(newline="") as f:
        parents = {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(f)}
    print(f"\n{len(todo)} drafted labels to check. For each: open the source, find the quote, "
          "and say whether it supports the label.")  # fmt: skip
    for n, row in enumerate(todo, 1):
        parent = parents.get(row["control_id"], "?")
        print(f"\n\n{RULE}\n  LABEL {n} of {len(todo)}:  {row['owner']}  "
              f"(control {row['control_id']}: {parent})\n{RULE}")  # fmt: skip
        print(f"\n  Drafted label: {row['role']}  (rule {row['rule'] or '-'})")
        print(_wrap(MEANINGS.get(row["role"], ""), "    "))
        if row["note"]:
            print("\n  Why:")
            print(_wrap(row["note"], "    "))
        print("\n  Source (open it):")
        for src in row["source"].split(" ; "):
            url, _, label = src.partition(" ")
            if url.startswith("http"):  # keep the link on one line so it stays clickable
                print(f"    - {url}")
                if label:
                    print(_wrap(label, "      "))
            else:
                print(_wrap(src, "    - ", "      "))
        if row["quote"]:
            print("\n  Quote to find there:")
            for q in row["quote"].split(" ; "):
                print(_wrap(f'"{q}"', "    - ", "      "))
        print("\n    y  the source supports this label     n  it doesn't (you'll say why)")
        print("    s  skip for now                         q  quit (answers so far are saved)\n")
        while True:
            try:
                answer = ask("  Your answer (y/n/s/q): ").strip().lower()
            except EOFError:
                answer = "q"
            if answer in ("y", "n", "s", "q"):
                break
        if answer == "q":
            print("\nStopped. Rerun later; checked labels won't show again.")
            return
        if answer == "s":
            continue
        today = dt.date.today().isoformat()
        if answer == "y":
            row["verified"] = f"user {today}"
        else:
            why = ask("  What's wrong? ").strip()
            row["note"] = f"{row['note']} | rejected by user {today}: {why}".strip(" |")
            row["role"] = "unresolved"
            row["verified"] = f"user {today} (drafted label rejected)"
        write_parties(rows, path)
        print("  Saved.")
    print(f"\n{RULE}\n  Done.\n{RULE}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Label owners that trigger negative-control "
                                                 "alarms.")  # fmt: skip
    parser.add_argument("command", nargs="?", default="walk", choices=["walk", "build", "check"])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    if args.command == "build":
        print(f"Added {build()} owners to {PARTIES}.")
        return
    if args.command == "check":
        check()
        return
    if not sys.stdin.isatty():
        print("(reading answers from piped input)")
    print("Opening the database...", flush=True)
    try:
        con = duckdb.connect(str(args.db), read_only=True)
    except duckdb.IOException as err:
        raise SystemExit(f"Couldn't open {args.db}: another program is using it ({err}).") from err
    walk(con)


if __name__ == "__main__":
    main()

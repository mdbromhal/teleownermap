"""Hand-labeling of the staging-file match samples: NANP exact-name links and RMD links.

One CSV, `ground_truth/staging_match_labels.csv`, holds both samples (column `sample` =
`nanp` or `rmd`), entity IDs only. This module draws the NANP sample; the RMD rows are
appended by `matching.rmd`. Labeling reuses `label.label_cli` with its own render hook, so
the keys, notes, back/skip and resume work exactly as in `python -m teleownermap.matching
label`. Both databases are opened read-only. Scores are hidden while labeling.

NANP sample (docs/decisions.md, 2026-12-04): 30 OCN companies drawn at random from those
with an exact cleaned-name link (the population of the coverage headline), then one of
that OCN's exact-name partners (FRN or GLEIF) at random, so precision reads "how often is
a linked OCN's link right" and the few OCNs with ~90 partners (VERIZON WIRELESS,
CENTURYLINK) don't fill the sample.

    python -m teleownermap.matching.staging_label draw-nanp
    python -m teleownermap.matching.staging_label label [--review]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import random
from pathlib import Path

import duckdb

from teleownermap.matching.label import (
    ANSWERS,
    FIELD_LABELS,
    WIDTH,
    LabelSession,
    describe,
    label_cli,
    render_record,
    shared_hashes,
)
from teleownermap.matching.nanp import MAIN_DB, STAGING_DB

LABELS_PATH = Path(__file__).resolve().parents[3] / "ground_truth" / "staging_match_labels.csv"
FIELDS = ["sample", "pair_id", "left_id", "right_id", "right_source", "score", "exact_name",
          "label", "note", "labeled_at"]  # fmt: skip
SEED = 1204
N_NANP = 30


# -- the CSV ----------------------------------------------------------------------------


def read_labels(path: Path = LABELS_PATH) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_labels(rows: list[dict], path: Path = LABELS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def draw_nanp(staging: duckdb.DuckDBPyConnection, n: int = N_NANP, seed: int = SEED) -> list[dict]:
    """n linked OCNs at random, then one exact-name partner each at random (seeded; both
    lists sorted first, so the draw depends only on the data and the seed)."""
    rng = random.Random(seed)
    pairs = staging.execute("""
        SELECT DISTINCT o.entity_id, x.entity_id, x.source
        FROM nanp_input_ocn o JOIN nanp_input_other x ON x.name_core = o.name_core
        ORDER BY 1, 2, 3
    """).fetchall()
    partners: dict[str, list[tuple[str, str]]] = {}
    for ocn, b, src in pairs:
        partners.setdefault(ocn, []).append((b, src))
    ocns = rng.sample(sorted(partners), min(n, len(partners)))
    has_links = bool(staging.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE database_name = current_database() "
        "AND table_name = 'nanp_match_links'").fetchone()[0])  # fmt: skip
    rows = []
    for i, ocn in enumerate(ocns, 1):
        b, src = rng.choice(partners[ocn])
        score = None
        if has_links:
            got = staging.execute("SELECT score FROM nanp_match_links WHERE entity_a = ? "
                                  "AND entity_b = ?", [ocn, b]).fetchone()  # fmt: skip
            score = got[0] if got else None
        rows.append({"sample": "nanp", "pair_id": f"nanp-{i:02d}", "left_id": ocn,
                     "right_id": b, "right_source": src,
                     "score": "" if score is None else f"{score:.6f}", "exact_name": "true",
                     "label": "", "note": "", "labeled_at": ""})  # fmt: skip
    return rows


def add_nanp_sample(staging_path: Path = STAGING_DB, path: Path = LABELS_PATH) -> list[dict]:
    """Draw the NANP sample into the CSV, keeping any other rows (e.g. RMD) already there.
    Refuses if NANP rows exist, so a drawn sample is never redrawn by accident."""
    rows = read_labels(path) if path.exists() else []
    if any(r["sample"] == "nanp" for r in rows):
        raise SystemExit(f"{path} already holds the NANP sample; not redrawn")
    con = duckdb.connect(str(staging_path), read_only=True)
    try:
        new = draw_nanp(con)
    finally:
        con.close()
    write_labels(new + rows, path)
    return new


# -- labeling session -------------------------------------------------------------------


class StagingSession(LabelSession):
    """`LabelSession` over the staging CSV. Rows are keyed by `pair_id`: every save re-reads
    the file and changes only the current row, so rows appended meanwhile (the RMD sample)
    are kept, and `refresh` adds them to the queue when the end is reached."""

    def __init__(self, path: Path = LABELS_PATH, review: bool = False):
        super().__init__(path, review=review)

    def _merge_from_disk(self) -> None:
        """Pull in rows added to the file since we read it."""
        ours = {r["pair_id"] for r in self.rows}
        self.rows += [r for r in read_labels(self.path) if r["pair_id"] not in ours]

    def answer(self, label: str, note: str = "") -> None:
        if label not in ANSWERS.values():
            raise ValueError(f"unknown label {label!r}")
        row = self.rows[self.index]
        row["label"], row["note"] = label, note.strip()
        row["labeled_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        self._merge_from_disk()
        disk = {r["pair_id"]: r for r in read_labels(self.path)}
        disk[row["pair_id"]] = row
        write_labels([disk.get(r["pair_id"], r) for r in self.rows], self.path)
        self.pos += 1

    def refresh(self) -> bool:
        """At the end of the list: queue rows appended to the file since (in a review round
        too, as they are unlabeled); True if any."""
        self._merge_from_disk()
        queued = set(self.order)
        added = [i for i in range(len(self.rows)) if i not in queued]
        self.order += added
        return bool(added)


# -- showing a pair ---------------------------------------------------------------------


def describe_ocn(staging: duckdb.DuckDBPyConnection, entity_id: str) -> list[tuple[str, list[str]]]:
    """An OCN company as NANPA lists it: name as written, the cleaned name(s) (a "DBA"
    becomes a second name), notes and flags, states and assigned blocks."""
    attrs: dict[str, list[str]] = {}
    for name, value in staging.execute(
        "SELECT name, value FROM attributes WHERE entity_id = ? AND value IS NOT NULL "
        "ORDER BY name, value", [entity_id]).fetchall():  # fmt: skip
        attrs.setdefault(name, []).append(value)
    states, blocks, codes, first, last, n_dates, dated = staging.execute(
        "SELECT list(DISTINCT state ORDER BY state), count(*) FILTER (use = 'AS'), count(*), "
        "min(assign_date), max(assign_date), count(DISTINCT assign_date), count(assign_date) "
        "FROM number_blocks WHERE entity_id = ?", [entity_id]).fetchone()  # fmt: skip
    snapshot = staging.execute(
        "SELECT max(snapshot_label) FROM sources WHERE source_type = 'nanpa_co_codes'"
    ).fetchone()[0]
    fields: list[tuple[str, list[str]]] = [("ID", [entity_id]), ("Source", ["NANPA (OCN)"])]
    for key, title in (("nanp:name_as_written", "Name as written"), ("name", "Name(s)"),
                       ("nanp:name_note", "Note in name"), ("nanp:name_flag", "FLAG")):  # fmt: skip
        if attrs.get(key):
            fields.append((title, attrs[key]))
    fields.append(("States", [", ".join(s for s in states or [] if s) or "-"]))
    fields.append(("Number blocks", [f"{blocks:,} assigned of {codes:,} codes"]))
    fields.append(("Codes assigned", [_assigned(first, last, n_dates, dated, codes)]))
    if snapshot:
        fields.append(("Listed in", [f"NANPA file of {snapshot}"]))
    return fields


def _assigned(first, last, n_dates: int, dated: int, codes: int) -> str:
    """When this OCN's codes were assigned, as the FCC filings line is shown."""
    if not dated:
        return "no dates (NANPA's assignment dates start in 2001)"
    span = f"{first} (one date)" if first == last else f"{first} to {last} ({n_dates} dates)"
    return span + ("" if dated == codes else f"; {dated:,} of {codes:,} codes dated")


def describe_gleif(main: duckdb.DuckDBPyConnection, entity_id: str) -> list[tuple[str, list[str]]]:
    """A GLEIF record from the newest golden copy (most LEIs are not in `entities`)."""
    row = main.execute(
        """
        SELECT legal_name, other_names,
               concat_ws(', ', legal_address, legal_city, legal_region, legal_postal_code,
                         legal_country),
               concat_ws(', ', hq_address, hq_city, hq_region, hq_postal_code, hq_country),
               jurisdiction, coalesce(other_legal_form, legal_form_code), category,
               entity_status, registration_status, creation_date
        FROM gleif_entities WHERE lei = ? ORDER BY source_id DESC LIMIT 1
        """,
        [entity_id.removeprefix("lei:")],
    ).fetchone()
    fields: list[tuple[str, list[str]]] = [("ID", [entity_id]), ("Source", ["GLEIF (LEI)"])]
    if not row:
        return fields + [("FLAG", ["not found in the GLEIF data"])]
    name, other, legal, hq, juris, form, cat, status, reg, created = row
    found = {"name": [name] if name else [], "other_names": list(other or []),
             "legal_address": [legal] if legal else [],
             "hq_address": [hq] if hq and hq != legal else [],
             "jurisdiction": [juris] if juris else [],
             "legal_form": [f"{form} ({cat.lower()})" if cat else form] if form else [],
             "entity_status": [status] if status else [],
             "lei_registration_status": [reg] if reg else [],
             "gleif_dates": [f"created: {created}"] if created else []}  # fmt: skip
    return fields + [(FIELD_LABELS[k], v) for k, v in found.items() if v]


def describe_main(main: duckdb.DuckDBPyConnection, entity_id: str) -> list[tuple[str, list[str]]]:
    if entity_id.startswith("lei:"):
        return describe_gleif(main, entity_id)
    return describe(main, entity_id)


def shared_with_gleif(main: duckdb.DuckDBPyConnection, frn: str, lei: str) -> list[str]:
    """Which hashed address parts an FRN shares with a GLEIF record (legal or HQ address);
    GLEIF has no phone or email."""
    out = []
    parts = (("address", "hmac_full"), ("ZIP", "hmac_zip"), ("city", "hmac_city"))
    for field, col in parts:
        gcols = (f"legal_{col}", f"hq_{col}")
        same = main.execute(
            f"""
            SELECT count(*) FROM attributes a, (SELECT * FROM gleif_entities WHERE lei = ?
                ORDER BY source_id DESC LIMIT 1) g
            WHERE a.entity_id = ? AND a.name IN ('address', 'legal_address', 'hq_address')
              AND a.{col} IN (g.{gcols[0]}, g.{gcols[1]})
            """,
            [lei.removeprefix("lei:"), frn],
        ).fetchone()[0]
        out.append(f"same {field}: {'YES' if same else 'no'}")
    return out + ["same phone: n/a", "same email: n/a"]


def _shared(main: duckdb.DuckDBPyConnection, row: dict) -> list[str] | None:
    """None for NANP pairs: NANPA's file has no address, phone or email to compare."""
    if row["sample"] == "nanp":
        return None
    if row["right_id"].startswith("lei:"):
        return shared_with_gleif(main, row["left_id"], row["right_id"])
    return shared_hashes(main, row["left_id"], row["right_id"])


def make_render(staging: duckdb.DuckDBPyConnection, main: duckdb.DuckDBPyConnection):
    """The render hook for `label_cli`: (con, session) -> text. `con` is the main DB."""

    def render(_con, session: LabelSession) -> str:
        row = session.current
        if session.review:
            done = f"pair {session.index + 1} of {len(session.rows)}"
            head = f"ROUND TWO: {session.pos + 1} of {len(session.order)}"
        else:
            done = f"{session.done} of {len(session.rows)} labeled"
            head = f"PAIR {session.index + 1} of {len(session.rows)}"
        kind = {"nanp": "NANP code holder vs FCC/RMD/GLEIF",
                "rmd": "RMD filer vs FCC/GLEIF"}.get(row["sample"], row["sample"])  # fmt: skip
        current = f"   (your current answer: {row['label'].upper()})" if row["label"] else ""
        left = (describe_ocn(staging, row["left_id"]) if row["left_id"].startswith("ocn:")
                else describe_main(main, row["left_id"]))  # fmt: skip
        shared = _shared(main, row)
        if shared is None:
            details = ["    NANPA lists no address, phone or email: compare names only."]
        else:
            details = ["    " + "   ".join(shared[:3]), "    " + "   ".join(shared[3:])]
        note = [f'  Your note: "{row["note"]}"', ""] if row["note"] else []
        return "\n".join([
            "", "", "=" * WIDTH,
            f"{head}{current}".ljust(WIDTH - len(done)) + done,
            f"  {row['pair_id']}: {kind}",
            "=" * WIDTH, "",
            render_record("RECORD A", left), "",
            render_record("RECORD B", describe_main(main, row["right_id"])), "",
            "  SHARED DETAILS (compared privately; values not shown)",
            "  " + "-" * 53,
            *details,
            "", *note,
            "-" * WIDTH,
        ])  # fmt: skip

    return render


INTRO = """
HOW TO LABEL (NANP and RMD samples)
-----------------------------------
For each pair you see two records, A and B. Decide whether they are the SAME LEGAL ENTITY.

  SAME       = one and the same company/person/body (same company under another name,
               a spelling variant or abbreviation, a company and its own old name)
  DIFFERENT  = two separate legal entities, even if closely related (parent and
               subsidiary, sister companies, affiliates sharing an office)
  UNSURE     = you can't tell from what is shown

NANP pairs (nanp-..): record A is the company NANPA lists as holding phone-number blocks
(an OCN). NANPA writes names in capitals, abbreviates freely and cuts them off at 50
characters; "Name(s)" shows the name with any "- STATE" or "(...)" tag moved to "Note in
name", and a "DBA" split into a second name. NANPA has no address, phone or email, so
these pairs were linked on the name alone.

RMD pairs (rmd-..): record A is a provider from the Robocall Mitigation Database.

Years after an FCC name, e.g. "(2006-2011)", are the years that name appears in FCC
records. Sharing an address, phone or email does NOT by itself make two records the same.

KEYS (then press Enter)
  s = same    d = different    u = unsure
  b = back to the previous pair (to change an answer)
  n = skip to the next pair without answering
  h = show this help again
  q = save and quit (you can resume later where you left off)

NOTES
  After each answer you are asked for an optional note: type it and press Enter, or just
  press Enter to skip. Notes are saved in ground_truth/staging_match_labels.csv, which is
  PUBLIC on GitHub, so never write names or personal details in a note.

Every answer is saved immediately. Checking a record on the FCC, NANPA or GLEIF website is
a live lookup that leaves a trace on their servers.
"""
COMMAND = "python -m teleownermap.matching.staging_label"


def label(path: Path = LABELS_PATH, staging_path: Path = STAGING_DB, main_path: Path = MAIN_DB,
          review: bool = False, ask=input) -> None:  # fmt: skip
    staging = duckdb.connect(str(staging_path), read_only=True)
    main = duckdb.connect(str(main_path), read_only=True)
    try:
        label_cli(main, path, ask=ask, review=review, render=make_render(staging, main),
                  intro=INTRO, session=StagingSession(path, review=review),
                  again_cmd=f"{COMMAND} label",
                  next_hint="Next: python -m teleownermap.matching.staging_eval (or "
                            f"{COMMAND} label --review for another round)")  # fmt: skip
    finally:
        staging.close()
        main.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("draw-nanp", "label"))
    parser.add_argument("--labels", type=Path, default=LABELS_PATH)
    parser.add_argument("--staging", type=Path, default=STAGING_DB)
    parser.add_argument("--main", type=Path, default=MAIN_DB)
    parser.add_argument(
        "--review",
        action="store_true",
        help="label: another round over pairs answered unsure or skipped",
    )
    args = parser.parse_args()
    if args.command == "draw-nanp":
        rows = add_nanp_sample(args.staging, args.labels)
        print(f"wrote {len(rows)} NANP pairs to {args.labels}")
    else:
        if not args.labels.exists():
            parser.error(f"{args.labels} not found; run draw-nanp first")
        label(args.labels, args.staging, args.main, review=args.review)


if __name__ == "__main__":
    main()

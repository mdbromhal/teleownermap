"""Hand-labeling of match pairs and the accuracy measured from them.

The sample is drawn once (seeded), stratified by run and score band, and written to
`ground_truth/match_labels.csv` with blank labels so it stays fixed and labeling can be
resumed. The file holds entity IDs only, never names. Scores are hidden while labeling, so
they can't anchor the answer. Labels are never used to train or tune the model.

Accuracy is estimated per run by weighting each stratum by its share of all stored links.
Pairs that no blocking rule proposed are never scored, so recall here is relative to the
stored candidates only (stated in Limitations).
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import random
from dataclasses import dataclass
from pathlib import Path

import duckdb

from teleownermap.matching.prepare import NAME_CONFLICT_FLAG
from teleownermap.matching.run import UNVERIFIED_THRESHOLD

ROOT = Path(__file__).resolve().parents[3]
LABELS_PATH = ROOT / "ground_truth" / "match_labels.csv"
FIELDS = ["entity_a", "entity_b", "run", "stratum", "label", "note", "labeled_at"]
ANSWERS = {"s": "same", "d": "different", "u": "unsure"}
SEED = 774
# Rank-1 score bands, plus one stratum for the rest of each dropdown.
BANDS = [(0.0, 0.5), (0.5, UNVERIFIED_THRESHOLD), (UNVERIFIED_THRESHOLD, 0.99), (0.99, 1.01)]
RUNS = ("org_fcc", "org_gleif", "person_fcc")


def _stratum_sql() -> str:
    cases = " ".join(f"WHEN rank = 1 AND score >= {lo} AND score < {hi} THEN 'rank1 {lo}-{hi}'"
                     for lo, hi in BANDS)  # fmt: skip
    return f"CASE {cases} ELSE 'rank2-5' END"


def _pairs(con: duckdb.DuckDBPyConnection) -> str:
    """One row per unordered pair (dedupe runs list each pair in both dropdowns; keep the
    better-ranked direction), with its run and stratum."""
    return f"""
        SELECT entity_a, entity_b, run, score, rank, {_stratum_sql()} AS stratum FROM (
            SELECT *, regexp_extract(model_version, '-(org_fcc|org_gleif|person_fcc)-', 1)
                       AS run
            FROM match_links
            QUALIFY row_number() OVER (
                PARTITION BY least(entity_a, entity_b), greatest(entity_a, entity_b)
                ORDER BY rank, entity_a) = 1
        )
    """


def stratum_sizes(con: duckdb.DuckDBPyConnection) -> dict[tuple[str, str], int]:
    rows = con.execute(f"SELECT run, stratum, count(*) FROM ({_pairs(con)}) GROUP BY ALL")
    return {(r, s): n for r, s, n in rows.fetchall()}


def draw_sample(con: duckdb.DuckDBPyConnection, n: int = 200, seed: int = SEED,
                extra_entities: list[str] | None = None) -> list[dict]:  # fmt: skip
    """Equal allocation across the strata that exist, plus every rank-1 pair touching
    `extra_entities` (development-case entities)."""
    rng = random.Random(seed)
    rows = con.execute(f"SELECT entity_a, entity_b, run, stratum FROM ({_pairs(con)}) "
                       "ORDER BY run, stratum, entity_a, entity_b").fetchall()  # fmt: skip
    by_stratum: dict[tuple[str, str], list[tuple]] = {}
    for row in rows:
        by_stratum.setdefault((row[2], row[3]), []).append(row)
    per = max(1, n // max(1, len(by_stratum)))
    chosen = []
    for key in sorted(by_stratum):
        group = by_stratum[key]
        chosen += rng.sample(group, min(per, len(group)))
    if extra_entities:
        seen = {(a, b) for a, b, *_ in chosen}
        extra = set(extra_entities)
        chosen += [r for r in rows if (r[0] in extra or r[1] in extra)
                   and (r[0], r[1]) not in seen and r[3].startswith("rank1")]  # fmt: skip
    return [dict(zip(FIELDS, (a, b, run, stratum, "", "", ""), strict=True))
            for a, b, run, stratum in chosen]  # fmt: skip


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


WIDTH = 78
INTRO = """
HOW TO LABEL
------------
For each pair you see two records, A and B. Decide whether they are the SAME LEGAL ENTITY.

  SAME       = one and the same company/person/body, e.g.
               - the same company registered under two FRNs
               - a company and its own old name (renamed)
               - a typo or spelling variant ("SNR Wireless LicenseCo" / "LOCENSECO")
               - the same company in FCC and in GLEIF
  DIFFERENT  = two separate legal entities, even if closely related, e.g.
               - a parent and its subsidiary ("Acme Television" / "Acme Television
                 Licenses of Missouri")
               - sister companies or affiliates sharing an office
               - two cities, two funds, "Partners II" vs "Partners III"
  UNSURE     = you can't tell from what is shown

Years after an FCC name, e.g. "(2006-2011)", are the years that name appears in FCC
records: its applications and ownership reports, and the grants, renewals and
cancellations of licenses held under it. Names that follow one another suggest a renamed
company; different names in the same years suggest one FRN used by several organizations.

Sharing an address, phone or email does NOT by itself make two records the same:
affiliates and clients of one law firm share those all the time.

KEYS (then press Enter)
  s = same    d = different    u = unsure
  b = back to the previous pair (to change an answer)
  n = skip to the next pair without answering
  h = show this help again
  q = save and quit (you can resume later where you left off)

NOTES
  After each answer you are asked for an optional note: type it and press Enter, or just
  press Enter to skip. Notes are saved in ground_truth/match_labels.csv, which is PUBLIC
  on GitHub, so never write names or personal details in a note.

Every answer is saved immediately. Checking a record on the FCC or GLEIF website is a live
lookup that leaves a trace on their servers.
"""
FIELD_LABELS = {
    "name": "Name", "other_names": "Other names", "address": "Address",
    "legal_address": "Legal address", "hq_address": "HQ address",
    "jurisdiction": "Jurisdiction", "legal_form": "Legal form", "entity_status": "Status",
    "lei_registration_status": "LEI status", "address_state": "State",
    "address_country": "Country", "citizenship": "Citizenship",
    "owner": "Owner/controller", "filings": "FCC filings",
    "gleif_dates": "GLEIF dates",
}  # fmt: skip


class LabelSession:
    """Moves through the sample, records answers and saves after each one, so labeling can
    stop and resume anywhere. Earlier answers can be revisited and changed."""

    def __init__(self, path: Path = LABELS_PATH, review: bool = False):
        """`review`: a second round over only the pairs answered "unsure" or skipped (as
        they stood when the session started), from the first of them."""
        self.path = path
        self.rows = read_labels(path)
        self.review = review
        self.order = [i for i, r in enumerate(self.rows)
                      if not review or r["label"] in ("", "unsure")]  # fmt: skip
        self.pos = 0 if review else self.first_unlabeled()

    def first_unlabeled(self) -> int:
        return next((i for i, r in enumerate(self.rows) if not r["label"]), len(self.rows))

    @property
    def index(self) -> int:
        """Row number in the labels file of the current pair."""
        return self.order[self.pos] if not self.finished else len(self.rows)

    @property
    def done(self) -> int:
        return sum(bool(r["label"]) for r in self.rows)

    @property
    def finished(self) -> bool:
        return self.pos >= len(self.order)

    @property
    def current(self) -> dict | None:
        return None if self.finished else self.rows[self.index]

    def answer(self, label: str, note: str = "") -> None:
        if label not in ANSWERS.values():
            raise ValueError(f"unknown label {label!r}")
        row = self.rows[self.index]
        row["label"], row["note"] = label, note.strip()
        row["labeled_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        write_labels(self.rows, self.path)
        self.pos += 1

    def back(self) -> None:
        self.pos = max(0, self.pos - 1)

    def forward(self) -> None:
        self.pos = min(len(self.order), self.pos + 1)

    def refresh(self) -> bool:
        """Called at the end of the list; True if more pairs were queued (none here)."""
        return False


# -- showing a pair ---------------------------------------------------------------------


def describe(con: duckdb.DuckDBPyConnection, entity_id: str) -> list[tuple[str, list[str]]]:
    """Plain, non-sensitive facts about one entity, as (field, values), for the labeler."""
    etype = con.execute("SELECT entity_type FROM entities WHERE entity_id = ?",
                        [entity_id]).fetchone()  # fmt: skip
    etype_text = etype[0] if etype else "unknown"
    fields: list[tuple[str, list[str]]] = [("ID", [entity_id]), ("Type", [etype_text])]
    if con.execute("SELECT count(*) FROM frn_name_conflicts WHERE entity_id = ?",
                   [entity_id]).fetchone()[0]:  # fmt: skip
        fields.append(("FLAG", [f"This FRN {NAME_CONFLICT_FLAG}"]))
    rows = con.execute(
        """
        SELECT CASE WHEN name LIKE 'other_name_%' THEN 'other_names' ELSE name END AS field,
               list(DISTINCT value ORDER BY value) FROM attributes
        WHERE entity_id = ? AND NOT is_sensitive AND value IS NOT NULL
          AND (name IN ('name', 'address', 'jurisdiction', 'legal_form', 'entity_status',
                        'address_state', 'address_country', 'citizenship', 'legal_address',
                        'hq_address', 'lei_registration_status')
               OR name LIKE 'other_name_%')
        GROUP BY ALL
        """,
        [entity_id],
    ).fetchall()
    found = dict(rows)
    owners = [o for (o,) in con.execute(
        """
        SELECT DISTINCT coalesce(a.value, r.interested_party_id) FROM relationships r
        LEFT JOIN attributes a ON a.entity_id = r.interested_party_id AND a.name = 'name'
        WHERE r.subject_entity_id = ? AND r.graph IN ('equity', 'control')
        ORDER BY 1
        """,
        [entity_id],
    ).fetchall()]  # fmt: skip
    if owners:
        found["owner"] = owners
    if entity_id.startswith("lei:"):
        found["gleif_dates"] = [f"{kind.replace('_', ' ')}: {when}" for kind, when in con.execute(
            "SELECT event_type, date FROM events WHERE entity_id = ? ORDER BY date",
            [entity_id]).fetchall()]  # fmt: skip
    else:
        found["filings"] = filing_dates(con, entity_id)
        years = name_years(con, entity_id)
        for key in ("name", "other_names"):
            if key in found:
                found[key] = _with_years(found[key], years)
    found = {k: v for k, v in found.items() if v}
    for key in FIELD_LABELS:  # fixed order, names first
        if key in found:
            fields.append((FIELD_LABELS[key], found[key]))  # every value, never cut short
    return fields


def name_years(con: duckdb.DuckDBPyConnection, entity_id: str) -> dict[str, tuple[int, int]]:
    """{name: (first year, last year)} for an FCC entity: each name is dated by the filings
    of the application, license or ownership report it was written in (same source file and
    FCC application ID / file number). Names in sequence suggest a renamed company; names in
    the same years suggest one FRN used by several organizations. Undated names are left
    out."""
    rows = con.execute(
        """
        WITH dated AS (  -- this entity's dated filings, with the record each came from
            SELECT date AS d, record_id, license_id FROM events WHERE entity_id = $1
            UNION ALL
            SELECT filing_date, record_id, NULL FROM relationships
            WHERE (interested_party_id = $1 OR subject_entity_id = $1)
              AND filing_date IS NOT NULL
            UNION ALL  -- grants, renewals, expiries of licenses it holds
            SELECT e.date, e.record_id, e.license_id FROM relationships r
            JOIN events e ON e.license_id = r.subject_license_id
            WHERE r.interested_party_id = $1 AND r.interest_type = 'license_holder'
              AND e.event_type <> 'license_expiry'  -- scheduled, not something that happened
        ),
        keyed AS (
            SELECT x.d, x.record_id, x.license_id,
                   rec.source_id || '|' || coalesce(
                       json_extract_string(rec.raw, '$.unique_system_identifier'),
                       json_extract_string(rec.raw, '$.file_num')) AS k
            FROM dated x LEFT JOIN records rec USING (record_id)
        ),
        names AS (
            SELECT a.value AS name, a.record_id,
                   rec.source_id || '|' || coalesce(
                       json_extract_string(rec.raw, '$.unique_system_identifier'),
                       json_extract_string(rec.raw, '$.file_num')) AS k,
                   rec.source_id || '#'
                       || json_extract_string(rec.raw, '$.unique_system_identifier') AS lic
            FROM attributes a JOIN records rec USING (record_id)
            WHERE a.entity_id = $1 AND (a.name = 'name' OR a.name LIKE 'other_name_%')
        )
        SELECT n.name, min(year(k.d)), max(year(k.d)) FROM names n JOIN keyed k
          ON k.record_id = n.record_id OR k.k = n.k OR k.license_id = n.lic
        WHERE k.d <= current_date
        GROUP BY n.name
        """,
        [entity_id],
    ).fetchall()
    return {name: (lo, hi) for name, lo, hi in rows}


def _with_years(names: list[str], years: dict[str, tuple[int, int]]) -> list[str]:
    def tag(n: str) -> str:
        if n not in years:
            return n
        lo, hi = years[n]
        return f"{n}  ({lo})" if lo == hi else f"{n}  ({lo}-{hi})"

    return [tag(n) for n in names]


def filing_dates(con: duckdb.DuckDBPyConnection, entity_id: str) -> list[str]:
    """When this FRN shows up in FCC filings: its own applications and filings, and filings
    that name it as an owner, assignor, transferor or contact. One line: first to last date,
    and on how many dates."""
    first, last, n = con.execute(
        """
        SELECT min(d), max(d), count(DISTINCT d) FROM (
            SELECT date AS d FROM events WHERE entity_id = $1
            UNION ALL
            SELECT filing_date FROM relationships
            WHERE (interested_party_id = $1 OR subject_entity_id = $1)
              AND filing_date IS NOT NULL
        )
        """,
        [entity_id],
    ).fetchone()
    if first is None:
        return []
    if first == last:
        return [f"{first} (one date)"]
    return [f"{first} to {last} ({n} dates)"]


def render_record(title: str, fields: list[tuple[str, list[str]]]) -> str:
    """One record as an aligned block: each value on its own line."""
    width = max(len(f) for f, _ in fields) + 2
    lines = [f"  {title}", "  " + "-" * len(title)]
    for field, values in fields:
        for i, value in enumerate(values):
            label = f"{field}:" if i == 0 else ""
            lines.append(f"    {label:<{width}}{value}")
    return "\n".join(lines)


def shared_hashes(con: duckdb.DuckDBPyConnection, a: str, b: str) -> list[str]:
    """Which hashed (possibly personal) values the two share, without showing them."""
    out = []
    for field, col in (("address", "hmac_full"), ("ZIP", "hmac_zip"), ("city", "hmac_city"),
                       ("phone", "hmac_full"), ("email", "hmac_full")):  # fmt: skip
        attr = "address" if field in ("address", "ZIP", "city") else field
        names = ("address", "legal_address", "hq_address") if attr == "address" else (attr,)
        same = con.execute(
            f"""
            SELECT count(*) FROM attributes x JOIN attributes y ON x.{col} = y.{col}
            WHERE x.entity_id = ? AND y.entity_id = ? AND list_contains(?, x.name)
              AND list_contains(?, y.name)
            """,
            [a, b, list(names), list(names)],
        ).fetchone()[0]
        out.append(f"same {field}: {'YES' if same else 'no'}")
    return out


def render_pair(con: duckdb.DuckDBPyConnection, session: LabelSession) -> str:
    row = session.current
    if session.review:
        done = f"pair {session.index + 1} of {len(session.rows)}"
        head = f"ROUND TWO: {session.pos + 1} of {len(session.order)}"
    else:
        done = f"{session.done} of {len(session.rows)} labeled"
        head = f"PAIR {session.index + 1} of {len(session.rows)}"
    current = f"   (your current answer: {row['label'].upper()})" if row["label"] else ""
    note = [f'  Your note: "{row["note"]}"', ""] if row["note"] else []
    shared = shared_hashes(con, row["entity_a"], row["entity_b"])
    return "\n".join([
        "", "", "=" * WIDTH,
        f"{head}{current}".ljust(WIDTH - len(done)) + done,
        "=" * WIDTH, "",
        render_record("RECORD A", describe(con, row["entity_a"])), "",
        render_record("RECORD B", describe(con, row["entity_b"])), "",
        "  SHARED DETAILS (compared privately; values not shown)",
        "  " + "-" * 53,
        "    " + "   ".join(shared[:3]),
        "    " + "   ".join(shared[3:]),
        "", *note,
        "-" * WIDTH,
    ])  # fmt: skip


def label_cli(con: duckdb.DuckDBPyConnection, path: Path = LABELS_PATH, ask=input,
              review: bool = False, *, render=render_pair, intro: str = INTRO,
              session: LabelSession | None = None,
              again_cmd: str = "label", next_hint: str | None = None) -> None:  # fmt: skip
    """Terminal labeling: one pair at a time, answer then optional note, saved at once.
    `review`: round two over the pairs answered "unsure" or skipped. The keyword arguments
    let another sample reuse this loop (`staging_label`): `render(con, session)` draws a
    pair, `session` replaces the default `LabelSession(path, review)`."""
    session = session or LabelSession(path, review=review)
    next_hint = next_hint or ("Next: python -m teleownermap.matching evaluate (or label "
                              "--review for another round)")  # fmt: skip
    print(intro)
    if review:
        print(f"ROUND TWO: {len(session.order)} pairs you answered UNSURE or skipped. Answer "
              "s/d/u again;\nEnter at the note prompt keeps your first-round note.\n")  # fmt: skip
    ask("Press Enter to start. ")
    while not session.finished or session.refresh():
        print(render(con, session))
        while True:
            key = ask("Same legal entity?  s = same, d = different, u = unsure "
                      "(b = back, n = skip, h = help, q = quit): ").strip().lower()[:1]  # fmt: skip
            if key in ANSWERS or key in ("b", "n", "h", "q"):
                break
            print("  Please type s, d, u, b, n, h or q and press Enter.")
        if key == "q":
            again = (
                f"`{again_cmd} --review` again to continue (it restarts at the first pair "
                "still unsure)"
                if review
                else f"`{again_cmd}` again to continue where you left off"
            )
            print(f"\nSaved. {session.done} of {len(session.rows)} labeled. Run {again}.")
            return
        if key == "h":
            print(intro)
        elif key == "b":
            session.back()
        elif key == "n":
            session.forward()
        else:
            old = session.current["note"]
            hint = f' (Enter keeps "{old}"; type - to remove it)' if old else " (Enter to skip)"
            note = ask(f"Optional note, public on GitHub, no names{hint}: ").strip()
            note = old if note == "" else ("" if note == "-" else note)
            session.answer(ANSWERS[key], note)
            print(f"  Saved: {ANSWERS[key].upper()}" + (f'  note: "{note}"' if note else ""))
    left = sum(r["label"] in ("", "unsure") for r in session.rows)
    print(f"\nEnd of the list. {session.done} of {len(session.rows)} labeled, {left} unsure "
          f"or skipped.\n{next_hint}")  # fmt: skip


# -- accuracy ---------------------------------------------------------------------------


@dataclass
class Estimate:
    value: float | None
    low: float | None
    high: float | None
    labeled: int


def wilson(successes: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (math.nan, math.nan)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return centre - half, centre + half


def _weighted(labels: list[dict], sizes: dict[tuple[str, str], int], strata: list[str],
              run: str) -> Estimate:  # fmt: skip
    """Stratum-weighted share labeled 'same' (unsure excluded); Wilson interval on the
    effective sample size."""
    total_w, est, n_eff_parts, labeled = 0.0, 0.0, 0.0, 0
    for s in strata:
        size = sizes.get((run, s), 0)
        got = [r for r in labels if r["run"] == run and r["stratum"] == s
               and r["label"] in ("same", "different")]  # fmt: skip
        if not size or not got:
            continue
        p = sum(r["label"] == "same" for r in got) / len(got)
        total_w += size
        est += size * p
        n_eff_parts += size * size / len(got)
        labeled += len(got)
    if not total_w:
        return Estimate(None, None, None, 0)
    value = est / total_w
    n_eff = total_w * total_w / n_eff_parts
    low, high = wilson(value * n_eff, n_eff)
    return Estimate(value, low, high, labeled)


def restratify(con: duckdb.DuckDBPyConnection, labels: list[dict]) -> tuple[list[dict], dict]:
    """Place each labeled pair by its rank and score in `con`'s stored links (e.g. a merged
    variant rerun), instead of the stratum it was drawn from. Pairs `con` no longer stores
    for the same run are left out. Returns the re-placed labels and counts."""
    where = {(r, min(a, b), max(a, b)): st for a, b, r, st in con.execute(
        f"SELECT entity_a, entity_b, run, stratum FROM ({_pairs(con)})").fetchall()}  # fmt: skip
    kept, counts = [], {"kept": 0, "moved": 0, "not_stored": 0}
    for row in labels:
        stratum = where.get((row["run"], min(row["entity_a"], row["entity_b"]),
                             max(row["entity_a"], row["entity_b"])))  # fmt: skip
        if stratum is None:
            counts["not_stored"] += 1
            continue
        counts["kept"] += 1
        counts["moved"] += stratum != row["stratum"]
        kept.append({**row, "stratum": stratum})
    return kept, counts


def _shown(path: Path) -> str:
    """`path` relative to the repository when it is inside it (reports never show /home/…)."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def evaluate(con: duckdb.DuckDBPyConnection, path: Path = LABELS_PATH,
             rescore: bool = False) -> str:  # fmt: skip
    """`rescore`: place the labeled pairs by their score in `con` (see `restratify`)."""
    labels = drawn = read_labels(path)
    note = []
    if rescore:
        labels, c = restratify(con, drawn)
        note = [f"Labels re-placed by this database's own scores: {c['kept']} labeled pairs "
                f"still stored ({c['moved']} in a different stratum than when drawn), "
                f"{c['not_stored']} no longer stored and left out. The labels come from the "
                "November sample, so pairs only this database proposes could not be "
                "labeled; read these estimates as indicative, not a fresh random sample.",
                ""]  # fmt: skip
    sizes = stratum_sizes(con)
    above = [f"rank1 {lo}-{hi}" for lo, hi in BANDS if lo >= UNVERIFIED_THRESHOLD]
    below = [f"rank1 {lo}-{hi}" for lo, hi in BANDS if lo < UNVERIFIED_THRESHOLD] + ["rank2-5"]
    out = ["# Match accuracy", "",
           f"Hand-labeled sample in `{_shown(path)}`; {sum(bool(r['label']) for r in drawn)} of "
           f"{len(drawn)} pairs labeled ({sum(r['label'] == 'unsure' for r in drawn)} unsure, "
           "excluded). Estimates weight each stratum by its share of all stored links; "
           "intervals are 95% Wilson intervals on the effective sample size. Pairs no "
           "blocking rule proposed were never scored, so recall is relative to stored "
           "candidates.", "", *note,
           f"| Run | Precision of rank-1 links at score ≥ {UNVERIFIED_THRESHOLD} | "
           "Links at threshold | Share same among stored links below threshold | "
           "Est. same-entity pairs below threshold |",
           "|---|---|---|---|---|"]  # fmt: skip

    def fmt(e: Estimate) -> str:
        if e.value is None:
            return "n/a (no labels)"
        return f"{e.value:.0%} ({e.low:.0%}–{e.high:.0%}; {e.labeled} labeled)"

    for run in RUNS:
        n_above = sum(sizes.get((run, s), 0) for s in above)
        n_below = sum(sizes.get((run, s), 0) for s in below)
        if not n_above + n_below:
            continue
        prec, miss = _weighted(labels, sizes, above, run), _weighted(labels, sizes, below, run)
        missed = f"~{miss.value * n_below:,.0f}" if miss.value is not None else "n/a"
        out.append(f"| {run} | {fmt(prec)} | {n_above:,} | {fmt(miss)} | {missed} |")
    return "\n".join(out) + "\n"

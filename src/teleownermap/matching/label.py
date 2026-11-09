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

LABELS_PATH = Path("ground_truth/match_labels.csv")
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


# -- showing a pair ---------------------------------------------------------------------


def describe(con: duckdb.DuckDBPyConnection, entity_id: str) -> list[str]:
    """Plain, non-sensitive facts about one entity, for the labeler."""
    etype = con.execute("SELECT entity_type, labels FROM entities WHERE entity_id = ?",
                        [entity_id]).fetchone()  # fmt: skip
    lines = [f"ID: {entity_id}" + (f"  type: {etype[0]}" if etype else "")]
    if con.execute("SELECT count(*) FROM frn_name_conflicts WHERE entity_id = ?",
                   [entity_id]).fetchone()[0]:  # fmt: skip
        lines.append(f"  FLAG: {NAME_CONFLICT_FLAG}")
    for name, values in con.execute(
        """
        SELECT name, list(DISTINCT value ORDER BY value) FROM attributes
        WHERE entity_id = ? AND NOT is_sensitive AND value IS NOT NULL
          AND (name IN ('name', 'address', 'jurisdiction', 'legal_form', 'entity_status',
                        'address_state', 'address_country', 'citizenship', 'legal_address',
                        'hq_address', 'lei_registration_status')
               OR name LIKE 'other_name_%')
        GROUP BY name ORDER BY name
        """,
        [entity_id],
    ).fetchall():
        shown = values[:6] + ([f"... {len(values) - 6} more"] if len(values) > 6 else [])
        lines.append(f"  {name}: " + " | ".join(shown))
    for (parent,) in con.execute(
        """
        SELECT DISTINCT coalesce(a.value, r.interested_party_id) FROM relationships r
        LEFT JOIN attributes a ON a.entity_id = r.interested_party_id AND a.name = 'name'
        WHERE r.subject_entity_id = ? AND r.graph IN ('equity', 'control')
        LIMIT 5
        """,
        [entity_id],
    ).fetchall():
        lines.append(f"  owner/controller: {parent}")
    return lines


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
        out.append(f"same {field}: {'yes' if same else 'no / unknown'}")
    return out


def label_cli(con: duckdb.DuckDBPyConnection, path: Path = LABELS_PATH) -> None:
    rows = read_labels(path)
    todo = [r for r in rows if not r["label"]]
    print(f"{len(rows) - len(todo)} of {len(rows)} labeled. Answer s(ame) / d(ifferent) / "
          "u(nsure), optionally followed by a note; q to stop.\n"
          "Checking a record on the FCC or GLEIF site is a live lookup that leaves a trace "
          "on their servers.")  # fmt: skip
    for row in todo:
        print("\n" + "=" * 78)
        print("\n".join(describe(con, row["entity_a"])))
        print("-" * 78)
        print("\n".join(describe(con, row["entity_b"])))
        print("-" * 78)
        print("  " + "; ".join(shared_hashes(con, row["entity_a"], row["entity_b"])))
        while True:
            answer = input("same / different / unsure? ").strip()
            if answer.lower() == "q":
                write_labels(rows, path)
                return
            if answer[:1].lower() in ANSWERS:
                row["label"] = ANSWERS[answer[0].lower()]
                row["note"] = answer[1:].strip()
                row["labeled_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
                write_labels(rows, path)
                break
    print("All pairs labeled.")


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


def evaluate(con: duckdb.DuckDBPyConnection, path: Path = LABELS_PATH) -> str:
    labels = read_labels(path)
    sizes = stratum_sizes(con)
    above = [f"rank1 {lo}-{hi}" for lo, hi in BANDS if lo >= UNVERIFIED_THRESHOLD]
    below = [f"rank1 {lo}-{hi}" for lo, hi in BANDS if lo < UNVERIFIED_THRESHOLD] + ["rank2-5"]
    out = ["# Match accuracy", "",
           f"Hand-labeled sample in `{path}`; {sum(bool(r['label']) for r in labels)} of "
           f"{len(labels)} pairs labeled ({sum(r['label'] == 'unsure' for r in labels)} unsure, "
           "excluded). Estimates weight each stratum by its share of all stored links; "
           "intervals are 95% Wilson intervals on the effective sample size. Pairs no "
           "blocking rule proposed were never scored, so recall is relative to stored "
           "candidates.", "",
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

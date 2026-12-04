"""Match Robocall Mitigation Database providers to FCC and GLEIF entities (staging only).

An RMD-only run with the saved November models, no retraining (docs/decisions.md,
2026-12-04): the main database is attached read-only, and everything this writes goes to
`data/rmd_staging.duckdb`, so no number the paper already reports moves. All links are
"possibly same", unverified.

- Providers: the provider entities of the newest RMD snapshot, as `rmd_coverage` defines
  them (contact people left out), with the same "already in our database" flag. The few
  providers FCC records type as a person are left out, as in the company runs.
- RMD side: only what the RMD records say about a provider (names incl. DBA and previous
  names, company address hashes, the provider's phone hash), cleaned with the same
  `normalize_company` as the November runs.
- RMD -> FCC: the saved `org_fcc` model (name, legal form, contact details counted once,
  entity type), switched from dedupe to link, against the November FCC input table
  (`match_input_fcc_org`, built before the RMD import). Its blocking rules keep
  `l.entity_id <> r.entity_id`, so a provider is never matched to its own FRN.
- RMD -> GLEIF: the saved `org_gleif` model (name, legal form, address, entity type)
  against the same GLEIF snapshot, rebuilt here with `prepare`'s code (the November table
  was dropped after that run).
- Saved priors and m/u values are kept as they are. Pairs below match weight 0 or with
  dissimilar names are dropped, and each provider keeps its top 5 candidates per target
  (FCC, GLEIF), as in the November runs. `exact_name` marks links where some cleaned name
  is identical on both sides.

    python -m teleownermap.matching.rmd run [--staging data/rmd_staging.duckdb]
                                            [--main data/teleownermap.duckdb]
    python -m teleownermap.matching.rmd sample [--labels ground_truth/staging_match_labels.csv]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import logging
import math
import random
import time
from pathlib import Path

import duckdb
import pyarrow as pa
import splink
from splink import Linker
from splink.backends.duckdb import DuckDBAPI

from teleownermap import __version__
from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.matching.prepare import _gleif_table, _normalize_names
from teleownermap.matching.run import TOP_K, UNVERIFIED_THRESHOLD, _levels, drop_splink_tables
from teleownermap.matching.staging_label import FIELDS, LABELS_PATH
from teleownermap.matching.staging_label import SEED as LABEL_SEED
from teleownermap.schema import MEMORY_LIMIT, THREADS, sql_path

ROOT = Path(__file__).resolve().parents[3]
STAGING_DB = DEFAULT_DATA_DIR / "rmd_staging.duckdb"
MAIN_DB = DEFAULT_DATA_DIR / "teleownermap.duckdb"
MODEL_DIR = ROOT / "results"
# target -> (saved model, staging table holding the target side)
TARGETS = {"fcc": ("org_fcc", "rmd_target_fcc"), "gleif": ("org_gleif", "match_input_gleif")}
SAMPLE_N = 30
MAIN_VIEWS = ("attributes", "entities", "gleif_entities", "records")

STAGING_DDL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id          VARCHAR PRIMARY KEY,
    code_version    VARCHAR NOT NULL,
    snapshot_labels VARCHAR[],
    parameters      JSON,
    created_at      TIMESTAMP NOT NULL
);
-- One row per RMD provider (rmd_coverage's definition).
CREATE TABLE IF NOT EXISTS rmd_providers (
    entity_id    VARCHAR PRIMARY KEY,   -- frn:... in the main database
    entity_type  VARCHAR,
    is_foreign   BOOLEAN,
    in_db_before BOOLEAN,               -- FRN also in FCC bulk files or GLEIF
    matched      BOOLEAN NOT NULL       -- FALSE: left out (person-typed or no usable name)
);
CREATE TABLE IF NOT EXISTS rmd_match_links (
    match_id      VARCHAR PRIMARY KEY,
    entity_a      VARCHAR NOT NULL REFERENCES rmd_providers (entity_id),
    entity_b      VARCHAR NOT NULL,     -- frn:/lei: entity in the main database
    target        VARCHAR NOT NULL,     -- 'fcc' or 'gleif'
    model_version VARCHAR NOT NULL,
    score         DOUBLE NOT NULL,
    match_weight  DOUBLE NOT NULL,
    rank          INTEGER NOT NULL,     -- per (entity_a, target)
    name_a        VARCHAR,              -- cleaned names of the best-scoring name pair
    name_b        VARCHAR,
    exact_name    BOOLEAN NOT NULL      -- some cleaned name identical on both sides
);
CREATE TABLE IF NOT EXISTS rmd_match_evidence (
    match_id   VARCHAR NOT NULL REFERENCES rmd_match_links (match_id),
    comparison VARCHAR NOT NULL,
    weight     DOUBLE NOT NULL
);
-- Every (provider, entity) pair with an identical cleaned name, before any scoring or
-- cut (the exact-name count reported next to the 0.9 tier); never the provider's own FRN.
CREATE TABLE IF NOT EXISTS rmd_exact_names (
    entity_a  VARCHAR NOT NULL REFERENCES rmd_providers (entity_id),
    entity_b  VARCHAR NOT NULL,
    target    VARCHAR NOT NULL,         -- 'fcc' or 'gleif'
    name_core VARCHAR NOT NULL,         -- one shared cleaned name (the first, if several)
    PRIMARY KEY (entity_a, entity_b)
);
"""


def connect_staging(path: str | Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")
    con.execute(f"SET threads = {THREADS}")
    con.execute(STAGING_DDL)
    return con


def load_providers(main: Path) -> tuple[str, pa.Table]:
    """(RMD source_id, providers) from the main database, opened read-only."""
    from teleownermap.rmd_coverage import latest_source, provider_table

    con = duckdb.connect(str(main), read_only=True)
    try:
        source_id = latest_source(con)
        provider_table(con, source_id)
        tbl = con.execute("""
            SELECT c.entity_id, e.entity_type, c.is_foreign, c.in_db_before
            FROM rmd_cov c LEFT JOIN entities e USING (entity_id)
        """).to_arrow_table()
    finally:
        con.close()
    return source_id, tbl


def build_inputs(con: duckdb.DuckDBPyConnection, source_id: str, gleif_lei2: str | None,
                 providers: pa.Table) -> dict[str, int]:  # fmt: skip
    """rmd_providers, rmd_input (RMD side), rmd_target_fcc and match_input_gleif in the
    staging file; the main database is attached as `m` and only read."""
    con.execute("DELETE FROM rmd_exact_names")
    con.execute("DELETE FROM rmd_match_evidence")
    con.execute("DELETE FROM rmd_match_links")
    con.execute("DELETE FROM rmd_providers")
    con.register("_providers", providers)
    con.execute(
        "INSERT INTO rmd_providers "
        "SELECT *, coalesce(entity_type <> 'person', TRUE) FROM _providers"
    )
    con.unregister("_providers")
    # prepare's helpers read unqualified main-database tables (on their own cursors, so
    # not TEMP): point them at `m` for this build only.
    for t in MAIN_VIEWS:
        con.execute(f"CREATE OR REPLACE VIEW {t} AS SELECT * FROM m.{t}")
    con.execute("CREATE OR REPLACE TABLE match_input_names "
                "(raw VARCHAR, kind VARCHAR, core VARCHAR, suffix VARCHAR)")  # fmt: skip
    rmd_attrs = """
        SELECT a.* FROM attributes a JOIN records r USING (record_id)
        JOIN rmd_providers p ON p.entity_id = a.entity_id AND p.matched
        WHERE r.source_id = ?
    """
    query, params = f"SELECT value AS raw FROM ({rmd_attrs}) WHERE name = 'name'", [source_id]
    if gleif_lei2:
        query += """
            UNION SELECT legal_name FROM gleif_entities
            WHERE source_id = ? AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
            UNION SELECT unnest(other_names) FROM gleif_entities
            WHERE source_id = ? AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
        """
        params += [gleif_lei2, gleif_lei2]
    _normalize_names(con, query, params, "company")
    con.execute(
        f"""
        CREATE OR REPLACE TABLE rmd_input AS
        WITH ra AS ({rmd_attrs}),
        hashes AS (
            SELECT entity_id,
                nullif(list_distinct(list(hmac_full) FILTER (name = 'address')), []) full_hashes,
                nullif(list_distinct(list(hmac_zip) FILTER (name = 'address')), []) zip_hashes,
                nullif(list_distinct(list(hmac_city) FILTER (name = 'address')), []) city_hashes,
                nullif(list_distinct(list(hmac_full) FILTER (name = 'phone')), []) phone_hashes
            FROM ra WHERE name IN ('address', 'phone') GROUP BY entity_id
        ),
        names AS (
            SELECT DISTINCT ra.entity_id, p.entity_type, n.core, n.suffix
            FROM ra JOIN rmd_providers p USING (entity_id)
            JOIN match_input_names n ON n.raw = ra.value AND n.kind = 'company'
            WHERE ra.name = 'name' AND n.core IS NOT NULL
        )
        SELECT names.entity_id || '|' || row_number() OVER (
                   PARTITION BY names.entity_id ORDER BY core, suffix) AS unique_id,
               names.entity_id, 'rmd' AS source,
               nullif(entity_type, 'unclassified') AS entity_type,
               core AS name_core, suffix, split_part(core, ' ', 1) AS name_token1,
               h.full_hashes, h.zip_hashes, h.city_hashes, h.phone_hashes,
               NULL::VARCHAR[] AS email_hashes
        FROM names LEFT JOIN hashes h USING (entity_id)
        """,
        [source_id],
    )
    con.execute("""UPDATE rmd_providers SET matched = FALSE
                   WHERE entity_id NOT IN (SELECT entity_id FROM rmd_input)""")
    con.execute("CREATE OR REPLACE TABLE rmd_target_fcc AS SELECT * FROM m.match_input_fcc_org")
    tables = ["rmd_input", "rmd_target_fcc"]
    if gleif_lei2:
        _gleif_table(con, gleif_lei2)
        tables.append("match_input_gleif")
    con.execute("DROP TABLE match_input_names")
    for t in MAIN_VIEWS:
        con.execute(f"DROP VIEW {t}")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    counts["providers"], counts["providers_matched"] = con.execute(
        "SELECT count(*), count(*) FILTER (matched) FROM rmd_providers"
    ).fetchone()
    return counts


def exact_names(con: duckdb.DuckDBPyConnection, targets: list[str]) -> dict[str, int]:
    """Fill rmd_exact_names from the built inputs; providers with an exact-name partner."""
    out = {}
    for target in targets:
        table = TARGETS[target][1]
        con.execute(f"""
            INSERT INTO rmd_exact_names
            SELECT r.entity_id, t.entity_id, '{target}', min(r.name_core)
            FROM rmd_input r JOIN {table} t
              ON t.name_core = r.name_core AND t.entity_id <> r.entity_id
            GROUP BY ALL
        """)
        out[f"{target}_providers_exact_name_any_score"] = con.execute(
            "SELECT count(DISTINCT entity_a) FROM rmd_exact_names WHERE target = ?", [target]
        ).fetchone()[0]
    return out


def load_model(name: str, model_dir: Path = MODEL_DIR) -> dict:
    """A saved November model, as a link-only model (RMD on one side)."""
    model = json.loads((model_dir / f"match_model_{name}.json").read_text())
    model["link_type"] = "link_only"
    model.pop("linker_uid", None)
    return model


def model_version(name: str, model: dict) -> str:
    digest = hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()[:10]
    return f"splink{splink.__version__}-rmd_{name}-{digest}"


def store(con: duckdb.DuckDBPyConnection, linker: Linker, target: str, version: str,
          predictions: str) -> dict[str, int]:  # fmt: skip
    """Collapse name-pair predictions to (provider, entity) pairs, keep each provider's
    top K for this target and write rmd_match_links / rmd_match_evidence."""
    directed = f"""
        SELECT CASE WHEN source_l = 'rmd' THEN entity_id_l ELSE entity_id_r END AS a,
               CASE WHEN source_l = 'rmd' THEN entity_id_r ELSE entity_id_l END AS b,
               CASE WHEN source_l = 'rmd' THEN name_core_l ELSE name_core_r END AS name_a,
               CASE WHEN source_l = 'rmd' THEN name_core_r ELSE name_core_l END AS name_b,
               * EXCLUDE (match_weight), match_weight
        FROM {predictions} WHERE gamma_name_core > 0
    """
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _ranked AS
        WITH d AS ({directed}),
        exact AS (SELECT a, b, bool_or(name_a = name_b) AS exact_name FROM d GROUP BY a, b),
        best AS (
            SELECT * FROM d
            QUALIFY row_number() OVER (PARTITION BY a, b ORDER BY match_weight DESC,
                                       name_a, name_b) = 1
        )
        SELECT '{version}:' || best.a || '>' || best.b AS match_id, best.*, exact.exact_name,
               row_number() OVER (PARTITION BY best.a ORDER BY match_weight DESC, best.b)
                   AS rank
        FROM best JOIN exact USING (a, b) QUALIFY rank <= {TOP_K}
    """)
    con.execute(f"""
        INSERT INTO rmd_match_links
        SELECT match_id, a, b, '{target}', '{version}', match_probability, match_weight, rank,
               name_a, name_b, exact_name
        FROM _ranked
    """)
    prior = linker._settings_obj._probability_two_random_records_match
    parts = [f"SELECT match_id, 'Prior: chance two random records match ({prior:.3g})', "
             f"{math.log2(prior / (1 - prior))} FROM _ranked"]  # fmt: skip
    for col, desc, labels, weight_cols in _levels(linker):
        cases = " ".join(f"WHEN {g} THEN '{lbl.replace(chr(39), chr(39) * 2)}'"
                         for g, lbl in labels.items())  # fmt: skip
        weight = " + ".join(f"coalesce({w}, 0)" for w in weight_cols)
        detail = " || ': ' || name_a || ' vs ' || name_b" if col == "name_core" else ""
        parts.append(f"SELECT match_id, '{desc}: ' || CASE gamma_{col} {cases} END{detail}, "
                     f"{weight} FROM _ranked")  # fmt: skip
    con.execute("INSERT INTO rmd_match_evidence " + " UNION ALL ".join(parts))
    n = con.execute(f"""
        SELECT count(*), count(DISTINCT a),
               count(*) FILTER (rank = 1 AND match_probability >= {UNVERIFIED_THRESHOLD}),
               count(DISTINCT a) FILTER (exact_name)
        FROM _ranked
    """).fetchone()
    con.execute("DROP TABLE _ranked")
    keys = ("links", "providers_with_candidates", "rank1_at_threshold", "providers_exact_name")
    return {f"{target}_{k}": v for k, v in zip(keys, n, strict=True)}


def run(staging: Path = STAGING_DB, main: Path = MAIN_DB, model_dir: Path = MODEL_DIR) -> dict:
    """Build inputs, score both targets with the saved models and store the links,
    replacing the earlier run."""
    start = time.monotonic()
    source_id, providers = load_providers(main)
    con = connect_staging(staging)
    con.execute(f"ATTACH {sql_path(main)} AS m (READ_ONLY)")
    row = con.execute(
        "SELECT source_id FROM m.sources WHERE source_type = 'gleif_golden_copy' "
        "AND source_id LIKE '%/lei2' ORDER BY snapshot_label DESC LIMIT 1"
    ).fetchone()
    lei2 = row[0] if row else None
    counts = build_inputs(con, source_id, lei2, providers)
    print(f"inputs: {counts} ({time.monotonic() - start:.0f} s)")
    stored = exact_names(con, ["fcc"] + (["gleif"] if lei2 else []))
    versions: dict = {}
    for target, (name, table) in TARGETS.items():
        if target == "gleif" and not lei2:
            continue
        model = load_model(name, model_dir)
        db = DuckDBAPI(connection=con.cursor())
        dfs = [db.register(t, table_name=t) for t in ("rmd_input", table)]
        linker = Linker(dfs, model, log_level=logging.WARNING)
        preds = linker.inference.predict(threshold_match_weight=0)
        version = model_version(name, model)
        versions[target] = version
        stored |= store(con, linker, target, version, preds.physical_name)
        drop_splink_tables(con)
        print(f"{target}: {time.monotonic() - start:.0f} s")
    con.execute(
        "INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
        [f"match:rmd:{dt.datetime.now(dt.UTC).isoformat()}", __version__,
         [source_id] + ([lei2] if lei2 else []),
         json.dumps({"run": "rmd", "model_versions": versions, "top_k": TOP_K,
                     "unverified_threshold": UNVERIFIED_THRESHOLD, "min_weight": 0,
                     "main_db": str(main), **counts, **stored}),
         dt.datetime.now(dt.UTC).replace(tzinfo=None)],
    )  # fmt: skip
    for t in ("rmd_input", "rmd_target_fcc", "match_input_gleif"):
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.close()
    return {"source": source_id, **versions, **counts, **stored,
            "seconds": round(time.monotonic() - start)}  # fmt: skip


def sample(staging: Path = STAGING_DB, n: int = SAMPLE_N, seed: int = LABEL_SEED) -> list[dict]:
    """A seeded random n of the rank-1 links at score >= the unverified threshold (FCC and
    GLEIF targets pooled), as label rows in staging_label's format (entity IDs only)."""
    con = duckdb.connect(str(staging), read_only=True)
    rows = con.execute(f"""
        SELECT entity_a, entity_b, target, score, exact_name FROM rmd_match_links
        WHERE rank = 1 AND score >= {UNVERIFIED_THRESHOLD} ORDER BY match_id
    """).fetchall()
    con.close()
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    return [{"sample": "rmd", "pair_id": f"rmd-{k:02d}", "left_id": a, "right_id": b,
             "right_source": "frn" if t == "fcc" else t, "score": f"{score:.6f}",
             "exact_name": str(exact).lower(), "label": "", "note": "", "labeled_at": ""}
            for k, (a, b, t, score, exact) in enumerate(picked, 1)]  # fmt: skip


def append_sample(staging: Path = STAGING_DB, labels: Path = LABELS_PATH,
                  n: int = SAMPLE_N) -> list[dict]:  # fmt: skip
    """Append the RMD sample to the label file (never rewrites it); refuses if RMD rows
    are already there."""
    with labels.open(newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise SystemExit(f"{labels}: unexpected columns {reader.fieldnames}")
        if any(r["sample"] == "rmd" for r in reader):
            raise SystemExit(f"{labels} already holds RMD rows; not drawing again")
    rows = sample(staging, n)
    with labels.open("a", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writerows(rows)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "sample"))
    parser.add_argument("--staging", type=Path, default=STAGING_DB)
    parser.add_argument("--main", type=Path, default=MAIN_DB)
    parser.add_argument("--labels", type=Path, default=LABELS_PATH,
                        help="sample: label file to append to")  # fmt: skip
    parser.add_argument("--n", type=int, default=SAMPLE_N)
    args = parser.parse_args()
    if args.command == "run":
        for k, v in run(args.staging, args.main).items():
            print(f"{k}: {v}")
        return
    rows = append_sample(args.staging, args.labels, args.n)
    print(f"appended {len(rows)} RMD links to {args.labels}")


if __name__ == "__main__":
    main()

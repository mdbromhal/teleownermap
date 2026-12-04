"""Match NANP OCN companies to FCC/RMD (FRN) and GLEIF entities, and write the coverage report.

A NANP-only Splink run (docs/decisions.md, 2026-12-03): the main database is attached
read-only, and everything this writes goes to the NANP staging file. `--main` can point at
a merge-variant copy instead (variant B reruns it there).

- Names on both sides go through matching's own cleaning (`normalize_company`), then a
  small published abbreviation table (ABBREVIATIONS) that applies only inside this run.
- NANPA's file has no address, phone or email, so a pair is scored on its name and legal
  form only, with the same hand-set name settings as the other runs. Name-only precision
  is not measured until the user labels a sample, so links are "unverified".
- Candidates: same cleaned name, or same first word and Jaro-Winkler >= 0.88 (as for the
  FCC/GLEIF run). Each OCN keeps its top 5 candidates at any score (docs/decisions.md);
  the coverage report leads with exact cleaned-name links and shows score bands.
- The OCN MULT placeholder carries no cleaned name, so it is never matched.

    python -m teleownermap.matching.nanp run [--staging data/nanp_staging.duckdb]
                                             [--main data/teleownermap.duckdb]
                                             [--model-dir DIR] [--min-weight W]
    python -m teleownermap.matching.nanp report [--out results/nanp_coverage.md]
    python -m teleownermap.matching.nanp lookup 919-555-0142 [more numbers...]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import time
from pathlib import Path

import duckdb
import pyarrow as pa
import splink
from splink import Linker, SettingsCreator
from splink.backends.duckdb import DuckDBAPI

from teleownermap import __version__
from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.matching.model import (
    SEED,
    U_MAX_PAIRS,
    Run,
    _rule,
    name_comparison,
    suffix_comparison,
)
from teleownermap.matching.names import normalize_company
from teleownermap.matching.run import (
    PRIOR_RECALL,
    TOP_K,
    UNVERIFIED_THRESHOLD,
    _levels,
    drop_splink_tables,
    model_version,
)
from teleownermap.schema import connect_nanp, sql_path

STAGING_DB = DEFAULT_DATA_DIR / "nanp_staging.duckdb"
MAIN_DB = DEFAULT_DATA_DIR / "teleownermap.duckdb"
REPORT = Path(__file__).resolve().parents[3] / "results" / "nanp_coverage.md"
NAME_BATCH = 200_000

# Abbreviations in NANPA names (cut off at 50 characters), expanded on both sides of this
# run only. Each was seen in the OCN names; ambiguous ones (TELE, DIST, NO, TELCO) are left.
ABBREVIATIONS = {
    "TEL": "TELEPHONE", "TELECOMM": "TELECOMMUNICATIONS", "COMM": "COMMUNICATIONS",
    "COMMS": "COMMUNICATIONS", "COMMUN": "COMMUNICATIONS", "COOP": "COOPERATIVE",
    "ASSN": "ASSOCIATION", "EXCH": "EXCHANGE", "SVC": "SERVICE", "SVCS": "SERVICES",
    "SYS": "SYSTEMS", "CTY": "COUNTY", "CNTY": "COUNTY",
}  # fmt: skip
BIGRAMS = {("CO", "OP"): "COOPERATIVE", ("TELE", "COMM"): "TELECOMMUNICATIONS",
           ("TELE", "COMMUNICATIONS"): "TELECOMMUNICATIONS"}  # fmt: skip


def expand(core: str | None) -> str | None:
    """Expand ABBREVIATIONS and BIGRAMS in a cleaned name core."""
    if not core:
        return core
    tokens, out, i = core.split(), [], 0
    while i < len(tokens):
        pair = tuple(tokens[i : i + 2])
        if pair in BIGRAMS:
            out.append(BIGRAMS[pair])
            i += 2
            continue
        out.append(ABBREVIATIONS.get(tokens[i], tokens[i]))
        i += 1
    return " ".join(out)


def clean(raw: str | None) -> tuple[str | None, str | None]:
    core, suffix = normalize_company(raw)
    return expand(core), suffix


def _names_table(con: duckdb.DuckDBPyConnection, table: str, query: str) -> None:
    """{table}(raw, core, suffix) for the distinct names `query` returns."""
    con.execute(f"CREATE OR REPLACE TABLE {table} (raw VARCHAR, core VARCHAR, suffix VARCHAR)")
    cur = con.cursor()
    cur.execute(f"SELECT DISTINCT raw FROM ({query}) WHERE raw IS NOT NULL")
    while batch := cur.fetchmany(NAME_BATCH):
        raws = [r for (r,) in batch]
        pairs = [clean(r) for r in raws]
        tbl = pa.table({"raw": raws, "core": [p[0] for p in pairs],
                        "suffix": [p[1] for p in pairs]})  # fmt: skip
        con.register("_batch", tbl)
        con.execute(f"INSERT INTO {table} SELECT * FROM _batch")
        con.unregister("_batch")
    cur.close()


def latest_gleif_lei2(con: duckdb.DuckDBPyConnection) -> str | None:
    row = con.execute(
        "SELECT source_id FROM m.sources WHERE source_type = 'gleif_golden_copy' "
        "AND source_id LIKE '%/lei2' ORDER BY snapshot_label DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else None


def build_inputs(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """nanp_input_ocn (OCN names) and nanp_input_other (FRN and GLEIF company names), in
    the staging file. Reads the main database (attached as `m`) only."""
    lei2 = latest_gleif_lei2(con)
    _names_table(con, "nanp_names_ocn", "SELECT value AS raw FROM attributes "
                 "WHERE name = 'name' AND entity_id LIKE 'ocn:%'")  # fmt: skip
    other = """
        SELECT a.value AS raw FROM m.attributes a JOIN m.entities e USING (entity_id)
        WHERE a.entity_id LIKE 'frn:%' AND a.name = 'name' AND e.entity_type <> 'person'
    """
    if lei2:
        other += f"""
            UNION SELECT legal_name FROM m.gleif_entities
            WHERE source_id = '{lei2}' AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
            UNION SELECT unnest(other_names) FROM m.gleif_entities
            WHERE source_id = '{lei2}' AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
        """
    _names_table(con, "nanp_names_other", other)
    cols = """{eid} || '|' || row_number() OVER (PARTITION BY {eid} ORDER BY core, suffix)
                  AS unique_id, {eid} AS entity_id, '{src}' AS source, core AS name_core,
              suffix, split_part(core, ' ', 1) AS name_token1"""
    con.execute(f"""
        CREATE OR REPLACE TABLE nanp_input_ocn AS
        SELECT {cols.format(eid="entity_id", src="nanp")} FROM (
            SELECT DISTINCT a.entity_id, n.core, n.suffix FROM attributes a
            JOIN nanp_names_ocn n ON n.raw = a.value
            WHERE a.name = 'name' AND a.entity_id LIKE 'ocn:%' AND n.core IS NOT NULL)
    """)
    frn = """
        SELECT DISTINCT a.entity_id, n.core, n.suffix
        FROM m.attributes a JOIN m.entities e USING (entity_id)
        JOIN nanp_names_other n ON n.raw = a.value
        WHERE a.entity_id LIKE 'frn:%' AND a.name = 'name' AND e.entity_type <> 'person'
          AND n.core IS NOT NULL
    """
    parts = [f"SELECT {cols.format(eid='entity_id', src='frn')} FROM ({frn})"]
    if lei2:
        gleif = f"""
            SELECT DISTINCT 'lei:' || g.lei AS entity_id, n.core, n.suffix FROM (
                SELECT lei, legal_name AS raw FROM m.gleif_entities
                WHERE source_id = '{lei2}' AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
                UNION SELECT lei, unnest(other_names) FROM m.gleif_entities
                WHERE source_id = '{lei2}' AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
            ) g JOIN nanp_names_other n ON n.raw = g.raw WHERE n.core IS NOT NULL
        """
        parts.append(f"SELECT {cols.format(eid='entity_id', src='gleif')} FROM ({gleif})")
    con.execute("CREATE OR REPLACE TABLE nanp_input_other AS " + " UNION ALL ".join(parts))
    for t in ("nanp_names_ocn", "nanp_names_other"):
        con.execute(f"DROP TABLE {t}")
    return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("nanp_input_ocn", "nanp_input_other")}  # fmt: skip


def nanp_run() -> Run:
    return Run(
        "org_nanp", ("nanp_input_ocn", "nanp_input_other"), "link_only",
        (name_comparison(), suffix_comparison()),
        (_rule("l.name_core = r.name_core", dedupe=False),
         _rule("l.name_token1 = r.name_token1 AND jaro_winkler_similarity(l.name_core, "
               "r.name_core) >= 0.88", dedupe=False)),
        (_rule("l.name_core = r.name_core", dedupe=False),),
        ("l.name_core = r.name_core AND l.suffix = r.suffix",),
    )  # fmt: skip


def train(con: duckdb.DuckDBPyConnection, run: Run) -> Linker:
    db = DuckDBAPI(connection=con.cursor())
    dfs = [db.register(t, table_name=t) for t in run.tables]
    settings = SettingsCreator(
        link_type=run.link_type,
        comparisons=list(run.comparisons),
        blocking_rules_to_generate_predictions=list(run.blocking),
        retain_intermediate_calculation_columns=True,
        additional_columns_to_retain=["entity_id", "source"],
    )
    linker = Linker(dfs, settings, log_level=logging.WARNING)
    linker.training.estimate_probability_two_random_records_match(
        list(run.deterministic), recall=PRIOR_RECALL
    )
    linker.training.estimate_u_using_random_sampling(max_pairs=U_MAX_PAIRS, seed=SEED)
    for rule in run.em_blocking:
        linker.training.estimate_parameters_using_expectation_maximisation(rule, max_pairs=None)
    return linker


STAGING_MATCH_DDL = """
CREATE TABLE IF NOT EXISTS nanp_match_links (
    match_id      VARCHAR PRIMARY KEY,
    entity_a      VARCHAR NOT NULL REFERENCES entities (entity_id),
    entity_b      VARCHAR NOT NULL,   -- frn:/lei: entity in the main database
    source_b      VARCHAR NOT NULL,   -- 'frn' or 'gleif'
    model_version VARCHAR NOT NULL,
    score         DOUBLE NOT NULL,
    rank          INTEGER NOT NULL,
    name_a        VARCHAR,            -- cleaned names of the best-scoring name pair
    name_b        VARCHAR
);
CREATE TABLE IF NOT EXISTS nanp_match_evidence (
    match_id   VARCHAR NOT NULL REFERENCES nanp_match_links (match_id),
    comparison VARCHAR NOT NULL,
    weight     DOUBLE NOT NULL
);
"""


def store(con: duckdb.DuckDBPyConnection, linker: Linker, version: str,
          predictions: str) -> dict[str, int]:  # fmt: skip
    """Collapse name-pair predictions to (OCN, entity) pairs, keep each OCN's top K and
    write nanp_match_links / nanp_match_evidence, replacing the earlier run."""
    con.execute(STAGING_MATCH_DDL)
    directed = f"""
        SELECT CASE WHEN source_l = 'nanp' THEN entity_id_l ELSE entity_id_r END AS a,
               CASE WHEN source_l = 'nanp' THEN entity_id_r ELSE entity_id_l END AS b,
               CASE WHEN source_l = 'nanp' THEN source_r ELSE source_l END AS source_b,
               CASE WHEN source_l = 'nanp' THEN name_core_l ELSE name_core_r END AS name_a,
               CASE WHEN source_l = 'nanp' THEN name_core_r ELSE name_core_l END AS name_b,
               * EXCLUDE (match_weight), match_weight
        FROM {predictions} WHERE gamma_name_core > 0
    """
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE _ranked AS
        WITH best AS (
            SELECT * FROM ({directed}) d
            QUALIFY row_number() OVER (PARTITION BY a, b ORDER BY match_weight DESC,
                                       name_a, name_b) = 1
        )
        SELECT '{version}:' || a || '>' || b AS match_id, *,
               row_number() OVER (PARTITION BY a ORDER BY match_weight DESC, b) AS rank
        FROM best QUALIFY rank <= {TOP_K}
    """)
    con.execute("DELETE FROM nanp_match_evidence")
    con.execute("DELETE FROM nanp_match_links")
    con.execute(f"""
        INSERT INTO nanp_match_links
        SELECT match_id, a, b, source_b, '{version}', match_probability, rank, name_a, name_b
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
    con.execute("INSERT INTO nanp_match_evidence " + " UNION ALL ".join(parts))
    n = con.execute(
        "SELECT count(*), count(DISTINCT a), "
        f"count(*) FILTER (rank = 1 AND match_probability >= {UNVERIFIED_THRESHOLD}) "
        "FROM _ranked"
    ).fetchone()
    con.execute("DROP TABLE _ranked")
    return {"links": n[0], "ocns_with_candidates": n[1], "rank1_at_threshold": n[2]}


def run(staging: Path = STAGING_DB, main: Path = MAIN_DB, model_dir: Path | None = None,
        min_weight: float | None = None) -> dict:  # fmt: skip
    """Train, score and store. Every blocked pair is kept by default, all unverified (the
    other runs drop pairs below match weight 0, which here would drop exact-name links
    where one side has no legal form; docs/decisions.md). `min_weight` restores a cut."""
    con = connect_nanp(staging)
    con.execute(f"ATTACH {sql_path(main)} AS m (READ_ONLY)")
    start = time.monotonic()
    counts = build_inputs(con)
    print(f"inputs: {counts} ({time.monotonic() - start:.0f} s)")
    r = nanp_run()
    linker = train(con, r)
    model = linker.misc.save_model_to_json()
    version = model_version(r, model)
    if model_dir:
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / "match_model_org_nanp.json").write_text(json.dumps(model, indent=2))
    preds = linker.inference.predict(threshold_match_weight=min_weight)
    stored = store(con, linker, version, preds.physical_name)
    prior = linker._settings_obj._probability_two_random_records_match
    con.execute(
        "INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
        [f"match:{version}:{dt.datetime.now(dt.UTC).isoformat()}", __version__,
         [s for (s,) in con.execute("SELECT source_id FROM sources").fetchall()],
         json.dumps({"run": r.name, "model_version": version, "prior": prior,
                     "prior_recall": PRIOR_RECALL, "top_k": TOP_K,
                     "unverified_threshold": UNVERIFIED_THRESHOLD, "seed": SEED,
                     "min_weight": min_weight, "main_db": str(main), "abbreviations": ABBREVIATIONS,
                     "bigrams": {" ".join(k): v for k, v in BIGRAMS.items()}, **counts,
                     **stored}),
         dt.datetime.now(dt.UTC).replace(tzinfo=None)],
    )  # fmt: skip
    drop_splink_tables(con)
    con.close()
    report = {"model_version": version, "prior": prior, "splink": splink.__version__,
              **counts, **stored, "seconds": round(time.monotonic() - start)}  # fmt: skip
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "report", "lookup"))
    parser.add_argument("numbers", nargs="*", help="lookup: phone numbers or NPA-NXX codes")
    parser.add_argument("--staging", type=Path, default=STAGING_DB)
    parser.add_argument("--main", type=Path, default=MAIN_DB)
    parser.add_argument("--out", type=Path, default=REPORT)
    parser.add_argument(
        "--model-dir", type=Path, help="run: also save the model here (default: not saved)"
    )
    parser.add_argument("--min-weight", type=float,
                        help="run: drop pairs below this match weight (default: none)")  # fmt: skip
    args = parser.parse_args()
    if args.command == "lookup":
        from teleownermap.nanp_lookup import lookup_numbers

        if not args.numbers:
            parser.error("lookup needs at least one phone number")
        try:
            results = lookup_numbers(args.numbers, args.staging, args.main)
        except ValueError as e:
            parser.error(str(e))
        print("\n\n".join(str(r) for r in results))
        return
    if args.command == "run":
        for k, v in run(args.staging, args.main, args.model_dir, args.min_weight).items():
            print(f"{k}: {v}")
    else:
        from teleownermap.nanp_coverage import write_report

        write_report(args.staging, args.main, args.out)
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()

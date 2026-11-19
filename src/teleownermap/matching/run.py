"""Train the Splink models, score candidate pairs and store "possibly same" links.

Links are stored per dropdown: entity_a is the FRN entity whose candidates are listed,
entity_b a candidate, rank its place (1 = most likely), kept to the top 5 with match weight
above 0 and names at least fairly similar (Jaro-Winkler >= 0.88): pairs that only share
contact details are "shares contact details" evidence instead. A pair of FRN entities
therefore appears once in each one's list. Links are never chained or clustered. Each link's
`match_evidence` rows (the prior plus one row per comparison) add up to its match weight, so
a score is never a black box.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
from pathlib import Path

import duckdb
import splink
from splink import Linker, SettingsCreator
from splink.backends.duckdb import DuckDBAPI

from teleownermap import __version__
from teleownermap.ingest import gleif
from teleownermap.matching.model import NOT_SAME, SEED, U_MAX_PAIRS, Run, runs
from teleownermap.matching.prepare import NAME_CONFLICT_FLAG

TOP_K = 5
UNVERIFIED_THRESHOLD = 0.9  # rank-1 candidates at or above this enter the unverified view
PRIOR_RECALL = 0.6  # assumed share of true matches the near-certain rules find


def train(con: duckdb.DuckDBPyConnection, run: Run) -> Linker:
    # Splink gets its own cursor (same database, memory and thread caps): DuckDB 2.0 refuses
    # new work on a connection whose last result wasn't fully fetched.
    db = DuckDBAPI(connection=con.cursor())
    dfs = [db.register(t, table_name=t) for t in run.tables]
    settings = SettingsCreator(
        link_type=run.link_type,
        comparisons=list(run.comparisons),
        blocking_rules_to_generate_predictions=list(run.blocking),
        retain_intermediate_calculation_columns=True,
        additional_columns_to_retain=["entity_id", "source"],
    )
    linker = Linker(dfs if len(dfs) > 1 else dfs[0], settings, log_level=logging.WARNING)
    dedupe = run.link_type != "link_only"
    rules = [f"{r} AND {NOT_SAME}" if dedupe else r for r in run.deterministic]
    linker.training.estimate_probability_two_random_records_match(rules, recall=PRIOR_RECALL)
    linker.training.estimate_u_using_random_sampling(max_pairs=U_MAX_PAIRS, seed=SEED)
    for rule in run.em_blocking:
        linker.training.estimate_parameters_using_expectation_maximisation(rule, max_pairs=None)
    return linker


def model_version(run: Run, model: dict) -> str:
    digest = hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()[:10]
    return f"splink{splink.__version__}-{run.name}-{digest}"


LABELS = {
    "name_core": "Name",
    "suffix": "Legal form",
    "address": "Address",
    "contact": "Contact details",
    "phone_hashes": "Phone",
    "email_hashes": "Email",
    "entity_type": "Entity type",
}


def _levels(linker: Linker) -> list[tuple[str, str, dict[int, str], list[str]]]:
    """(output column, label, {gamma: level label}, weight columns Splink sums) per
    comparison; the weight columns include the name-frequency adjustment."""
    out = []
    for c in linker._settings_obj.comparisons:
        labels = {lvl.comparison_vector_value: lvl.label_for_charts for lvl in c.comparison_levels}
        col = c.output_column_name
        out.append((col, LABELS.get(col, col), labels, list(c._match_weight_columns_to_sum)))
    return out


def store(con: duckdb.DuckDBPyConnection, run: Run, linker: Linker, version: str,
          predictions: str, sources: dict[str, str] | None) -> dict[str, int]:  # fmt: skip
    """Collapse name-pair predictions to entity pairs, rank, promote GLEIF candidates and
    write match_links/match_evidence. Replaces this run's earlier links."""
    dedupe = run.link_type != "link_only"
    # Rank on IDs and weights only (memory), then join back for the kept candidates.
    slim = "unique_id_l AS ul, unique_id_r AS ur, match_weight"
    if dedupe:
        directed = f"""
            SELECT entity_id_l AS a, entity_id_r AS b, name_core_l AS name_a,
                   name_core_r AS name_b, {slim} FROM {predictions} WHERE gamma_name_core > 0
            UNION ALL
            SELECT entity_id_r, entity_id_l, name_core_r, name_core_l, {slim}
            FROM {predictions} WHERE gamma_name_core > 0
        """
    else:  # the FCC side is always entity_a
        directed = f"""
            SELECT CASE WHEN source_l = 'fcc' THEN entity_id_l ELSE entity_id_r END AS a,
                   CASE WHEN source_l = 'fcc' THEN entity_id_r ELSE entity_id_l END AS b,
                   CASE WHEN source_l = 'fcc' THEN name_core_l ELSE name_core_r END AS name_a,
                   CASE WHEN source_l = 'fcc' THEN name_core_r ELSE name_core_l END AS name_b,
                   {slim} FROM {predictions} WHERE gamma_name_core > 0
        """
    con.execute("SET preserve_insertion_order = false")
    con.execute(f"""
        CREATE OR REPLACE TABLE match_ranked_ids AS
        WITH best AS (
            SELECT * FROM ({directed}) d
            QUALIFY row_number() OVER (PARTITION BY a, b ORDER BY match_weight DESC,
                                       name_a, name_b) = 1
        )
        SELECT *, row_number() OVER (PARTITION BY a ORDER BY match_weight DESC, b) AS rank
        FROM best QUALIFY rank <= {TOP_K}
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE _ranked AS
        SELECT '{version}:' || k.a || '>' || k.b AS match_id, k.a, k.b, k.name_a, k.name_b,
               k.rank, p.* EXCLUDE (match_weight), p.match_weight
        FROM match_ranked_ids k JOIN {predictions} p
          ON p.unique_id_l = k.ul AND p.unique_id_r = k.ur
    """)
    con.execute("DROP TABLE match_ranked_ids")
    if not dedupe and sources:
        seeds = [b[4:] for (b,) in con.execute("SELECT DISTINCT b FROM _ranked").fetchall()]
        gleif.promote(con, seeds, sources)
    run_prefix = f"splink%-{run.name}-%"
    con.execute("DELETE FROM match_evidence WHERE match_id IN (SELECT match_id FROM "
                "match_links WHERE model_version LIKE ?)", [run_prefix])  # fmt: skip
    con.execute("DELETE FROM match_links WHERE model_version LIKE ?", [run_prefix])
    con.execute(f"""
        INSERT INTO match_links (match_id, entity_a, entity_b, model_version, score, rank)
        SELECT match_id, a, b, '{version}', match_probability, rank FROM _ranked
    """)
    prior = linker._settings_obj._probability_two_random_records_match
    prior_weight = math.log2(prior / (1 - prior))
    parts = [f"""
        SELECT match_id, 'Prior: chance two random records match ({prior:.3g})', {prior_weight},
               NULL::VARCHAR[] FROM _ranked
    """]  # fmt: skip
    for col, desc, labels, weight_cols in _levels(linker):
        cases = " ".join(f"WHEN {g} THEN '{lbl.replace(chr(39), chr(39) * 2)}'"
                         for g, lbl in labels.items())  # fmt: skip
        weight = " + ".join(f"coalesce({w}, 0)" for w in weight_cols)
        detail = " || ': ' || name_a || ' vs ' || name_b" if col == "name_core" else ""
        parts.append(f"""
            SELECT match_id, '{desc}: ' || CASE gamma_{col} {cases} END{detail},
                   {weight}, NULL::VARCHAR[] FROM _ranked
        """)
    con.execute("INSERT INTO match_evidence (match_id, comparison, weight, record_ids) "
                + " UNION ALL ".join(parts))  # fmt: skip
    con.execute(f"""
        INSERT INTO match_evidence (match_id, comparison, weight, record_ids)
        SELECT r.match_id, 'Flag: ' || c.entity_id || ' {NAME_CONFLICT_FLAG}', 0, NULL
        FROM _ranked r JOIN frn_name_conflicts c ON c.entity_id IN (r.a, r.b)
    """)
    n = con.execute("SELECT count(*), count(DISTINCT a), "
                    f"count(*) FILTER (rank = 1 AND match_probability >= {UNVERIFIED_THRESHOLD})"
                    " FROM _ranked").fetchone()  # fmt: skip
    con.execute("DROP TABLE _ranked")
    return {"links": n[0], "entities_with_candidates": n[1], "rank1_at_threshold": n[2]}


def run_all(con: duckdb.DuckDBPyConnection, names: list[str] | None = None,
            model_dir: Path | None = None) -> dict[str, dict]:  # fmt: skip
    """Train and score each named run (default: all three); return counts per run."""
    from teleownermap.matching.prepare import latest_gleif_sources

    sources = latest_gleif_sources(con)
    report: dict[str, dict] = {}
    for name, run in runs().items():
        if names and name not in names:
            continue
        if run.link_type == "link_only" and not sources:
            continue
        if any(con.execute(f"SELECT count(*) < 2 FROM {t}").fetchone()[0] for t in run.tables):
            report[name] = {"skipped": "too few records"}
            continue
        linker = train(con, run)
        model = linker.misc.save_model_to_json()
        version = model_version(run, model)
        if model_dir:
            model_dir.mkdir(parents=True, exist_ok=True)
            (model_dir / f"match_model_{name}.json").write_text(json.dumps(model, indent=2))
        preds = linker.inference.predict(threshold_match_weight=0)
        counts = store(con, run, linker, version, preds.physical_name, sources)
        prior = linker._settings_obj._probability_two_random_records_match
        con.execute(
            "INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
            [f"match:{version}:{dt.datetime.now(dt.UTC).isoformat()}", __version__,
             sorted(s for s in (sources or {}).values()),
             json.dumps({"run": name, "model_version": version, "prior": prior,
                         "prior_recall": PRIOR_RECALL, "top_k": TOP_K,
                         "unverified_threshold": UNVERIFIED_THRESHOLD, "seed": SEED, **counts}),
             dt.datetime.now(dt.UTC).replace(tzinfo=None)],
        )  # fmt: skip
        report[name] = {"model_version": version, "prior": prior, **counts}
        drop_splink_tables(con)
    for table in ("match_input_names", "match_input_gleif", "match_input_fcc_hashes"):
        con.execute(f"DROP TABLE IF EXISTS {table}")
    return report


def drop_splink_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Splink keeps its working tables (blocked pairs, comparison vectors, predictions) in
    the database; they are rebuilt on every run, so drop them."""
    for (table,) in con.execute(
        "SELECT table_name FROM duckdb_tables() WHERE table_name LIKE '\\_\\_splink\\_\\_%' "
        "ESCAPE '\\'"
    ).fetchall():
        con.execute(f'DROP TABLE IF EXISTS "{table}"')
    for (view,) in con.execute(
        "SELECT view_name FROM duckdb_views() WHERE view_name LIKE '\\_\\_splink\\_\\_%' "
        "ESCAPE '\\'"
    ).fetchall():
        con.execute(f'DROP VIEW IF EXISTS "{view}"')

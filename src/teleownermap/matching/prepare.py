"""Build the tables Splink compares. Rebuildable; every table is prefixed `match_input_`.

One row per (entity, distinct normalized name): an FRN entity or GLEIF record with several
names gets several rows, and a pair of entities is scored by its best-scoring name pair.
Addresses, phones and emails are lists of the keyed hashes already stored, so no plain
personal value is read. Only FRN entities are matched (FRN-less contacts and certifiers are
evidence only), and GLEIF sole proprietors are left out of the company run.
"""

from __future__ import annotations

import duckdb
import pyarrow as pa

from teleownermap.matching.names import normalize_company, normalize_person

NAME_BATCH = 200_000
# Columns shared by every input table (Splink needs identical columns to link tables).
COLUMNS = ("unique_id", "entity_id", "source", "entity_type", "name_core", "suffix",
           "name_token1", "full_hashes", "zip_hashes", "city_hashes",
           "phone_hashes", "email_hashes")  # fmt: skip


def latest_gleif_sources(con: duckdb.DuckDBPyConnection) -> dict[str, str] | None:
    """{"lei2": ..., "rr": ..., "repex": ...} for the newest staged GLEIF snapshot."""
    rows = con.execute(
        "SELECT source_id FROM sources WHERE source_type = 'gleif_golden_copy' "
        "ORDER BY snapshot_label DESC"
    ).fetchall()
    found: dict[str, str] = {}
    for (sid,) in rows:
        kind = sid.rsplit("/", 1)[-1]
        found.setdefault(kind, sid)
    return found if {"lei2", "rr", "repex"} <= found.keys() else None


def _normalize_names(con: duckdb.DuckDBPyConnection, query: str, params: list, kind: str) -> None:
    """Fill match_input_names(raw, kind, core, suffix) for the distinct names `query` returns."""
    cur = con.cursor()
    cur.execute(f"SELECT DISTINCT raw FROM ({query}) WHERE raw IS NOT NULL", params)
    while batch := cur.fetchmany(NAME_BATCH):
        raws = [r for (r,) in batch]
        if kind == "person":
            pairs = [(normalize_person(r), None) for r in raws]
        else:
            pairs = [normalize_company(r) for r in raws]
        cores, suffixes = [p[0] for p in pairs], [p[1] for p in pairs]
        tbl = pa.table({"raw": raws, "kind": [kind] * len(raws), "core": cores,
                        "suffix": suffixes})  # fmt: skip
        con.register("_names_batch", tbl)
        con.execute("INSERT INTO match_input_names SELECT * FROM _names_batch")
        con.unregister("_names_batch")
    cur.close()


def _hash_lists(con: duckdb.DuckDBPyConnection) -> None:
    """Per FRN entity: distinct address, phone and email hashes (NULL when none)."""
    con.execute("""
        CREATE OR REPLACE TABLE match_input_fcc_hashes AS
        SELECT entity_id,
               nullif(list_distinct(list(hmac_full) FILTER (name = 'address')), []) full_hashes,
               nullif(list_distinct(list(hmac_zip) FILTER (name = 'address')), []) zip_hashes,
               nullif(list_distinct(list(hmac_city) FILTER (name = 'address')), []) city_hashes,
               nullif(list_distinct(list(hmac_full) FILTER (name = 'phone')), []) phone_hashes,
               nullif(list_distinct(list(hmac_full) FILTER (name = 'email')), []) email_hashes
        FROM attributes
        WHERE entity_id LIKE 'frn:%' AND name IN ('address', 'phone', 'email')
        GROUP BY entity_id
    """)


def _fcc_table(con: duckdb.DuckDBPyConnection, table: str, kind: str) -> None:
    person = kind == "person"
    con.execute(f"""
        CREATE OR REPLACE TABLE {table} AS
        WITH names AS (
            SELECT DISTINCT a.entity_id, e.entity_type, n.core, n.suffix
            FROM attributes a
            JOIN entities e USING (entity_id)
            JOIN match_input_names n ON n.raw = a.value AND n.kind = '{kind}'
            WHERE a.entity_id LIKE 'frn:%' AND a.name = 'name' AND n.core IS NOT NULL
              AND e.entity_type {"=" if person else "<>"} 'person'
        )
        SELECT names.entity_id || '|' || row_number() OVER (
                   PARTITION BY names.entity_id ORDER BY core, suffix) AS unique_id,
               names.entity_id, 'fcc' AS source,
               nullif(entity_type, 'unclassified') AS entity_type,
               core AS name_core, suffix, split_part(core, ' ', 1) AS name_token1,
               h.full_hashes, h.zip_hashes, h.city_hashes, h.phone_hashes, h.email_hashes
        FROM names LEFT JOIN match_input_fcc_hashes h USING (entity_id)
    """)


NAME_CONFLICT_JW = 0.88  # names less similar than this are "unrelated"
NAME_CONFLICT_FLAG = (
    "carries unrelated names in FCC records (renamed, or one FRN used for several organizations)"
)


def _name_conflicts(con: duckdb.DuckDBPyConnection) -> None:
    """Flag FRNs with at least two normalized names less similar than NAME_CONFLICT_JW."""
    con.execute("DELETE FROM frn_name_conflicts")
    con.execute(f"""
        INSERT INTO frn_name_conflicts
        WITH n AS (
            SELECT DISTINCT entity_id, name_core FROM match_input_fcc_org
            UNION SELECT DISTINCT entity_id, name_core FROM match_input_fcc_person
        ),
        flagged AS (
            SELECT DISTINCT a.entity_id FROM n a JOIN n b
              ON a.entity_id = b.entity_id AND a.name_core < b.name_core
            WHERE jaro_winkler_similarity(a.name_core, b.name_core) < {NAME_CONFLICT_JW}
        )
        SELECT f.entity_id, list(DISTINCT a.value ORDER BY a.value)
        FROM flagged f JOIN attributes a ON a.entity_id = f.entity_id AND a.name = 'name'
        GROUP BY f.entity_id
    """)


GLEIF_TYPES = {"GENERAL": "company", "FUND": "company", "BRANCH": "company",
               "RESIDENT_GOVERNMENT_ENTITY": "government",
               "INTERNATIONAL_ORGANIZATION": "government"}  # fmt: skip


def _gleif_table(con: duckdb.DuckDBPyConnection, lei2: str) -> None:
    cases = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in GLEIF_TYPES.items())
    con.execute(
        f"""
        CREATE OR REPLACE TABLE match_input_gleif AS
        WITH raw AS (
            SELECT lei, category, legal_name AS raw FROM gleif_entities
            WHERE source_id = $1 AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
            UNION
            SELECT lei, category, unnest(other_names) FROM gleif_entities
            WHERE source_id = $1 AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
        ),
        names AS (
            SELECT DISTINCT r.lei, r.category, n.core, n.suffix
            FROM raw r JOIN match_input_names n ON n.raw = r.raw AND n.kind = 'company'
            WHERE n.core IS NOT NULL
        )
        SELECT 'lei:' || n.lei || '|' || row_number() OVER (
                   PARTITION BY n.lei ORDER BY core, suffix) AS unique_id,
               'lei:' || n.lei AS entity_id, 'gleif' AS source,
               CASE n.category {cases} ELSE NULL END AS entity_type,
               core AS name_core, suffix, split_part(core, ' ', 1) AS name_token1,
               nullif(list_filter([g.legal_hmac_full, g.hq_hmac_full],
                   lambda x: x IS NOT NULL), []) AS full_hashes,
               nullif(list_distinct(list_filter([g.legal_hmac_zip, g.hq_hmac_zip],
                   lambda x: x IS NOT NULL)), []) AS zip_hashes,
               nullif(list_distinct(list_filter([g.legal_hmac_city, g.hq_hmac_city],
                   lambda x: x IS NOT NULL)), []) AS city_hashes,
               NULL::VARCHAR[] AS phone_hashes, NULL::VARCHAR[] AS email_hashes
        FROM names n JOIN gleif_entities g ON g.lei = n.lei AND g.source_id = $1
        """,
        [lei2],
    )


def build_inputs(con: duckdb.DuckDBPyConnection, *, gleif_lei2: str | None) -> dict[str, int]:
    """Create match_input_fcc_org, match_input_fcc_person and (if GLEIF is staged)
    match_input_gleif. Returns row counts."""
    con.execute("CREATE OR REPLACE TABLE match_input_names "
                "(raw VARCHAR, kind VARCHAR, core VARCHAR, suffix VARCHAR)")  # fmt: skip
    fcc_names = """
        SELECT a.value AS raw FROM attributes a JOIN entities e USING (entity_id)
        WHERE a.entity_id LIKE 'frn:%' AND a.name = 'name' AND e.entity_type {} 'person'
    """
    _normalize_names(con, fcc_names.format("="), [], "person")
    company_query = fcc_names.format("<>")
    params: list = []
    if gleif_lei2:
        company_query += """
            UNION SELECT legal_name FROM gleif_entities
            WHERE source_id = ? AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
            UNION SELECT unnest(other_names) FROM gleif_entities
            WHERE source_id = ? AND category IS DISTINCT FROM 'SOLE_PROPRIETOR'
        """
        params = [gleif_lei2, gleif_lei2]
    _normalize_names(con, company_query, params, "company")
    _hash_lists(con)
    _fcc_table(con, "match_input_fcc_org", "company")
    _fcc_table(con, "match_input_fcc_person", "person")
    _name_conflicts(con)
    tables = ["match_input_fcc_org", "match_input_fcc_person"]
    if gleif_lei2:
        _gleif_table(con, gleif_lei2)
        tables.append("match_input_gleif")
    return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}

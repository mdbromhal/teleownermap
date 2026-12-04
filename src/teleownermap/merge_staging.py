"""Load the NANP and RMD staging results into a *copy* of the main database (merge variants).

Decided 2026-12-04 (docs/decisions.md): the merge is built side by side with the current
results, each variant in its own copy of the main database, never in
`data/teleownermap.duckdb` itself. This module refuses to write to the main database.

- `load_nanp`: the NANP import (source, records, OCN entities, attributes, identifiers,
  same-name evidence links, number blocks) copied as-is from `data/nanp_staging.duckdb`.
- `load_links`: the stored NANP and RMD "possibly same" links (top 5 per entity and target,
  with their evidence) added to `match_links` / `match_evidence`, with each link's own
  model version; GLEIF candidates not yet promoted are promoted with their parent chains,
  as the November GLEIF run did. The unverified-matches view then uses rank-1 links at
  score >= 0.9, as for every other link (no rule changes).

Variant A = copy + `load_nanp` + `load_links` (no retraining). Variant B (full rerun) can
reuse `load_nanp` before rerunning matching.

    python -m teleownermap.merge_staging --db data/teleownermap.merged_a.duckdb [--nanp]
                                         [--links [--no-rmd]] [--nanp-staging PATH]
                                         [--rmd-staging PATH]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

from teleownermap.ingest import gleif
from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.matching.prepare import latest_gleif_sources
from teleownermap.schema import NANP_DDL, connect, sql_path

MAIN_DB = DEFAULT_DATA_DIR / "teleownermap.duckdb"
NANP_STAGING = DEFAULT_DATA_DIR / "nanp_staging.duckdb"
RMD_STAGING = DEFAULT_DATA_DIR / "rmd_staging.duckdb"
# Main-schema tables the NANP import fills, in foreign-key order.
NANP_TABLES = ("sources", "records", "entities", "entity_records", "identifiers",
               "attributes", "relationships", "number_blocks")  # fmt: skip


def _guard(db: Path, main: Path = MAIN_DB) -> None:
    if main.exists() and db.resolve() == main.resolve():
        raise SystemExit(f"refusing to write to the main database {main}; use a copy")


def load_nanp(con: duckdb.DuckDBPyConnection, staging: Path = NANP_STAGING) -> dict[str, int]:
    """Copy the NANP import into `con`; replaces an earlier copy of the same source."""
    con.execute(NANP_DDL)
    con.execute(f"ATTACH {sql_path(staging)} AS n (READ_ONLY)")
    try:
        (source,) = con.execute("SELECT source_id FROM n.sources").fetchone()
        if con.execute("SELECT count(*) FROM sources WHERE source_id = ?", [source]).fetchone()[0]:
            raise SystemExit(f"{source} is already loaded in this database")
        counts = {}
        for t in NANP_TABLES:
            cols = ", ".join(c for (c,) in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ? "
                "AND table_catalog = current_database() ORDER BY ordinal_position", [t]
            ).fetchall())  # fmt: skip
            con.execute(f"INSERT INTO {t} ({cols}) SELECT {cols} FROM n.{t}")
            counts[t] = con.execute(f"SELECT count(*) FROM n.{t}").fetchone()[0]
    finally:
        con.execute("DETACH n")
    return counts


def _add_links(con, alias: str, links: str, evidence: str, b_col: str = "entity_b") -> int:
    con.execute(f"""
        INSERT INTO match_links (match_id, entity_a, entity_b, model_version, score, rank)
        SELECT match_id, entity_a, {b_col}, model_version, score, rank FROM {alias}.{links}
        WHERE match_id NOT IN (SELECT match_id FROM match_links)
    """)
    con.execute(f"""
        INSERT INTO match_evidence (match_id, comparison, weight, record_ids)
        SELECT e.match_id, e.comparison, e.weight, NULL FROM {alias}.{evidence} e
        WHERE e.match_id IN (SELECT match_id FROM {alias}.{links})
          AND e.match_id NOT IN (SELECT match_id FROM match_evidence)
    """)
    return con.execute(f"SELECT count(*) FROM {alias}.{links}").fetchone()[0]


def load_links(con: duckdb.DuckDBPyConnection, nanp: Path | None = NANP_STAGING,
               rmd: Path | None = RMD_STAGING) -> dict[str, int]:  # fmt: skip
    """Add the stored NANP and RMD links; promote missing GLEIF candidates first."""
    staged = [(p, a, t) for p, a, t in ((nanp, "n", "nanp"), (rmd, "r", "rmd")) if p]
    leis: set[str] = set()
    for path, alias, t in staged:
        con.execute(f"ATTACH {sql_path(path)} AS {alias} (READ_ONLY)")
        leis |= {b[4:] for (b,) in con.execute(
            f"SELECT DISTINCT entity_b FROM {alias}.{t}_match_links WHERE entity_b LIKE 'lei:%' "
            "AND entity_b NOT IN (SELECT entity_id FROM entities)").fetchall()}  # fmt: skip
        con.execute(f"DETACH {alias}")
    # Promote with nothing attached: gleif.promote reads column lists by table name only.
    sources = latest_gleif_sources(con)
    if leis and not sources:
        raise SystemExit("GLEIF candidates need the staged GLEIF snapshot")
    counts = {"gleif_promoted": len(gleif.promote(con, sorted(leis), sources)) if leis else 0}
    for path, alias, t in staged:
        con.execute(f"ATTACH {sql_path(path)} AS {alias} (READ_ONLY)")
        try:
            counts[f"{t}_links"] = _add_links(con, alias, f"{t}_match_links",
                                              f"{t}_match_evidence")  # fmt: skip
        finally:
            con.execute(f"DETACH {alias}")
    return counts


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, required=True, help="a copy of the main database")
    p.add_argument("--nanp", action="store_true", help="load the NANP import")
    p.add_argument("--links", action="store_true", help="load the NANP and RMD links")
    p.add_argument("--nanp-staging", type=Path, default=NANP_STAGING)
    p.add_argument("--rmd-staging", type=Path, default=RMD_STAGING)
    p.add_argument(
        "--no-rmd",
        action="store_true",
        help="with --links: NANP links only (variant B gets RMD links from its rerun)",
    )
    args = p.parse_args()
    if not (args.nanp or args.links):
        p.error("nothing to do: pass --nanp, --links or both")
    _guard(args.db)
    con = connect(args.db)
    if args.nanp:
        print("nanp:", load_nanp(con, args.nanp_staging))
    if args.links:
        rmd = None if args.no_rmd else args.rmd_staging
        print("links:", load_links(con, args.nanp_staging, rmd))
    con.close()


if __name__ == "__main__":
    main()

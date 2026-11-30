"""How much of the Robocall Mitigation Database our ownership data covers.

For every voice provider in the newest RMD snapshot: was it already in the database (from
FCC's bulk files or GLEIF), does anything record who owns it, how far up does the recorded
ownership go, and how complete is it? Split by domestic/foreign and provider type. Shared
contact details are reported as counts only: the report never prints a contact person's
name or phone.

"Recorded owner" means an equity or nominee link, or a Form 602 named indirect holder or
named holding, from a source other than the RMD (the RMD itself names no owners). How
complete the ownership is comes from the documented metrics view on a fixed random sample
of providers with owners, since running every view on all of them would take hours.

    python -m teleownermap.rmd_coverage [--db PATH] [--sample 200]
"""

from __future__ import annotations

import argparse
import datetime as dt
import random
import time
from pathlib import Path

import duckdb

from teleownermap.metrics.from_db import NAMED_TYPES, filing_rule, load_graph
from teleownermap.metrics.ownership import analyze_range

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "rmd_coverage.md"
DEFAULT_DB = ROOT / "data" / "teleownermap.duckdb"
SNAPSHOT = dt.date(2026, 10, 25)  # newest FCC ownership snapshot
MAX_HOPS = 8


def latest_source(con: duckdb.DuckDBPyConnection) -> str:
    row = con.execute(
        "SELECT source_id FROM sources WHERE source_type = 'fcc_rmd' "
        "ORDER BY snapshot_label DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise SystemExit("no RMD snapshot loaded; run `python -m teleownermap.ingest rmd`")
    return row[0]


def provider_table(con: duckdb.DuckDBPyConnection, source_id: str) -> None:
    """TEMP table rmd_cov: one row per provider entity with the facts the report counts."""
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE rmd_rows AS
        SELECT er.entity_id, r.record_id,
               json_extract_string(r.raw, 'foreign_voice_provider') = 'Yes' AS is_foreign,
               json_extract_string(r.raw, 'voice_service_provider_choice') = 'Yes' AS voice,
               json_extract_string(r.raw, 'gateway_provider_choice') = 'Yes' AS gateway,
               json_extract_string(r.raw, 'intermediate_provider_choice') = 'Yes' AS intermediate,
               lower(coalesce(json_extract_string(r.raw, 'previous_dba_names'), 'none'))
                   NOT IN ('none', '', 'n/a') AS has_previous,
               json_extract_string(r.raw, 'implementation') AS implementation
        FROM records r JOIN entity_records er USING (record_id)
        WHERE r.source_id = ? AND er.entity_id NOT LIKE '%/contact'
          AND (er.entity_id LIKE 'frn:%' AND er.entity_id = 'frn:' ||
               json_extract_string(r.raw, 'frn') OR er.entity_id = r.record_id)
        """,
        [source_id],
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE rmd_cov AS
        WITH p AS (
            SELECT entity_id, bool_or(is_foreign) is_foreign, bool_or(voice) voice,
                   bool_or(gateway) gateway, bool_or(intermediate) intermediate,
                   bool_or(has_previous) has_previous, count(*) filings,
                   any_value(implementation) implementation
            FROM rmd_rows GROUP BY entity_id
        ),
        other_src AS (
            SELECT DISTINCT er.entity_id FROM entity_records er JOIN records r USING (record_id)
            WHERE r.source_id <> ? AND list_contains((SELECT list(entity_id) FROM p),
                                                     er.entity_id)
        ),
        owned AS (
            SELECT DISTINCT subject_entity_id AS entity_id,
                   bool_or(graph IN ('equity', 'nominee')) AS documented_owner,
                   bool_or(list_contains(?, interest_type)) AS named_owner
            FROM relationships
            WHERE subject_entity_id IS NOT NULL
              AND (graph IN ('equity', 'nominee') OR list_contains(?, interest_type))
            GROUP BY subject_entity_id
        ),
        licensed AS (
            SELECT DISTINCT interested_party_id AS entity_id FROM relationships
            WHERE interest_type = 'license_holder'
        ),
        other_frn AS (
            SELECT DISTINCT subject_entity_id AS entity_id FROM relationships
            WHERE interest_type = 'self_reported_same_company'
        )
        SELECT p.*, o.entity_id IS NOT NULL AS in_db_before,
               coalesce(w.documented_owner, false) AS documented_owner,
               coalesce(w.named_owner, false) AS named_owner,
               l.entity_id IS NOT NULL AS licensee,
               f.entity_id IS NOT NULL AS lists_other_frns
        FROM p LEFT JOIN other_src o USING (entity_id) LEFT JOIN owned w USING (entity_id)
        LEFT JOIN licensed l USING (entity_id) LEFT JOIN other_frn f USING (entity_id)
        """,
        [source_id, list(NAMED_TYPES), list(NAMED_TYPES)],
    )
    # Longest documented equity/nominee chain above each provider (cycles stop at MAX_HOPS).
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE rmd_hops AS
        WITH RECURSIVE up(start, node, depth) AS (
            SELECT entity_id, entity_id, 0 FROM rmd_cov WHERE documented_owner
            UNION
            SELECT up.start, r.interested_party_id, up.depth + 1
            FROM up JOIN relationships r ON r.subject_entity_id = up.node
            WHERE r.graph IN ('equity', 'nominee') AND up.depth < {MAX_HOPS}
        )
        SELECT start AS entity_id, max(depth) AS hops FROM up GROUP BY start
        """
    )


def _row(label: str, where: str, con) -> str:
    q = f"""
        SELECT count(*), count(*) FILTER (in_db_before),
               count(*) FILTER (documented_owner OR named_owner),
               count(*) FILTER (documented_owner),
               count(*) FILTER (h.hops >= 2), count(*) FILTER (licensee)
        FROM rmd_cov LEFT JOIN rmd_hops h USING (entity_id) WHERE {where}
    """
    n, before, any_owner, doc, deep, lic = con.execute(q).fetchone()

    def pct(k: int) -> str:
        return f"{k:,} ({k / n:.1%})" if n else "0"

    cells = [f"{n:,}", *(pct(k) for k in (before, lic, any_owner, doc, deep))]
    return f"| {label} | " + " | ".join(cells) + " |"


def shared_contacts(con: duckdb.DuckDBPyConnection, source_id: str) -> dict[str, int]:
    """Counts only. A contact phone or a contact person's name shared by several providers."""
    phone = con.execute(
        """
        WITH ph AS (
            SELECT a.hmac_full h, list(DISTINCT a.entity_id) ents
            FROM attributes a JOIN records r USING (record_id)
            WHERE r.source_id = ? AND a.name = 'phone' AND a.entity_id IN
                  (SELECT entity_id FROM rmd_cov) AND a.hmac_full IS NOT NULL
            GROUP BY 1
        )
        SELECT count(*) FILTER (len(ents) >= 2),
               coalesce(sum(len(ents)) FILTER (len(ents) >= 2), 0), coalesce(max(len(ents)), 0)
        FROM ph
        """,
        [source_id],
    ).fetchone()
    cross = con.execute(
        """
        SELECT count(DISTINCT a.entity_id) FROM attributes a JOIN records r USING (record_id)
        WHERE r.source_id = ? AND a.name = 'phone' AND a.hmac_full IN (
            SELECT b.hmac_full FROM attributes b JOIN records rb USING (record_id)
            WHERE b.name IN ('phone', 'fax') AND rb.source_id <> ? AND b.hmac_full IS NOT NULL)
        """,
        [source_id, source_id],
    ).fetchone()[0]
    names = con.execute(
        """
        WITH c AS (
            SELECT upper(regexp_replace(trim(a.value), '\\s+', ' ', 'g')) AS name,
                   rel.subject_entity_id AS provider
            FROM relationships rel JOIN attributes a ON a.entity_id = rel.interested_party_id
            JOIN records r ON r.record_id = rel.record_id
            WHERE r.source_id = ? AND rel.interest_type = 'robocall_mitigation_contact'
              AND a.name = 'name' AND a.value IS NOT NULL
        ), g AS (SELECT name, count(DISTINCT provider) n FROM c GROUP BY name)
        SELECT count(*) FILTER (n >= 2), coalesce(sum(n) FILTER (n >= 2), 0),
               count(*) FILTER (n >= 5), coalesce(max(n), 0)
        FROM g
        """,
        [source_id],
    ).fetchone()
    return {"phone_clusters": phone[0], "phone_providers": phone[1], "phone_max": phone[2],
            "phone_cross_source": cross, "name_clusters": names[0], "name_providers": names[1],
            "name_clusters_5plus": names[2], "name_max": names[3]}  # fmt: skip


def completeness(con: duckdb.DuckDBPyConnection, sample: int, seed: int = 7) -> dict:
    """Documented-view unknown share for a fixed random sample of providers with a
    documented owner."""
    query = "SELECT entity_id FROM rmd_cov WHERE documented_owner ORDER BY entity_id"
    ids = [e for (e,) in con.execute(query).fetchall()]
    chosen = sorted(random.Random(seed).sample(ids, min(sample, len(ids))))
    rule = filing_rule(con)
    buckets = {"fully accounted (unknown ≤ 1%)": 0, "partly (1–99%)": 0,
               "nothing accounted (unknown ≥ 99%)": 0}  # fmt: skip
    start = time.monotonic()
    for e in chosen:
        g = load_graph(con, e, SNAPSHOT, "documented", rule=rule)
        lo, hi = analyze_range(g.stakes, e, g.entity_types, ()).unknown_share
        if hi <= 0.01:
            buckets["fully accounted (unknown ≤ 1%)"] += 1
        elif lo >= 0.99:
            buckets["nothing accounted (unknown ≥ 99%)"] += 1
        else:
            buckets["partly (1–99%)"] += 1
    return {"n": len(chosen), "of": len(ids), "buckets": buckets,
            "seconds": time.monotonic() - start}  # fmt: skip


def report(con: duckdb.DuckDBPyConnection, sample: int = 200) -> str:
    source_id = latest_source(con)
    provider_table(con, source_id)
    filings, providers = con.execute(
        "SELECT (SELECT count(*) FROM rmd_rows), (SELECT count(*) FROM rmd_cov)"
    ).fetchone()
    no_frn = con.execute(
        "SELECT count(*) FROM rmd_cov WHERE entity_id NOT LIKE 'frn:%'"
    ).fetchone()[0]
    multi = con.execute("SELECT count(*) FROM rmd_cov WHERE filings > 1").fetchone()[0]
    prev, other = con.execute(
        "SELECT count(*) FILTER (has_previous), count(*) FILTER (lists_other_frns) FROM rmd_cov"
    ).fetchone()
    sc = shared_contacts(con, source_id)
    comp = completeness(con, sample)
    header = ("| Providers | Count | Already in our database | Hold FCC licenses | Any recorded "
              "owner | Documented owner (equity/nominee) | Documented chain ≥ 2 hops |\n"
              "|---|---|---|---|---|---|---|")  # fmt: skip
    rows = [
        _row("All", "true", con),
        _row("Domestic", "NOT is_foreign", con),
        _row("Foreign", "is_foreign", con),
        _row("Voice service provider", "voice", con),
        _row("Gateway provider", "gateway", con),
        _row("Intermediate provider", "intermediate", con),
        _row("Previously known under another name", "has_previous", con),
    ]
    b = comp["buckets"]
    lines = [
        "# Robocall Mitigation Database coverage",
        "",
        f"Snapshot `{source_id}`; FCC ownership snapshot {SNAPSHOT}. Generated by "
        "`python -m teleownermap.rmd_coverage`. Counts only: no contact person's name or "
        "phone is printed.",
        "",
        f"{filings:,} filings for {providers:,} providers ({no_frn} filing(s) without a valid "
        f"FRN; {multi} provider(s) with more than one filing). Provider types overlap.",
        "",
        "## Who we can see owning each provider",
        "",
        header,
        *rows,
        "",
        "- *Already in our database*: the FRN also appears in FCC's bulk files (license, "
        "application or ownership records).",
        "- *Any recorded owner*: an equity or nominee link, or a Form 602 named indirect holder "
        "or named holding, into the provider. The RMD itself names no owners.",
        "- *Documented chain ≥ 2 hops*: the documented equity/nominee walk goes at least two "
        "levels up (owner of an owner), ignoring dates.",
        "- *Nothing accounted* below can happen even with a documented owner: the link may "
        "have ended before the snapshot, come from a dropped proposed (P) filing, or state no "
        "share.",
        "",
        "## How complete the recorded ownership is",
        "",
        f"Documented view at {SNAPSHOT}, on a fixed random sample of {comp['n']} of the "
        f"{comp['of']:,} providers with a documented owner (seed 7; {comp['seconds']:.0f} s):",
        "",
        *[f"- {k}: {v} ({v / comp['n']:.0%})" if comp["n"] else f"- {k}: 0" for k, v in b.items()],
        "",
        "## Names and self-reported FRNs",
        "",
        f"- Providers that list previous DBA names: {prev:,}",
        f"- Providers that list other FRNs as their own (stored as `self_reported_same_company` "
        f"evidence links, never merged): {other:,}",
        "",
        "## Shared contact details (counts only)",
        "",
        f"- Contact phone numbers shared by 2+ providers: {sc['phone_clusters']:,} numbers "
        f"covering {sc['phone_providers']:,} providers (largest: {sc['phone_max']} providers)",
        f"- RMD providers whose contact phone also appears in FCC's bulk files (another FRN's "
        f"phone or fax): {sc['phone_cross_source']:,}",
        f"- Contact person names (as written) shared by 2+ providers: {sc['name_clusters']:,} "
        f"names covering {sc['name_providers']:,} providers; {sc['name_clusters_5plus']} names "
        f"appear for 5+ providers (largest: {sc['name_max']}). Same name is not proof of the "
        "same person; these are leads, kept apart from ownership.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--sample", type=int, default=200)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    con = duckdb.connect(str(args.db), read_only=True)
    text = report(con, args.sample)
    con.close()
    args.out.write_text(text)
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

"""Coverage report for the NANPA CO code import: what the snapshot holds and how many OCN
companies (and their number blocks) link to FCC/RMD (FRN) or GLEIF entities.

Reads the NANP staging file and the main database (attached read-only); writes
results/nanp_coverage.md. Run `python -m teleownermap.matching.nanp run` first for the
Splink columns; without it only the exact-name lower bound is reported.

    python -m teleownermap.matching.nanp report [--out results/nanp_coverage.md]
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from teleownermap.matching import staging_eval
from teleownermap.matching.run import UNVERIFIED_THRESHOLD
from teleownermap.schema import connect, sql_path


def _pct(n: int, d: int) -> str:
    return f"{n:,} ({100 * n / d:.1f}%)" if d else f"{n:,}"


def _table(header: list[str], rows: list) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return out + [""]


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    return bool(con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE database_name = current_database() "
        "AND table_name = ?", [table]).fetchone()[0])  # fmt: skip


def _frn_kinds(con: duckdb.DuckDBPyConnection) -> None:
    """_frn_kind(entity_id, rmd, fcc): whether an FRN entity has an RMD filing and whether
    it has any non-RMD (FCC licensing/ownership) record, from the main database."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _frn_kind AS
        WITH targets AS (SELECT DISTINCT entity_id FROM nanp_input_other WHERE source = 'frn')
        SELECT t.entity_id,
               bool_or(s.source_type = 'fcc_rmd') AS rmd,
               bool_or(s.source_type IS DISTINCT FROM 'fcc_rmd') AS fcc
        FROM targets t
        JOIN m.entity_records er ON er.entity_id = t.entity_id
        JOIN m.records r ON r.record_id = er.record_id
        JOIN m.sources s ON s.source_id = r.source_id
        GROUP BY t.entity_id
    """)


def _coverage(con: duckdb.DuckDBPyConnection, pairs: str, assigned: int, ocns: int) -> list:
    """Rows (target, OCNs, assigned blocks) for the (ocn, entity_b, source_b) pairs query."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE _pairs AS {pairs}")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _pk AS
        SELECT p.ocn, p.source_b = 'frn' AND coalesce(k.rmd, false) AS rmd,
               p.source_b = 'frn' AND coalesce(k.fcc, false) AS fcc, p.source_b = 'gleif' AS gleif
        FROM _pairs p LEFT JOIN _frn_kind k ON k.entity_id = p.entity_b
    """)
    rows = []
    for label, cond in (("Any FCC, RMD or GLEIF entity", "true"),
                        ("FRN with an RMD filing", "rmd"),
                        ("FRN with an FCC licensing/ownership record", "fcc"),
                        ("GLEIF (LEI)", "gleif")):  # fmt: skip
        n_ocn, n_blocks = con.execute(f"""
            WITH o AS (SELECT DISTINCT ocn FROM _pk WHERE {cond})
            SELECT (SELECT count(*) FROM o),
                   (SELECT count(*) FROM number_blocks b JOIN o ON o.ocn = b.entity_id
                    WHERE b.use = 'AS')
        """).fetchone()
        rows.append((label, _pct(n_ocn, ocns), _pct(n_blocks, assigned)))
    return rows


def _precision(labels: Path | None = None) -> list[str]:
    """The NANP sample's precision lines, once every row is labeled (staging_eval)."""
    labels = labels or staging_eval.LABELS
    r = staging_eval.evaluate(staging_eval.read(labels)).get("nanp") if labels.exists() else None
    return staging_eval.section(r) if r else ["- Pending: no labeled sample yet."]


def write_report(staging: Path, main: Path, out: Path) -> str:
    con = connect(staging, read_only=True)  # reads only; the NANP tables already exist
    con.execute(f"ATTACH {sql_path(main)} AS m (READ_ONLY)")
    src = con.execute(
        "SELECT source_id, title, url, snapshot_label, sha256 FROM sources "
        "WHERE source_type = 'nanpa_co_codes' ORDER BY snapshot_label DESC LIMIT 1"
    ).fetchone()
    if not src:
        raise SystemExit("no NANPA load in the staging file; run `ingest nanp` first")
    sid = src[0]
    q = lambda sql, *p: con.execute(sql, list(p)).fetchone()  # noqa: E731
    rows, no_ocn, assigned, unavail, in_service, pooled = q("""
        SELECT count(*), count(*) FILTER (ocn IS NULL), count(*) FILTER (use = 'AS'),
               count(*) FILTER (use = 'UA'), count(*) FILTER (in_service),
               count(*) FILTER (pooled) FROM number_blocks WHERE source_id = ?""", sid)  # fmt: skip
    placeholder = q("SELECT count(*) FROM number_blocks b JOIN entities e "
                    "ON e.entity_id = b.entity_id WHERE list_contains(e.labels, "
                    "'nanp_placeholder_name') AND b.source_id = ?", sid)[0]  # fmt: skip
    ocns_all = q("SELECT count(*) FROM entities WHERE entity_id LIKE 'ocn:%'")[0]
    ocns = q("SELECT count(*) FROM entities WHERE entity_id LIKE 'ocn:%' "
             "AND NOT list_contains(coalesce(labels, []), 'nanp_placeholder_name')")[0]  # fmt: skip
    names = q("SELECT count(DISTINCT value) FROM attributes WHERE name = 'nanp:name_as_written'")[0]
    dba = q("SELECT count(*) - count(DISTINCT entity_id) FROM attributes "
            "WHERE name = 'name' AND entity_id LIKE 'ocn:%'")[0]  # fmt: skip
    notes = q("SELECT count(*) FROM attributes WHERE name = 'nanp:name_note'")[0]
    cut = q("SELECT count(*) FROM attributes WHERE name = 'nanp:name_flag' "
            "AND value LIKE 'possibly cut off%'")[0]  # fmt: skip
    sii = q("SELECT count(*) FROM attributes WHERE name = 'nanp:name_flag' "
            "AND value LIKE 'S/I/I%'")[0]  # fmt: skip
    groups, grouped = q("""
        SELECT count(*), coalesce(sum(n), 0) FROM (
            SELECT value, count(*) AS n FROM attributes WHERE name = 'nanp:name_as_written'
            GROUP BY value HAVING count(*) > 1)""")  # fmt: skip

    L = [
        "# NANP (OCN) coverage",
        "",
        "Generated by `python -m teleownermap.matching.nanp report` from the NANP staging "
        f"file (`{staging.name}`), reading `{main.name}` read-only. The NANP import lives in "
        "this staging file; the merge variants load it into database copies "
        "(`results/merged_vs_current.md`).",
        "",
        f"- Source: {src[1]}, NANPA, <{src[2]}> (snapshot {src[3]}, SHA-256 `{src[4][:16]}…`).",
        "",
        "## What the file holds",
        "",
        *_table(
            ["", "Count"],
            [
                ("Central office codes (NPA-NXX blocks of 10,000 numbers)", f"{rows:,}"),
                ("  assigned to a provider (AS)", _pct(assigned, rows)),
                ("  unavailable for assignment (UA)", _pct(unavail, rows)),
                ("  in service", _pct(in_service, rows)),
                ("  pooled (thousands-blocks may be held by other carriers)", _pct(pooled, rows)),
                ("  without an OCN (all unavailable)", _pct(no_ocn, rows)),
                ('  under placeholder OCN MULT ("MULTIPLE OCN LISTING")', _pct(placeholder, rows)),
                ("OCNs (one entity each)", f"{ocns_all:,}"),
                ("  OCN companies (excluding the MULT placeholder)", f"{ocns:,}"),
                ("Distinct company names as written", f"{names:,}"),
                (
                    "  names shared by 2+ OCNs (linked as evidence, not merged)",
                    f"{groups:,} names, {grouped:,} OCNs",
                ),
                ("DBA names split off", f"{dba:,}"),
                ("Names with a state or parenthetical tag moved to a note", f"{notes:,}"),
                ("Names possibly cut off at 50 characters", f"{cut:,}"),
                ('Names with "S/I/I" (left whole, meaning to check)', f"{sii:,}"),
            ],
        ),  # fmt: skip
        "Largest code holders:",
        "",
        *_table(
            ["OCN", "Name as written", "Assigned blocks"],
            con.execute("""
            SELECT b.ocn, any_value(b.company_as_written), count(*) AS n FROM number_blocks b
            WHERE b.use = 'AS' AND b.ocn IS NOT NULL GROUP BY b.ocn ORDER BY n DESC, b.ocn
            LIMIT 10""").fetchall(),
        ),  # fmt: skip
    ]

    if not _has(con, "nanp_input_other"):
        L += ["Matching has not been run (`python -m teleownermap.matching.nanp run`).", ""]
    else:
        _frn_kinds(con)
        L += [
            "## Links to FCC, RMD and GLEIF entities",
            "",
            "Names on both sides are cleaned as in matching (legal form split off), with the "
            "NANP abbreviation table (TEL → TELEPHONE, …) applied on both sides in this run "
            "only. An FRN can have both an RMD filing and FCC records, so those rows overlap. "
            "Shares of blocks are of assigned (AS) blocks.",
            "",
            "### Exact cleaned name (headline; unverified)",
            "",
            "An OCN counts as linked when one of its cleaned names equals a cleaned FRN or "
            'GLEIF name. These links are unverified "possibly same" candidates.',
            "",
            *_table(
                ["Linked to", "OCN companies", "Assigned blocks"],
                _coverage(
                    con,
                    """
                SELECT DISTINCT o.entity_id AS ocn, x.entity_id AS entity_b,
                       x.source AS source_b
                FROM nanp_input_ocn o JOIN nanp_input_other x ON x.name_core = o.name_core
            """,
                    assigned,
                    ocns,
                ),
            ),  # fmt: skip
        ]
        if _has(con, "nanp_match_links"):
            t = UNVERIFIED_THRESHOLD
            version, params = q("SELECT parameters->>'model_version', parameters->>'min_weight' "
                                "FROM runs ORDER BY created_at DESC LIMIT 1")  # fmt: skip
            bins = con.execute(f"""
                SELECT CASE WHEN score >= {t} THEN 'at or above {t}'
                            WHEN score >= 0.5 THEN '0.5 to {t}'
                            WHEN score >= 0.1 THEN '0.1 to 0.5' ELSE 'below 0.1' END AS bin,
                       count(*), min(score) FROM nanp_match_links WHERE rank = 1
                GROUP BY bin ORDER BY min(score) DESC""").fetchall()  # fmt: skip
            L += [
                f"### Splink, name only (model `{version}`, unverified)",
                "",
                "NANPA's file has no address, phone or email, so a pair is scored on its "
                "name and legal form alone. Precision of these Splink candidates has not been "
                "measured (exact-name links: see the precision section below); every link "
                'is an unverified "possibly same" candidate. '
                f"Pairs below match weight {params} were dropped before ranking."
                if params not in (None, "null")
                else "NANPA's file has no address, phone or email, so a pair is scored on its "
                "name and legal form alone. Precision of these Splink candidates has not been "
                "measured (exact-name links: see the precision section below); every link "
                'is an unverified "possibly same" candidate. All '
                "blocked pairs were kept (no minimum match weight).",
                "",
                "Best candidate's score per OCN company:",
                "",
                *_table(["Score", "OCN companies"], [(b, _pct(n, ocns)) for b, n, _ in bins]),
                f"Rank-1 candidates at or above {t}:",
                "",
                *_table(
                    ["Linked to", "OCN companies", "Assigned blocks"],
                    _coverage(
                        con,
                        f"""
                    SELECT entity_a AS ocn, entity_b, source_b FROM nanp_match_links
                    WHERE rank = 1 AND score >= {t}""",
                        assigned,
                        ocns,
                    ),
                ),  # fmt: skip
                "Any candidate (top 5 per OCN, any score):",
                "",
                *_table(
                    ["Linked to", "OCN companies", "Assigned blocks"],
                    _coverage(
                        con,
                        """
                    SELECT entity_a AS ocn, entity_b, source_b FROM nanp_match_links
                    """,
                        assigned,
                        ocns,
                    ),
                ),  # fmt: skip
            ]
        L += [
            "Largest OCN companies with no exact-name link:",
            "",
            *_table(
                ["OCN", "Name as written", "Assigned blocks"],
                con.execute("""
                SELECT b.ocn, any_value(b.company_as_written), count(*) AS n
                FROM number_blocks b JOIN entities e ON e.entity_id = b.entity_id
                WHERE b.use = 'AS' AND NOT list_contains(coalesce(e.labels, []),
                                                         'nanp_placeholder_name')
                  AND b.entity_id NOT IN (SELECT o.entity_id FROM nanp_input_ocn o
                      JOIN nanp_input_other x ON x.name_core = o.name_core)
                GROUP BY b.ocn ORDER BY n DESC, b.ocn LIMIT 15""").fetchall(),
            ),  # fmt: skip
        ]
    L += [
        "## Precision of exact-name links (hand labels)",
        "",
        "A seeded random sample labeled by hand (`ground_truth/staging_match_labels.csv`, "
        "sample `nanp`): 30 OCN companies drawn from those with an exact cleaned-name link, "
        "and one of each OCN's exact-name partners drawn at random; computed by "
        "`teleownermap.matching.staging_eval`. This measures exact-name links only, not the "
        "Splink candidates above.",
        "",
        *_precision(),
        "",
        "## Limits",
        "",
        "- An OCN names the company NANPA assigned the code to, not necessarily the provider "
        "that originates calls from those numbers.",
        "- Pooled codes are split into thousands-blocks that other carriers may hold; "
        "pooling data was not imported. Ported numbers move to other carriers and are not in "
        "NANPA's files.",
        "- NANPA cuts company names off at 50 characters and abbreviates freely, which "
        "limits name matching.",
        "",
    ]
    text = "\n".join(L)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    con.close()
    return text

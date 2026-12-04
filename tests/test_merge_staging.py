"""Merge variants: NANP data and staging links loaded into a copy, never the main DB."""

import pytest

from teleownermap import merge_staging as ms
from teleownermap.matching import nanp as nm
from teleownermap.matching import rmd as rm
from teleownermap.schema import connect, connect_nanp


def _main(path):
    con = connect(path)
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('fcc', 'fcc_uls_bulk', now(), 'x')")  # fmt: skip
    for eid in ("frn:1", "frn:2"):
        con.execute("INSERT INTO entities VALUES (?, 'company', NULL, NULL)", [eid])
    con.close()


def _nanp(path):
    con = connect_nanp(path)
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('nanpa', 'nanpa_co_codes', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('n1', 'nanpa', 'row 1', NULL, 't')")
    con.execute("INSERT INTO entities VALUES ('ocn:0001', 'company', NULL, NULL)")
    con.execute("INSERT INTO entity_records VALUES ('ocn:0001', 'n1')")
    con.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                "VALUES ('a', 'ocn:0001', 'name', 'ALPINE TEL CO', 'n1')")  # fmt: skip
    con.execute("INSERT INTO number_blocks (npa_nxx, npa, nxx, ocn, entity_id, source_id, "
                "record_id) VALUES ('919555', '919', '555', '0001', 'ocn:0001', 'nanpa', "
                "'n1')")  # fmt: skip
    con.execute(nm.STAGING_MATCH_DDL)
    con.execute(
        "INSERT INTO nanp_match_links VALUES ('nv:ocn:0001>frn:1', 'ocn:0001', 'frn:1', "
        "'frn', 'nv', 0.95, 1, 'ALPINE TELEPHONE', 'ALPINE TELEPHONE')"
    )
    con.execute("INSERT INTO nanp_match_evidence VALUES ('nv:ocn:0001>frn:1', 'Name', 5)")
    con.close()


def _rmd(path):
    con = rm.connect_staging(path)
    con.execute("INSERT INTO rmd_providers VALUES ('frn:2', 'company', false, true, true)")
    con.execute("INSERT INTO rmd_match_links VALUES ('rv:frn:2>frn:1', 'frn:2', 'frn:1', "
                "'fcc', 'rv', 0.97, 6, 1, 'A', 'A', true)")  # fmt: skip
    con.execute("INSERT INTO rmd_match_evidence VALUES ('rv:frn:2>frn:1', 'Name', 6)")
    con.close()


def test_variant_a(tmp_path):
    copy, nanp, rmd = tmp_path / "copy.duckdb", tmp_path / "n.duckdb", tmp_path / "r.duckdb"
    _main(copy)
    _nanp(nanp)
    _rmd(rmd)
    con = connect(copy)
    counts = ms.load_nanp(con, nanp)
    assert counts["entities"] == 1 and counts["number_blocks"] == 1
    with pytest.raises(SystemExit):  # never loaded twice
        ms.load_nanp(con, nanp)
    assert ms.load_links(con, nanp, rmd) == {"gleif_promoted": 0, "nanp_links": 1,
                                             "rmd_links": 1}  # fmt: skip
    rows = con.execute("SELECT entity_a, entity_b, model_version, score, rank FROM match_links "
                       "ORDER BY 1").fetchall()  # fmt: skip
    assert rows == [("frn:2", "frn:1", "rv", 0.97, 1), ("ocn:0001", "frn:1", "nv", 0.95, 1)]
    assert con.execute("SELECT count(*) FROM match_evidence").fetchone() == (2,)
    ms.load_links(con, nanp, rmd)  # loading the links again adds nothing
    assert con.execute("SELECT count(*) FROM match_links").fetchone() == (2,)
    assert con.execute("SELECT count(*) FROM match_evidence").fetchone() == (2,)
    con.close()


def test_refuses_main_database(tmp_path):
    main = tmp_path / "main.duckdb"
    main.touch()
    with pytest.raises(SystemExit):
        ms._guard(main, main)
    ms._guard(tmp_path / "copy.duckdb", main)

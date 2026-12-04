"""Phone-number lookup over the NANP staging file."""

import pytest
from test_nanp import path  # noqa: F401  (fixture: a small NANPA file)

from teleownermap.ingest import nanp
from teleownermap.nanp_lookup import POOLED_NOTE, PORTING_NOTE, lookup, lookup_numbers, npa_nxx
from teleownermap.schema import connect, connect_nanp


@pytest.mark.parametrize(
    ("number", "code"),
    [("(907) 200-1234", "907-200"), ("+1 907 200 1234", "907-200"), ("19072001234", "907-200"),
     ("907-200", "907-200"), ("907200", "907-200")],
)  # fmt: skip
def test_npa_nxx(number, code):
    assert npa_nxx(number) == code


@pytest.mark.parametrize("number", ["200-1234", "12345", "019-555-1234", "907-100-1234", ""])
def test_npa_nxx_rejects(number):
    with pytest.raises(ValueError):
        npa_nxx(number)


@pytest.fixture
def dbs(tmp_path, path):  # noqa: F811
    """Staging file loaded from the small NANPA file, two candidates for OCN 6534, and a
    main database holding their names."""
    staging, main = tmp_path / "s.duckdb", tmp_path / "m.duckdb"
    con = connect_nanp(staging)
    nanp.load(con, path, "2026-11-23")
    con.execute("""
        CREATE TABLE nanp_match_links (match_id VARCHAR, entity_a VARCHAR, entity_b VARCHAR,
            source_b VARCHAR, model_version VARCHAR, score DOUBLE, rank INTEGER,
            name_a VARCHAR, name_b VARCHAR);
        INSERT INTO nanp_match_links VALUES
            ('x1', 'ocn:6534', 'frn:0000000001', 'frn', 'v', 0.66, 1,
             'NEW CINGULAR WIRELESS PCS', 'NEW CINGULAR WIRELESS PCS'),
            ('x2', 'ocn:6534', 'lei:ABC', 'gleif', 'v', 0.10, 2,
             'NEW CINGULAR WIRELESS PCS', 'NEW CINGULAR WIRELESS PCS');
    """)
    con.close()
    m = connect(main)
    m.execute("""
        INSERT INTO sources (source_id, source_type, retrieved_at, sha256)
            VALUES ('s', 'x', now(), 'x'), ('g', 'gleif_golden_copy', now(), 'x');
        INSERT INTO records VALUES ('r', 's', 'x', NULL, 't');
        INSERT INTO entities VALUES ('frn:0000000001', 'company', NULL, NULL);
        INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) VALUES
            ('a1', 'frn:0000000001', 'name', 'AT&T Mobility', 'r'),
            ('a2', 'frn:0000000001', 'name', 'Alpha One', 'r'),
            ('a3', 'frn:0000000001', 'name', 'Alpha Two', 'r'),
            ('a4', 'frn:0000000001', 'name', 'New Cingular Wireless PCS, LLC', 'r');
        INSERT INTO identifiers VALUES ('frn:0000000001', 'RMD', 'RMD1', 'r', false);
        INSERT INTO gleif_entities (source_id, lei, line, legal_name) VALUES
            ('g', 'ABC', 1, 'NEW CINGULAR WIRELESS PCS LLC');
    """)
    m.close()
    return staging, main


def test_lookup_holder_and_candidates(dbs):
    staging, main = dbs
    (r,) = lookup_numbers(["(312) 202-0000"], staging, main)
    assert (r.found, r.state, r.ocn, r.pooled, r.in_service) == (True, "IL", "6534", True, False)
    assert r.name_as_written == "NEW CINGULAR WIRELESS PCS, LLC - IL"
    assert r.notes == [POOLED_NOTE, PORTING_NOTE]
    c1, c2 = r.candidates
    # The name that matched is listed first; the RMD filing is shown.
    assert c1.names[0] == "New Cingular Wireless PCS, LLC" and c1.rmd_filer
    assert (c2.source, c2.names) == ("GLEIF (LEI)", ["NEW CINGULAR WIRELESS PCS LLC"])
    text = str(r)
    assert "unverified" in text and "(+1 more)" in text and "files in the RMD" in text


def test_lookup_same_name_placeholder_missing(dbs):
    staging, _ = dbs
    con = connect_nanp(staging)
    intrado = lookup(con, "317-201-0000")
    assert intrado.same_name_ocns == ["2222", "3333"] and not intrado.candidates
    mult = lookup(con, "212-958-0000")
    assert mult.placeholder and mult.ocn == "MULT" and "placeholder" in str(mult)
    no_holder = lookup(con, "907-700-0000")
    assert no_holder.found and no_holder.ocn is None and PORTING_NOTE not in no_holder.notes
    missing = lookup(con, "999-999-0000")
    assert not missing.found and "not in the NANPA snapshot" in str(missing)


def test_lookup_without_main_db(dbs):
    staging, _ = dbs
    (r,) = lookup_numbers(["312-202"], staging, None)
    assert [c.names for c in r.candidates] == [[], []]  # IDs and scores only


def test_lookup_never_writes(dbs):
    staging, main = dbs
    before = staging.stat().st_mtime_ns, main.stat().st_mtime_ns
    lookup_numbers(["312-202"], staging, main)
    assert (staging.stat().st_mtime_ns, main.stat().st_mtime_ns) == before

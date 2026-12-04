"""Tests for the NANPA Central Office Code import."""

import datetime as dt

import pytest

from teleownermap.ingest import nanp
from teleownermap.schema import connect, connect_nanp

HEADER = ["State", "NPA-NXX", "OCN ", "Company", "RateCenter", "EffectiveDate", "Use",
          "AssignDate   ", "Initial/Growth", "Pooled Code ", "In Service  ",
          "File Updated 11/23/2026"]  # fmt: skip
ROWS = [
    ["AK   ", "907-200", "6872", '"GCI COMMUNICATION CORP. DBA GENERAL COMMUNICATION"',
     "VALDEZ    ", "", "AS ", "02/21/2006   ", "I ", "N  ", "Yes   "],
    ["IL   ", "312-201", "6534", '"NEW CINGULAR WIRELESS PCS, LLC - IL"', "CHICAGO", "",
     "AS ", "", "G ", "Y  ", "Yes"],
    ["IL   ", "312-202", "6534", '"NEW CINGULAR WIRELESS PCS, LLC - IL"', "CHICAGO",
     "12/12/2026", "AS ", "11/01/2026", "G ", "Y  ", "No"],
    ["VA   ", "540-201", "0123", '"VERIZON SOUTH, INC. - VA (CONTEL)"', "ROANOKE", "", "AS ",
     "", "", "N  ", "Yes"],
    ["IN   ", "317-201", "1111", '"INTRADO COMMUNICATIONS, LLC"', "INDY", "", "AS ", "", "",
     "Y  ", "Yes"],
    ["OH   ", "614-201", "2222", '"INTRADO COMMUNICATIONS, LLC"', "COLUMBUS", "", "AS ", "",
     "", "Y  ", "Yes"],
    ["TX   ", "512-201", "3333", '"INTRADO COMMUNICATIONS, LLC"', "AUSTIN", "", "AS ", "", "",
     "Y  ", "Yes"],
    ["CA   ", "213-201", "7379", '"MATRIX TELECOM, LLC. S/I/I TNCI - CA"', "LA", "", "AS ",
     "", "", "N  ", "Yes"],
    ["NY   ", "212-958", "MULT", '"MULTIPLE OCN LISTING"', "", "", "UA ", "", "", "", "No"],
    ["AK   ", "907-700", "", "", "", "", "UA ", "", "", "", "No"],
]  # fmt: skip


@pytest.fixture
def path(tmp_path):
    p = tmp_path / "2026-11-23" / "CoCodeAssignment_Utilized_AllStates_Public.txt"
    p.parent.mkdir()
    lines = ["\t".join(HEADER)] + ["\t".join(r) for r in ROWS]
    p.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))
    return p


@pytest.mark.parametrize(
    ("raw", "legal", "dba", "notes", "flagged"),
    [
        ("CELLCO PARTNERSHIP DBA VERIZON WIRELESS - AL", "CELLCO PARTNERSHIP",
         "VERIZON WIRELESS", ["AL"], False),
        ("VERIZON SOUTH, INC. - VA (CONTEL)", "VERIZON SOUTH, INC.", None, ["CONTEL", "VA"],
         False),
        ("TIME WARNER CBLE INFO SVC (TX) DBA TIME WARNER CBL", "TIME WARNER CBLE INFO SVC",
         "TIME WARNER CBL", ["TX"], True),  # 50 characters: possibly cut off ("CBL")
        ("OXFORD CNTY TELEPHONE SVC CO, DBA OXFORD NETWRKS", "OXFORD CNTY TELEPHONE SVC CO",
         "OXFORD NETWRKS", [], False),
        ("CITY OF ALBANY D/B/A ALBANY UTILITY BOARD", "CITY OF ALBANY",
         "ALBANY UTILITY BOARD", [], False),
        ("NORTH STATE COMMUNICATIONS ADVANCED SVCS, LLC-NC",
         "NORTH STATE COMMUNICATIONS ADVANCED SVCS, LLC", None, ["NC"], False),
        ("NAVAJO COMM CO INC - AZ DBA FRONTIER NAVAJO COM", "NAVAJO COMM CO INC",
         "FRONTIER NAVAJO COM", ["AZ"], False),
        ("TRIANGLE COMMUNICATION SYSTEM, INC. - MT-", "TRIANGLE COMMUNICATION SYSTEM, INC.",
         None, ["MT"], False),
        ("WINDSTREAM KENTUCKY EAST, INC. - LEXINGTON",
         "WINDSTREAM KENTUCKY EAST, INC. - LEXINGTON", None, [], False),
        ("MATRIX TELECOM, LLC. S/I/I TNCI - NV", "MATRIX TELECOM, LLC. S/I/I TNCI", None,
         ["NV"], True),
        ("CEBRIDGE TELECOM LA, LLC D/B/A SUDDENLINK COMM LA", "CEBRIDGE TELECOM LA, LLC",
         "SUDDENLINK COMM LA", [], False),  # 49 characters
    ],
)  # fmt: skip
def test_parse_name(raw, legal, dba, notes, flagged):
    p = nanp.parse_name(raw)
    assert (p["legal"], p["dba"], p["notes"], bool(p["flags"])) == (legal, dba, notes, flagged)


def test_read_rows(path):
    file_date, rows = nanp.read_rows(path)
    assert file_date == "2026-11-23"
    assert len(rows) == len(ROWS)
    assert rows[0]["company"] == "GCI COMMUNICATION CORP. DBA GENERAL COMMUNICATION"
    assert rows[0]["pooled"] == "N" and rows[0]["state"] == "AK"


def test_load(path):
    con = connect_nanp(":memory:")
    report = nanp.load(con, path, "2026-11-23")
    assert report["rows"] == 10 and report["rows_without_ocn"] == 1
    assert report["ocns"] == 8 and report["placeholder_ocns"] == 1
    assert report["same_name_links"] == 3  # three Intrado OCNs, pairwise

    names = con.execute(
        "SELECT value FROM attributes WHERE entity_id = 'ocn:6872' AND name = 'name' ORDER BY value"
    ).fetchall()
    assert names == [("GCI COMMUNICATION CORP.",), ("GENERAL COMMUNICATION",)]
    assert con.execute(
        "SELECT value FROM attributes WHERE entity_id = 'ocn:6534' AND name = 'nanp:name_note'"
    ).fetchone() == ("IL",)
    # One entity per OCN, one identifier and one set of names however many blocks it holds.
    assert con.execute(
        "SELECT count(*) FROM attributes WHERE entity_id = 'ocn:6534' AND name = 'name'"
    ).fetchone() == (1,)
    assert con.execute(
        "SELECT count(*) FROM entity_records WHERE entity_id = 'ocn:6534'"
    ).fetchone() == (2,)
    # Placeholder: entity labeled, no cleaned name, so matching never sees it.
    assert con.execute("SELECT labels FROM entities WHERE entity_id = 'ocn:MULT'").fetchone() == (
        [nanp.PLACEHOLDER_LABEL],
    )
    assert con.execute(
        "SELECT count(*) FROM attributes WHERE entity_id = 'ocn:MULT' AND name = 'name'"
    ).fetchone() == (0,)
    # Same-name OCNs are linked as evidence, not merged.
    assert con.execute(
        "SELECT DISTINCT interest_type, graph, basis FROM relationships"
    ).fetchall() == [("same_name_in_nanpa", "none", "inferred")]

    blocks = con.execute(
        "SELECT npa_nxx, npa, nxx, ocn, entity_id, effective_date, assign_date, pooled, "
        "in_service FROM number_blocks ORDER BY npa_nxx"
    ).fetchall()
    assert len(blocks) == 10
    b = {r[0]: r for r in blocks}
    assert b["312-202"][1:] == ("312", "202", "6534", "ocn:6534", dt.date(2026, 12, 12),
                                 dt.date(2026, 11, 1), True, False)  # fmt: skip
    assert b["907-700"][3:5] == (None, None)
    assert b["212-958"][7] is None  # blank pooled flag stays unknown


def test_reload_replaces(path):
    con = connect_nanp(":memory:")
    first = nanp.load(con, path, "2026-11-23")
    tables = ("entities", "records", "attributes", "relationships", "number_blocks")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    assert nanp.load(con, path, "2026-11-23") == first
    for table, n in counts.items():
        assert con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == n


def test_main_ddl_has_no_nanp_tables():
    """Other sessions open the main database with connect(); it must not create NANP tables
    there before the NANP import is merged (docs/coordination.md)."""
    con = connect(":memory:")
    tables = {t for (t,) in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert "number_blocks" not in tables

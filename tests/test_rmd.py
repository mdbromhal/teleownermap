"""Tests for the Robocall Mitigation Database import and coverage report."""

import csv

import pytest

from teleownermap import rmd_coverage
from teleownermap.ingest import rmd
from teleownermap.schema import connect

KEY = b"k" * 32
COLS = ["number", "frn", "business_name", "business_address", "foreign_voice_provider",
        "country", "other_frns", "other_dba_names", "previous_dba_names",
        "robocall_mitigation_contact_name", "contact_title", "contact_department",
        "contact_business_address", "contact_country", "contact_telephone_number",
        "contact_phone_extension", "implementation", "voice_service_provider_choice",
        "gateway_provider_choice", "intermediate_provider_choice", "last_updated",
        "last_recertified", "filing_url"]  # fmt: skip
PHONE = "919-555-0142"
CONTACT_ADDRESS = "12 Elm St\nApt 4\nRaleigh NC 27601"


def filing(**f):
    base = dict.fromkeys(COLS, "None")
    base.update(number="RMD0000001", foreign_voice_provider="No",
                country="United States of America",
                implementation="Complete STIR/SHAKEN Implementation",
                voice_service_provider_choice="Yes", gateway_provider_choice="No",
                intermediate_provider_choice="No", last_updated="2026-02-17",
                filing_url="https://example.invalid/rmd1")  # fmt: skip
    base.update(f)
    return base


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "rmd.csv"
    rows = [
        filing(number="RMD1", frn="0000000001", business_name="Existing Telecom LLC",
               business_address="1 Main St\nSte 100\nDallas TX 75201"),
        filing(number="RMD2", frn="0000000002", business_name="New Voice Inc.",
               business_address="5 Oak Ave\nAustin TX 78701",
               other_frns="0004-3210-06\r\n0000000003 - Sister Co, LLC\r\n0000000002",
               other_dba_names="Voice One\r\nVoice Two; Voice Three",
               previous_dba_names="Old Voice, Inc.",
               robocall_mitigation_contact_name="Pat Example", contact_title="CEO",
               contact_business_address=CONTACT_ADDRESS, contact_telephone_number=PHONE,
               contact_phone_extension="12"),
        filing(number="RMD3", frn="0000000004", business_name="Shares A Phone LLC",
               robocall_mitigation_contact_name="Pat Example", contact_telephone_number=PHONE,
               foreign_voice_provider="Yes", country="Canada"),
        filing(number="RMD4", frn="None", business_name="No FRN Ltd"),
    ]  # fmt: skip
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    return path


@pytest.fixture
def con():
    con = connect()
    # An FRN already in the database from FCC's files, with a documented owner.
    con.execute("INSERT INTO sources (source_id, source_type, title, retrieved_at, sha256) "
                "VALUES ('fcc', 'fcc_uls_bulk', 'owner.zip', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('fcc:1', 'fcc', 'line 1', '{}', 't')")
    for e, t in (("frn:0000000001", "company"), ("frn:0000000099", "company")):
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, ?)", [e, t])
        con.execute("INSERT INTO entity_records VALUES (?, 'fcc:1')", [e])
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, share_min, share_max, basis, assertion_status, record_id) "
        "VALUES ('r1', 'frn:0000000099', 'frn:0000000001', 'shareholding', 'equity', 1, 1, "
        "'documented', 'stated', 'fcc:1')"
    )
    return con


def test_split_and_parse_helpers():
    assert rmd.split_names("A, Inc.\r\nB; C") == ["A, Inc.", "B", "C"]
    assert rmd.other_frns("0004-3210-06\n0000000003 - X\n123\n2099016540", "0000000003") == [
        ("0004321006", "0004-3210-06")
    ]
    a = rmd.parse_address("1680 Michigan Ave\nSuite 700\nMiami Beach FL 33139")
    assert (a["street"], a["street2"], a["city"], a["state"], a["zip"]) == (
        "1680 Michigan Ave", "Suite 700", "Miami Beach", "FL", "33139")  # fmt: skip


def test_load_reuses_frn_hashes_contacts_and_links_other_frns(con, csv_path):
    report = rmd.load(con, csv_path, KEY, "2026-11-23")
    assert report["filings"] == 4 and report["no_frn"] == 1
    assert report["providers_reused"] == 1 and report["providers_new"] == 3
    # Same FRN, same entity: the existing one keeps its owner and gains the RMD names.
    names = {v for (v,) in con.execute(
        "SELECT value FROM attributes WHERE entity_id = 'frn:0000000001' AND name = 'name'"
    ).fetchall()}  # fmt: skip
    assert names == {"Existing Telecom LLC"}
    # Previous DBA names are names marked ended.
    assert con.execute(
        "SELECT valid_to_status FROM attributes WHERE entity_id = 'frn:0000000002' "
        "AND value = 'Old Voice, Inc.'"
    ).fetchone() == ("ended",)
    # Other FRNs: separate entities with an evidence link, never merged; own FRN skipped.
    links = con.execute(
        "SELECT interested_party_id, graph FROM relationships "
        "WHERE interest_type = 'self_reported_same_company' ORDER BY 1"
    ).fetchall()
    assert links == [("frn:0000000003", "none"), ("frn:0004321006", "none")]
    assert con.execute("SELECT count(*) FROM entities WHERE entity_id = 'frn:0004321006'"
                       ).fetchone()[0] == 1  # fmt: skip
    # The contact's phone and address are never stored as written.
    dump = " ".join(str(r) for r in con.execute("SELECT * FROM attributes").fetchall())
    dump += " ".join(str(r) for r in con.execute("SELECT raw FROM records").fetchall())
    assert "555" not in dump and "Elm" not in dump
    phone_hashes = con.execute(
        "SELECT count(DISTINCT entity_id) FROM attributes WHERE name = 'phone' "
        "AND is_sensitive AND hmac_full IS NOT NULL AND entity_id LIKE 'frn:%'"
    ).fetchone()[0]
    assert phone_hashes == 2  # both providers that share the contact phone
    contact = con.execute(
        "SELECT r.interest_type, r.graph, a.value FROM relationships r JOIN attributes a "
        "ON a.entity_id = r.interested_party_id AND a.name = 'name' "
        "WHERE r.subject_entity_id = 'frn:0000000002' AND r.interest_type LIKE 'robocall%'"
    ).fetchone()
    assert contact == ("robocall_mitigation_contact", "none", "Pat Example")


def test_reload_replaces_instead_of_duplicating(con, csv_path):
    rmd.load(con, csv_path, KEY, "2026-11-23")
    tables = ("records", "entities", "attributes", "relationships", "identifiers")
    counts = [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables]
    rmd.load(con, csv_path, KEY, "2026-11-23")
    again = [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables]
    assert again == counts
    # The pre-existing FCC entity and its owner link survive the reload.
    assert con.execute("SELECT count(*) FROM relationships WHERE rel_id = 'r1'").fetchone()[0] == 1


def test_coverage_report_counts_and_omits_contact_details(con, csv_path):
    rmd.load(con, csv_path, KEY, "2026-11-23")
    text = rmd_coverage.report(con, sample=10)
    assert "4 filings for 4 providers" in text
    assert "| All | 4 | 1 (25.0%)" in text  # one provider was already in the database
    assert "| Foreign | 1 |" in text
    assert "Contact phone numbers shared by 2+ providers: 1 numbers covering 2 providers" in text
    assert "Pat Example" not in text and "555" not in text

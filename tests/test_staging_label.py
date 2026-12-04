"""Labeling the staging-file match samples (NANP exact-name links, RMD links)."""

import pytest
from test_nanp import path  # noqa: F401  (fixture: a small NANPA file)

from teleownermap.ingest import nanp
from teleownermap.matching import staging_label as sl
from teleownermap.schema import connect, connect_nanp


@pytest.fixture
def dbs(tmp_path, path):  # noqa: F811
    """Staging file from the small NANPA file with exact-name inputs: OCN 6534 has one
    partner, OCN 6872 has one, and the three INTRADO OCNs share 20 FRN partners (the skew
    the per-OCN draw guards against). A main DB with two FRNs and one GLEIF record."""
    staging, main = tmp_path / "s.duckdb", tmp_path / "m.duckdb"
    con = connect_nanp(staging)
    nanp.load(con, path, "2026-11-23")
    con.execute("""
        CREATE TABLE nanp_input_ocn AS SELECT * FROM (VALUES
            ('ocn:6534', 'NEW CINGULAR WIRELESS PCS'), ('ocn:6872', 'GCI COMMUNICATION'),
            ('ocn:1111', 'INTRADO COMMUNICATIONS'), ('ocn:2222', 'INTRADO COMMUNICATIONS'),
            ('ocn:3333', 'INTRADO COMMUNICATIONS')) t(entity_id, name_core);
        CREATE TABLE nanp_input_other AS SELECT * FROM (VALUES
            ('frn:0000000001', 'frn', 'NEW CINGULAR WIRELESS PCS'),
            ('lei:ABC', 'gleif', 'GCI COMMUNICATION')) t(entity_id, source, name_core);
        INSERT INTO nanp_input_other SELECT 'frn:9' || lpad(i::VARCHAR, 9, '0'), 'frn',
            'INTRADO COMMUNICATIONS' FROM range(20) r(i);
        CREATE TABLE nanp_match_links (entity_a VARCHAR, entity_b VARCHAR, score DOUBLE);
        INSERT INTO nanp_match_links VALUES ('ocn:6534', 'frn:0000000001', 0.6612345678);
    """)
    con.close()
    m = connect(main)
    m.execute("""
        INSERT INTO sources (source_id, source_type, retrieved_at, sha256)
            VALUES ('s', 'x', now(), 'x'), ('g', 'gleif_golden_copy', now(), 'x');
        INSERT INTO records VALUES ('r', 's', 'x', NULL, 't');
        INSERT INTO entities VALUES ('frn:0000000001', 'company', NULL, NULL),
                                    ('frn:0000000002', 'company', NULL, NULL);
        INSERT INTO attributes (attribute_id, entity_id, name, value, is_sensitive,
                                hmac_full, hmac_zip, hmac_city, record_id) VALUES
            ('a1', 'frn:0000000001', 'name', 'New Cingular Wireless PCS, LLC', false,
             NULL, NULL, NULL, 'r'),
            ('a2', 'frn:0000000002', 'name', 'GCI Holdings', false, NULL, NULL, NULL, 'r'),
            ('a3', 'frn:0000000002', 'address', NULL, true, 'H-FULL', 'H-ZIP', 'H-CITY', 'r'),
            ('a4', 'frn:0000000002', 'phone', NULL, true, 'SECRET-PHONE', NULL, NULL, 'r');
        INSERT INTO gleif_entities (source_id, lei, line, legal_name, other_names,
            legal_address, legal_city, legal_country, jurisdiction, category,
            other_legal_form, entity_status, registration_status, legal_hmac_full,
            legal_hmac_zip, legal_hmac_city) VALUES
            ('g', 'ABC', 1, 'GCI COMMUNICATION CORP.', ['GENERAL COMMUNICATION'],
             '2550 Denali St', 'Anchorage', 'US', 'US-AK', 'GENERAL', 'Corporation',
             'ACTIVE', 'ISSUED', 'OTHER', 'H-ZIP', 'H-CITY');
    """)
    m.close()
    return staging, main


def _open(p):
    import duckdb

    return duckdb.connect(str(p), read_only=True)


def test_draw_nanp_one_link_per_ocn_seeded(dbs):
    staging, _ = dbs
    con = _open(staging)
    rows = sl.draw_nanp(con, n=5)
    assert [r["pair_id"] for r in rows] == [f"nanp-{i:02d}" for i in range(1, 6)]
    assert len({r["left_id"] for r in rows}) == 5  # each linked OCN once, despite the skew
    assert {r["left_id"] for r in rows} == {"ocn:6534", "ocn:6872", "ocn:1111", "ocn:2222",
                                            "ocn:3333"}  # fmt: skip
    by_ocn = {r["left_id"]: r for r in rows}
    assert by_ocn["ocn:6534"]["right_id"] == "frn:0000000001"
    assert by_ocn["ocn:6534"]["score"] == "0.661235"  # from the Splink run, when stored
    assert (by_ocn["ocn:6872"]["right_id"], by_ocn["ocn:6872"]["right_source"],
            by_ocn["ocn:6872"]["score"]) == ("lei:ABC", "gleif", "")  # fmt: skip
    assert by_ocn["ocn:1111"]["right_id"].startswith("frn:9")
    assert all(r["exact_name"] == "true" and r["sample"] == "nanp" and not r["label"]
               for r in rows)  # fmt: skip
    assert sl.draw_nanp(con, n=5) == rows  # same seed, same sample
    assert len(sl.draw_nanp(con, n=2)) == 2
    con.close()


def test_add_nanp_sample_keeps_other_rows_and_never_redraws(dbs, tmp_path):
    staging, _ = dbs
    csv_path = tmp_path / "labels.csv"
    rmd = {f: "" for f in sl.FIELDS} | {"sample": "rmd", "pair_id": "rmd-01",
                                        "left_id": "frn:0000000002", "right_id": "lei:ABC",
                                        "right_source": "gleif", "exact_name": "false"}  # fmt: skip
    sl.write_labels([rmd], csv_path)
    sl.add_nanp_sample(staging, csv_path)
    rows = sl.read_labels(csv_path)
    assert [r["sample"] for r in rows] == ["nanp"] * 5 + ["rmd"]
    assert list(rows[0]) == sl.FIELDS
    with pytest.raises(SystemExit):
        sl.add_nanp_sample(staging, csv_path)


def _row(pid, sample="nanp", left="ocn:6534", right="frn:0000000001", src="frn"):
    return {f: "" for f in sl.FIELDS} | {"sample": sample, "pair_id": pid, "left_id": left,
                                         "right_id": right, "right_source": src}  # fmt: skip


def test_session_keeps_rows_appended_while_labeling(tmp_path):
    p = tmp_path / "labels.csv"
    sl.write_labels([_row("nanp-01"), _row("nanp-02")], p)
    s = sl.StagingSession(p)
    s.answer("same", "renamed")
    # U2 appends the RMD rows while the user is labeling.
    sl.write_labels(sl.read_labels(p) + [_row("rmd-01", "rmd")], p)
    s.answer("different")
    rows = sl.read_labels(p)
    assert [(r["pair_id"], r["label"]) for r in rows] == [
        ("nanp-01", "same"), ("nanp-02", "different"), ("rmd-01", "")]  # fmt: skip
    assert s.finished and s.refresh() and not s.finished
    assert s.current["pair_id"] == "rmd-01"
    s.answer("unsure")
    assert s.finished and not s.refresh()
    assert sl.read_labels(p)[2]["label"] == "unsure"
    assert sl.read_labels(p)[0]["note"] == "renamed"


def test_assigned_dates_line():
    import datetime as dt

    d1, d2 = dt.date(2003, 1, 7), dt.date(2025, 11, 25)
    assert (
        sl._assigned(d1, d2, 9, 13, 21)
        == "2003-01-07 to 2025-11-25 (9 dates); 13 of 21 codes dated"
    )
    assert sl._assigned(d1, d1, 1, 3, 3) == "2003-01-07 (one date)"
    assert sl._assigned(None, None, 0, 0, 4).startswith("no dates")


def test_render_nanp_and_rmd_pairs(dbs):
    staging, main = dbs
    s_con, m_con = _open(staging), _open(main)
    render = sl.make_render(s_con, m_con)

    class S:  # minimal stand-in for a session
        review, index, pos, order, done = False, 0, 0, [0], 0

    S.rows = [_row("nanp-01")]
    S.current = S.rows[0]
    text = render(m_con, S)
    assert "NEW CINGULAR WIRELESS PCS, LLC - IL" in text  # name as written
    assert "IL" in text and "2 assigned of 2 codes" in text
    assert "Codes assigned:  2026-11-01 (one date); 1 of 2 codes dated" in text
    assert "NANPA file of 2026-11-23" in text
    assert "New Cingular Wireless PCS, LLC" in text
    assert "compare names only" in text
    assert "0.66" not in text  # score hidden

    S.rows = [_row("rmd-01", "rmd", "frn:0000000002", "lei:ABC", "gleif")]
    S.current = S.rows[0]
    text = render(m_con, S)
    assert "GCI COMMUNICATION CORP." in text and "GENERAL COMMUNICATION" in text
    assert "2550 Denali St, Anchorage, US" in text and "Corporation (general)" in text
    assert "same address: no" in text and "same ZIP: YES" in text and "same city: YES" in text
    assert "same phone: n/a" in text
    assert "SECRET" not in text and "H-ZIP" not in text  # hashes never shown
    s_con.close()
    m_con.close()


def test_label_command_end_to_end(dbs, tmp_path, capsys):
    staging, main = dbs
    p = tmp_path / "labels.csv"
    sl.write_labels([_row("nanp-01")], p)
    appended = []

    def ask(prompt):
        # After the first answer, U2 appends an RMD row; the labeler must reach it.
        if prompt.startswith("Optional note") and not appended:
            sl.write_labels(sl.read_labels(p) + [_row("rmd-01", "rmd", "frn:0000000002",
                                                      "frn:0000000001")], p)  # fmt: skip
            appended.append(1)
            return "abbreviated"
        return next(keys)

    keys = iter(["", "s", "d", ""])
    sl.label(p, staging, main, ask=ask)
    rows = sl.read_labels(p)
    assert [(r["pair_id"], r["label"], r["note"]) for r in rows] == [
        ("nanp-01", "same", "abbreviated"), ("rmd-01", "different", "")]  # fmt: skip
    out = capsys.readouterr().out
    assert "NANP pairs" in out and "PUBLIC" in out and "same phone: no" in out
    assert "End of the list. 2 of 2 labeled" in out

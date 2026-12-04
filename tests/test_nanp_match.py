"""NANP-only matching: OCN names against FRN and GLEIF names, main database read-only."""

import random

import pytest

from teleownermap.matching import nanp as nm
from teleownermap.schema import connect, connect_nanp

WORDS = ["Alpine", "Beacon", "Cedar", "Delta", "Echo", "Falcon", "Granite", "Harbor", "Iris",
         "Juniper", "Keystone", "Lakeside", "Meridian", "Northstar", "Orchid", "Pioneer",
         "Quarry", "Ridge", "Summit", "Tidewater", "Union", "Valley", "Willow",
         "Yukon"]  # fmt: skip
KINDS = ["Telephone", "Communications", "Wireless", "Networks", "Cooperative"]
SHORT = {"Telephone": "TEL.", "Communications": "COMM", "Cooperative": "COOP."}
LEI2 = "gleif_golden_copy/2026-10-30/lei2"
N = 500


@pytest.mark.parametrize(
    ("raw", "core"),
    [("ILLINOIS BELL TEL CO", "ILLINOIS BELL TELEPHONE"),
     ("Illinois Bell Telephone Company", "ILLINOIS BELL TELEPHONE"),
     ("FLAT ROCK TEL. CO-OP, INC.", "FLAT ROCK TELEPHONE COOPERATIVE"),
     ("DELTA COUNTY TELE-COMM, INC.", "DELTA COUNTY TELECOMMUNICATIONS"),
     ("BELLSOUTH TELECOMM INC", "BELLSOUTH TELECOMMUNICATIONS"),
     ("TELE COMMUNICATIONS OF X", "TELECOMMUNICATIONS OF X"),
     ("HAWAIIAN TELCOM", "HAWAIIAN TELCOM")],  # TELCO(M) left as written
)  # fmt: skip
def test_clean_expands_both_sides(raw, core):
    assert nm.clean(raw)[0] == core


def _main_db(path):
    """FRN companies (some only in GLEIF), a person who must never be a candidate."""
    rng = random.Random(3)
    con = connect(path)
    for sid, stype in (("fcc", "fcc_uls_bulk"), (LEI2, "gleif_golden_copy")):
        con.execute(
            "INSERT INTO sources (source_id, source_type, retrieved_at, sha256, "
            "snapshot_label) VALUES (?, ?, now(), 'x', '2026-10-30')",
            [sid, stype],
        )
    con.execute("INSERT INTO records VALUES ('r', 'fcc', 'x', NULL, 't')")
    names = []
    for i in range(N):  # every name distinct, as most real names are
        name = f"{WORDS[i % 24]} {WORDS[(i // 24) % 24]} {KINDS[i % 5]}, Inc."
        names.append(name)
        eid = f"frn:{i:010d}"
        con.execute("INSERT INTO entities VALUES (?, 'company', NULL, NULL)", [eid])
        con.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                    "VALUES (?, ?, 'name', ?, 'r')", [f"a{i}", eid, name])  # fmt: skip
        if rng.random() < 0.3:
            con.execute(
                "INSERT INTO gleif_entities (source_id, lei, line, legal_name, category) "
                "VALUES (?, ?, ?, ?, 'GENERAL')",
                [LEI2, f"LEI{i:017d}", i, name.upper()],
            )
    con.execute("INSERT INTO entities VALUES ('frn:9999999999', 'person', NULL, NULL)")
    con.execute(
        "INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
        "VALUES ('p', 'frn:9999999999', 'name', 'Alpine Alpine Telephone', 'r')"
    )
    con.close()
    return names


def _staging(path, names):
    """OCNs named as NANPA writes them: abbreviated, upper case, a state tag stripped
    earlier by the loader; plus one OCN with no counterpart and the MULT placeholder."""
    con = connect_nanp(path)
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('nanpa', 'nanpa_co_codes', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('n', 'nanpa', 'x', NULL, 't')")
    ocn_names = {}
    for i in range(0, N, 12):
        words = names[i].replace(", Inc.", "").split()
        ocn_names[f"ocn:{i:04d}"] = " ".join(SHORT.get(w, w) for w in words).upper() + " INC"
    ocn_names["ocn:ZZZZ"] = "ZEBRA QUUX CABLEVISION"
    for eid, name in ocn_names.items():
        con.execute("INSERT INTO entities VALUES (?, 'company', NULL, NULL)", [eid])
        con.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                    "VALUES (?, ?, 'name', ?, 'n')", [eid + "/n", eid, name])  # fmt: skip
    con.execute("INSERT INTO entities VALUES ('ocn:MULT', 'company', ['x'], NULL)")
    con.close()
    return ocn_names


def test_run(tmp_path):
    main, staging = tmp_path / "main.duckdb", tmp_path / "staging.duckdb"
    names = _main_db(main)
    ocn_names = _staging(staging, names)
    report = nm.run(staging, main)
    assert report["nanp_input_ocn"] == len(ocn_names)

    con = connect_nanp(staging)
    rank1 = dict(con.execute(
        "SELECT entity_a, entity_b FROM nanp_match_links WHERE rank = 1 AND source_b = 'frn'"
    ).fetchall())  # fmt: skip
    # Every abbreviated OCN name finds its FRN company (the frn side, ignoring GLEIF ties).
    for i in range(0, N, 12):
        assert con.execute(
            "SELECT count(*) FROM nanp_match_links WHERE entity_a = ? AND entity_b = ?",
            [f"ocn:{i:04d}", f"frn:{i:010d}"],
        ).fetchone() == (1,), ocn_names[f"ocn:{i:04d}"]
    assert "ocn:ZZZZ" not in rank1 and "ocn:MULT" not in rank1
    # People are never candidates; every link's evidence adds up to a score.
    assert con.execute(
        "SELECT count(*) FROM nanp_match_links WHERE entity_b = 'frn:9999999999'"
    ).fetchone() == (0,)
    assert con.execute(
        "SELECT count(DISTINCT match_id) = (SELECT count(*) FROM nanp_match_links) "
        "FROM nanp_match_evidence"
    ).fetchone() == (True,)
    # GLEIF names are candidates too.
    assert con.execute(
        "SELECT count(*) > 0 FROM nanp_match_links WHERE source_b = 'gleif'"
    ).fetchone() == (True,)
    con.close()

    # The main database is untouched (only read).
    con = connect(main)
    tables = {t for (t,) in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert not any(t.startswith(("nanp_", "__splink")) for t in tables)
    assert con.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    con.close()

    # Rerunning replaces the links rather than adding to them.
    n = report["links"]
    assert nm.run(staging, main)["links"] == n
    con = connect_nanp(staging)
    assert con.execute("SELECT count(*) FROM nanp_match_links").fetchone() == (n,)


def test_report(tmp_path):
    from teleownermap.nanp_coverage import write_report

    main, staging, out = tmp_path / "m.duckdb", tmp_path / "s.duckdb", tmp_path / "r.md"
    _staging(staging, _main_db(main))
    assert "Matching has not been run" in write_report(staging, main, out)
    nm.run(staging, main)
    text = write_report(staging, main, out)
    assert "### Exact cleaned name (headline; unverified)" in text
    assert "### Splink, name only" in text and "All blocked pairs were kept" in text
    assert out.read_text() == text

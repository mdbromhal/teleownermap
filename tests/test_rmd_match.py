"""RMD-only matching with the saved models: staging file only, main database read-only."""

import csv
import json

import duckdb
import pytest

from teleownermap.matching import rmd as rm
from teleownermap.matching.prepare import build_inputs
from teleownermap.schema import connect

WORDS = ["Alpine", "Beacon", "Cedar", "Delta", "Echo", "Falcon", "Granite", "Harbor", "Iris",
         "Juniper", "Keystone", "Lakeside", "Meridian", "Northstar", "Orchid", "Pioneer",
         "Quarry", "Ridge", "Summit", "Tidewater", "Union", "Valley", "Willow",
         "Yukon"]  # fmt: skip
KINDS = ["Telephone", "Communications", "Wireless", "Networks", "Cooperative"]
LEI2 = "gleif_golden_copy/2026-10-30/lei2"
RMD = "fcc_rmd/2026-11-23/Robocall_Mitigation_Database"
N = 300


def _attr(con, aid, eid, name, value, rid, **hashes):
    con.execute(
        "INSERT INTO attributes (attribute_id, entity_id, name, value, is_sensitive, hmac_full, "
        "hmac_zip, hmac_city, record_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            aid,
            eid,
            name,
            value,
            name == "phone",
            hashes.get("full"),
            hashes.get("zip"),
            hashes.get("city"),
            rid,
        ],
    )


def _main_db(path):
    """FCC companies (built into match_input_fcc_org as in November), GLEIF copies of some,
    then an RMD snapshot: providers new to the database under a new FRN with a near-copy
    of an FCC name, one provider whose FRN is already in FCC data, a person-typed
    provider and its contact person."""
    con = connect(path)
    for sid, stype in (("fcc", "fcc_uls_bulk"), (LEI2, "gleif_golden_copy"), (RMD, "fcc_rmd")):
        con.execute(
            "INSERT INTO sources (source_id, source_type, retrieved_at, sha256, "
            "snapshot_label) VALUES (?, ?, now(), 'x', '2026-10-30')",
            [sid, stype],
        )
    con.execute("INSERT INTO records VALUES ('r', 'fcc', 'x', NULL, 't')")
    names = []
    for i in range(N):
        name = f"{WORDS[i % 24]} {WORDS[(i // 24) % 24]} {KINDS[i % 5]}, Inc."
        names.append(name)
        eid = f"frn:{i:010d}"
        con.execute("INSERT INTO entities VALUES (?, 'company', NULL, NULL)", [eid])
        con.execute("INSERT INTO entity_records VALUES (?, 'r')", [eid])
        _attr(con, f"a{i}", eid, "name", name, "r")
        _attr(con, f"z{i}", eid, "address", None, "r", full=f"F{i}", zip=f"Z{i}", city="C")
        if i % 3 == 0:
            con.execute(
                "INSERT INTO gleif_entities (source_id, lei, line, legal_name, category, "
                "legal_hmac_full, legal_hmac_zip, legal_hmac_city) "
                "VALUES (?, ?, ?, ?, 'GENERAL', ?, ?, 'C')",
                [LEI2, f"LEI{i:017d}", i, name.upper(), f"F{i}", f"Z{i}"],
            )
    build_inputs(con, gleif_lei2=LEI2)
    for t in ("match_input_names", "match_input_gleif", "match_input_fcc_hashes"):
        con.execute(f"DROP TABLE {t}")  # as after the November run

    def filing(n, frn, etype, name, **hashes):
        rid = f"{RMD}:row{n}"
        con.execute("INSERT INTO records VALUES (?, ?, 'x', ?, 't')",
                    [rid, RMD, json.dumps({"frn": frn})])  # fmt: skip
        eid = f"frn:{frn}"
        new = con.execute("SELECT count(*) = 0 FROM entities WHERE entity_id = ?", [eid])
        if new.fetchone()[0]:
            con.execute("INSERT INTO entities VALUES (?, ?, NULL, NULL)", [eid, etype])
        con.execute("INSERT INTO entity_records VALUES (?, ?)", [eid, rid])
        _attr(con, f"{rid}/n", eid, "name", name, rid)
        if hashes:
            _attr(con, f"{rid}/a", eid, "address", None, rid, **hashes)
        _attr(con, f"{rid}/p", eid, "phone", None, rid, full=f"PH{n}")
        contact = f"{rid}/contact"
        con.execute("INSERT INTO entities VALUES (?, 'person', NULL, NULL)", [contact])
        con.execute("INSERT INTO entity_records VALUES (?, ?)", [contact, rid])
        _attr(con, f"{rid}/c", contact, "name", name.split()[0] + " Smith", rid)

    for i in range(0, N, 10):  # new FRN, same name, same address
        filing(
            i,
            f"9{i:09d}",
            "company",
            names[i].replace(", Inc.", " Inc"),
            full=f"F{i}",
            zip=f"Z{i}",
            city="C",
        )
    filing(1, f"{1:010d}", "company", names[1])  # FRN already in FCC data
    filing(2, "8000000002", "person", names[2])  # person-typed provider: left out
    filing(3, "8000000003", "company", "Zebra Quux Cablevision")  # no counterpart
    con.close()
    return names


def _models(tmp_path):
    """The saved models, with the name-frequency adjustment off: in a few hundred fake
    names every name is "common", which would rank exact names below near-misses."""
    out = tmp_path / "models"
    out.mkdir()
    for name in ("org_fcc", "org_gleif"):
        model = json.loads((rm.MODEL_DIR / f"match_model_{name}.json").read_text())
        for level in model["comparisons"][0]["comparison_levels"]:
            level.pop("tf_adjustment_column", None)
        (out / f"match_model_{name}.json").write_text(json.dumps(model))
    return out


def test_run_and_sample(tmp_path):
    main, staging = tmp_path / "main.duckdb", tmp_path / "staging.duckdb"
    models = _models(tmp_path)
    _main_db(main)
    before = duckdb.connect(str(main), read_only=True)
    main_tables = before.execute("SELECT table_name, estimated_size FROM duckdb_tables() "
                                 "ORDER BY 1").fetchall()  # fmt: skip
    before.close()

    report = rm.run(staging, main, models)
    assert report["providers"] == 30 + 3
    assert report["providers_matched"] == 30 + 2  # the person-typed provider is left out

    con = duckdb.connect(str(staging), read_only=True)
    links = con.execute("SELECT entity_a, entity_b, target, rank, score, exact_name "
                        "FROM rmd_match_links").fetchall()  # fmt: skip
    rank1 = {(a, t): b for a, b, t, r, _, _ in links if r == 1}
    for i in range(0, N, 10):
        assert rank1[(f"frn:9{i:09d}", "fcc")] == f"frn:{i:010d}"
        if i % 3 == 0:
            assert rank1[(f"frn:9{i:09d}", "gleif")] == f"lei:LEI{i:017d}"
    # Never matched to its own FRN; the person-typed provider and contacts never appear.
    assert all(a != b for a, b, *_ in links)
    assert not any("8000000002" in a or "contact" in b for a, b, *_ in links)
    assert ("frn:8000000003", "fcc") not in rank1
    assert all(e for a, b, t, r, s, e in links if r == 1 and a.startswith("frn:9"))
    # Every link's evidence adds up to its match weight.
    assert con.execute("""
        SELECT bool_and(abs(l.match_weight - e.w) < 1e-6) FROM rmd_match_links l
        JOIN (SELECT match_id, sum(weight) w FROM rmd_match_evidence GROUP BY 1) e
        USING (match_id)
    """).fetchone() == (True,)
    assert con.execute("SELECT in_db_before FROM rmd_providers WHERE entity_id = ?",
                       [f"frn:{1:010d}"]).fetchone() == (True,)  # fmt: skip
    assert con.execute("SELECT count(*) FROM runs").fetchone() == (1,)
    # Exact-name pairs are kept before any scoring: every new-FRN provider's FCC twin.
    exact = set(con.execute("SELECT entity_a, entity_b FROM rmd_exact_names "
                            "WHERE target = 'fcc'").fetchall())  # fmt: skip
    assert {(f"frn:9{i:09d}", f"frn:{i:010d}") for i in range(0, N, 10)} <= exact
    assert not any(a == b for a, b in exact)
    assert report["fcc_providers_exact_name_any_score"] >= 30
    con.close()

    # The main database is untouched.
    after = duckdb.connect(str(main), read_only=True)
    assert after.execute("SELECT table_name, estimated_size FROM duckdb_tables() "
                         "ORDER BY 1").fetchall() == main_tables  # fmt: skip
    after.close()

    # Rerunning replaces the links.
    n = len(links)
    rm.run(staging, main, models)
    con = duckdb.connect(str(staging), read_only=True)
    assert con.execute("SELECT count(*) FROM rmd_match_links").fetchone() == (n,)
    con.close()

    rows = rm.sample(staging, n=5)
    assert len(rows) == 5 and rows == rm.sample(staging, n=5)  # seeded
    assert all(float(r["score"]) >= 0.9 and r["sample"] == "rmd" for r in rows)


def test_sample_appends_in_label_format(tmp_path, monkeypatch):
    from teleownermap.matching.staging_label import FIELDS

    staging = tmp_path / "s.duckdb"
    con = rm.connect_staging(staging)
    con.execute("INSERT INTO rmd_providers VALUES ('frn:1', 'company', false, false, true)")
    con.execute("INSERT INTO rmd_match_links VALUES ('m1', 'frn:1', 'frn:2', 'fcc', 'v', "
                "0.95, 5, 1, 'A', 'A', true)")  # fmt: skip
    con.close()
    labels = tmp_path / "labels.csv"
    nanp = dict.fromkeys(FIELDS, "") | {"sample": "nanp", "pair_id": "nanp-01"}
    with labels.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerow(nanp)
    argv = ["rmd", "sample", "--staging", str(staging), "--labels", str(labels)]
    monkeypatch.setattr("sys.argv", argv)
    rm.main()
    rows = list(csv.DictReader(labels.open()))
    assert rows[0] == nanp  # existing rows kept as they were
    assert rows[1] == {"sample": "rmd", "pair_id": "rmd-01", "left_id": "frn:1",
                       "right_id": "frn:2", "right_source": "frn", "score": "0.950000",
                       "exact_name": "true", "label": "", "note": "",
                       "labeled_at": ""}  # fmt: skip
    with pytest.raises(SystemExit):  # never drawn twice
        rm.main()

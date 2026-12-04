"""End-to-end matching on a synthetic database: FRN companies, a few duplicated under a second
FRN, most also registered in GLEIF (some under a native-script or reordered name), and
sibling companies that differ only in legal form."""

import random

import pytest

from teleownermap.ingest.hashing import hash_address
from teleownermap.matching import shared
from teleownermap.matching.prepare import build_inputs, latest_gleif_sources
from teleownermap.matching.run import run_all
from teleownermap.schema import connect

KEY = b"k" * 32
WORDS = ["Alpine", "Beacon", "Cedar", "Delta", "Echo", "Falcon", "Granite", "Harbor", "Iris",
         "Juniper", "Keystone", "Lakeside", "Meridian", "Northstar", "Orchid", "Pioneer",
         "Quarry", "Ridge", "Summit", "Tidewater", "Union", "Valley", "Willow",
         "Yukon"]  # fmt: skip
KINDS = ["Wireless", "Telecom", "Communications", "Cellular", "Networks", "Broadband"]
STATES = ["NY", "TX", "CA", "IL", "NC", "WA", "FL", "OH"]
N = 150
LEI2, RR, REPEX = (f"gleif_golden_copy/2026-10-30/{k}" for k in ("lei2", "rr", "repex"))


def _addr(rng, i):
    state = STATES[i % len(STATES)]
    return dict(street=f"{rng.randint(1, 9999)} Main St", street2=None, city=f"Town{i % 40}",
                state=state, zip_code=f"{10000 + i * 37:05d}", country="US")  # fmt: skip


def build_db():
    rng = random.Random(1)
    con = connect()
    for sid, stype in (("fcc", "fcc_uls_bulk"), (LEI2, "gleif_golden_copy"),
                       (RR, "gleif_golden_copy"), (REPEX, "gleif_golden_copy")):  # fmt: skip
        con.execute(
            "INSERT INTO sources (source_id, source_type, retrieved_at, sha256, "
            "snapshot_label) VALUES (?, ?, now(), 'x', '2026-10-30')",
            [sid, stype],
        )
    names = set()
    while len(names) < N:
        names.add(f"{rng.choice(WORDS)} {rng.choice(WORDS)} {rng.choice(KINDS)}")
    names = sorted(names)
    frn = 0

    def fcc_entity(name, a, etype="company"):
        nonlocal frn
        frn += 1
        eid = f"frn:{frn:010d}"
        rid = f"fcc:{frn}"
        con.execute("INSERT INTO records VALUES (?, 'fcc', 'x', NULL, 't')", [rid])
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, ?)", [eid, etype])
        h = hash_address(KEY, **a)
        for attr, value, full in (("name", name, None), ("address", "x", h.full),
                                  ("phone", "p", f"phone{frn % 97}")):  # fmt: skip
            con.execute(
                "INSERT INTO attributes (attribute_id, entity_id, name, value, hmac_full, "
                "hmac_zip, hmac_city, record_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [f"{rid}/{attr}", eid, attr, value, full,
                 h.zip if attr == "address" else None, h.city if attr == "address" else None,
                 rid],
            )  # fmt: skip
        return eid

    truth = {}
    for i, name in enumerate(names):
        a = _addr(rng, i)
        eid = fcc_entity(f"{name}, Inc.", a)
        if i % 10 == 0:  # same company under a second FRN, name typed differently
            fcc_entity(f"{name.upper()} INC", a)
        if i % 4 != 3:  # registered in GLEIF, with a parent
            lei = f"LEI{i:017d}"
            truth[eid] = f"lei:{lei}"
            gl_name = f"{name} Incorporated" if i % 3 else f"{name}, Inc."
            h = hash_address(KEY, **{**a, "street": a["street"] + ", Floor 2",
                                     "state": f"US-{a['state']}"})  # fmt: skip
            con.execute(
                "INSERT INTO gleif_entities (source_id, lei, line, legal_name, other_names, "
                "category, registration_status, legal_country, legal_hmac_full, "
                "legal_hmac_zip, legal_hmac_city) VALUES (?, ?, ?, ?, ?, 'GENERAL', 'ISSUED', "
                "'US', ?, ?, ?)",
                [LEI2, lei, i + 2, gl_name, [], h.full, h.zip, h.city],
            )  # fmt: skip
            con.execute(
                "INSERT INTO gleif_entities (source_id, lei, line, legal_name, other_names, "
                "category, registration_status, legal_country) VALUES (?, ?, ?, ?, [], "
                "'GENERAL', 'ISSUED', 'JP')",
                [LEI2, f"PAR{i:017d}", 10_000 + i, f"Parent Holdings {i}"],
            )  # fmt: skip
            con.execute(
                "INSERT INTO gleif_relationships (source_id, line, child_lei, parent_id, "
                "parent_id_type, relationship_type, relationship_status, registration_status)"
                " VALUES (?, ?, ?, ?, 'LEI', 'IS_DIRECTLY_CONSOLIDATED_BY', 'ACTIVE', "
                "'PUBLISHED')",
                [RR, i + 2, lei, f"PAR{i:017d}"],
            )  # fmt: skip
        # Unrelated GLEIF noise sharing words with real names.
        con.execute(
            "INSERT INTO gleif_entities (source_id, lei, line, legal_name, other_names, "
            "category, registration_status, legal_country) VALUES (?, ?, ?, ?, [], 'GENERAL', "
            "'ISSUED', 'GB')",
            [LEI2, f"NOI{i:017d}", 20_000 + i, f"{rng.choice(WORDS)} {rng.choice(KINDS)} Ltd"],
        )  # fmt: skip
    # Siblings: same core name, different legal form, different address.
    sib_inc = fcc_entity("Zenith Wireless Inc", _addr(rng, 900))
    sib_llc = fcc_entity("Zenith Wireless LLC", _addr(rng, 901))
    con.execute("CREATE TABLE _truth AS SELECT * FROM (VALUES " + ", ".join(
        f"('{k}', '{v}')" for k, v in truth.items()) + ") t(a, b)")  # fmt: skip
    con.execute("CREATE TABLE _siblings AS SELECT ? a, ? b", [sib_inc, sib_llc])
    # Two different-name companies run from one office: same address, phone and email.
    office = _addr(rng, 950)
    aff_a = fcc_entity("Quasar Spectrum Holdings LLC", office)
    aff_b = fcc_entity("Orbit Airwaves Inc", office)
    con.execute("UPDATE attributes SET hmac_full = 'officephone' WHERE name = 'phone' "
                "AND entity_id IN (?, ?)", [aff_a, aff_b])  # fmt: skip
    con.execute("CREATE TABLE _affiliates AS SELECT ? a, ? b", [aff_a, aff_b])
    # One FRN (a state) holding licenses under two cities' names, one of them also its own FRN.
    capitol = _addr(rng, 960)
    state = fcc_entity("Wisconsin, State of", capitol, "government")
    con.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                "VALUES ('x/n2', ?, 'name', 'Rice Lake, City of', 'fcc:1')", [state])  # fmt: skip
    city = fcc_entity("Rice Lake, City of", capitol, "government")
    con.execute("CREATE TABLE _shared_frn AS SELECT ? state, ? city", [state, city])
    build_inputs(con, gleif_lei2=LEI2)
    run_all(con)
    shared.build(con)
    return con


@pytest.fixture(scope="module")
def con():
    return build_db()


def test_inputs_split_suffix_and_skip_nothing(con):
    row = con.execute("SELECT name_core, suffix FROM match_input_fcc_org "
                      "WHERE entity_id = 'frn:0000000001'").fetchone()  # fmt: skip
    assert row[0] and row[1] == "INC"
    assert latest_gleif_sources(con) == {"lei2": LEI2, "rr": RR, "repex": REPEX}


def test_true_gleif_record_ranks_first(con):
    hits, total = con.execute("""
        SELECT count(*) FILTER (m.rank = 1), count(*) FROM _truth t
        LEFT JOIN match_links m ON m.entity_a = t.a AND m.entity_b = t.b
    """).fetchone()
    assert hits / total > 0.9


def test_second_frn_is_a_candidate(con):
    assert (
        con.execute("""
        SELECT count(*) FROM match_links WHERE model_version LIKE '%-org_fcc-%' AND rank = 1
    """).fetchone()[0]
        >= 2 * (N // 10) * 0.9
    )


def test_sibling_legal_forms_count_against(con):
    """Same name, different legal form and address: never a confident match, and wherever a
    differing legal form appears it weighs against."""
    assert (
        con.execute("""
        SELECT count(*) FROM match_links m JOIN _siblings s ON m.entity_a = s.a
        AND m.entity_b = s.b WHERE m.score >= 0.9
    """).fetchone()[0]
        == 0
    )
    weights = con.execute("SELECT weight FROM match_evidence WHERE comparison LIKE "
                          "'Legal form: All other%'").fetchall()  # fmt: skip
    assert all(w < 0 for (w,) in weights)


def test_evidence_is_labeled(con):
    rows = con.execute("SELECT DISTINCT split_part(comparison, ':', 1) FROM match_evidence")
    labels = {r for (r,) in rows.fetchall()}
    assert {"Prior", "Name", "Legal form", "Address"} <= labels


def test_evidence_adds_up_to_match_weight(con):
    bad = con.execute("""
        SELECT count(*) FROM (
            SELECT m.match_id, m.score, sum(e.weight) w FROM match_links m
            JOIN match_evidence e USING (match_id) GROUP BY ALL
        ) WHERE abs(w - log2(score / (1 - score))) > 1e-6 AND score < 1
    """).fetchone()[0]
    assert bad == 0


def test_never_chained_and_top_five(con):
    assert con.execute("SELECT max(rank) FROM match_links").fetchone()[0] <= 5
    # No link was added that the model didn't score directly (no transitive closure).
    assert con.execute("SELECT count(*) FROM match_links WHERE entity_a = entity_b"
                       ).fetchone()[0] == 0  # fmt: skip


def test_candidates_promoted_with_parent_chain(con):
    lei = con.execute("SELECT b FROM _truth LIMIT 1").fetchone()[0]
    parent = "lei:PAR" + lei[7:]
    assert con.execute("SELECT count(*) FROM entities WHERE entity_id IN (?, ?)",
                       [lei, parent]).fetchone()[0] == 2  # fmt: skip
    assert con.execute("SELECT count(*) FROM relationships WHERE subject_entity_id = ? "
                       "AND interested_party_id = ?", [lei, parent]).fetchone()[0] >= 1  # fmt: skip


def test_sample_is_seeded_stratified_and_names_free(con):
    from teleownermap.matching import label

    a, b = label.draw_sample(con, 40), label.draw_sample(con, 40)
    assert a == b and a
    strata = {(r["run"], r["stratum"]) for r in a}
    assert strata == set(label.stratum_sizes(con))
    assert all(r["entity_a"].startswith(("frn:", "lei:")) for r in a)
    pairs = {frozenset((r["entity_a"], r["entity_b"])) for r in a}
    assert len(pairs) == len(a)  # a dedupe pair is sampled once, not once per direction


def test_evaluate_weights_strata(con, tmp_path):
    from teleownermap.matching import label

    rows = label.draw_sample(con, 40)
    truth = {(a, b) for a, b in con.execute("SELECT a, b FROM _truth").fetchall()}
    for r in rows:
        r["label"] = "same" if (r["entity_a"], r["entity_b"]) in truth else "unsure"
        if r["run"] == "org_fcc":
            r["label"] = "same"
    path = tmp_path / "labels.csv"
    label.write_labels(rows, path)
    report = label.evaluate(con, path)
    assert "| org_gleif |" in report and "| org_fcc | 100%" in report


def test_wilson_interval():
    from teleownermap.matching.label import wilson

    low, high = wilson(9, 10)
    assert 0.59 < low < 0.6 and 0.98 < high < 0.99


def test_shared_contact_only_is_related_not_same(con):
    a, b = con.execute("SELECT a, b FROM _affiliates").fetchone()
    assert con.execute("SELECT count(*) FROM match_links WHERE (entity_a, entity_b) IN "
                       "((?, ?), (?, ?))", [a, b, b, a]).fetchone()[0] == 0  # fmt: skip
    kinds = {k for k, _, others in shared.shared_with(con, a) if b in others}
    assert kinds == {"address", "phone"}
    assert all(n >= 2 for _, n, _ in shared.shared_with(con, a))


def test_candidates_have_similar_names(con):
    assert con.execute("SELECT count(*) FROM match_evidence WHERE comparison LIKE "
                       "'Name: All other%'").fetchone()[0] == 0  # fmt: skip


def test_frn_with_unrelated_names_is_flagged_on_its_matches(con):
    state, city = con.execute("SELECT state, city FROM _shared_frn").fetchone()
    flagged = {e for (e,) in con.execute("SELECT entity_id FROM frn_name_conflicts").fetchall()}
    assert state in flagged and city not in flagged
    rows = con.execute(
        """
        SELECT e.weight FROM match_links m JOIN match_evidence e USING (match_id)
        WHERE m.entity_a = ? AND m.entity_b = ? AND e.comparison LIKE 'Flag:%'
    """,
        [city, state],
    ).fetchall()
    assert rows == [(0.0,)]


def test_label_session_saves_each_answer_and_can_go_back(tmp_path):
    from teleownermap.matching import label

    path = tmp_path / "labels.csv"
    rows = [dict(zip(label.FIELDS, (f"frn:{i}", f"frn:{i + 10}", "org_fcc", "s", "", "", ""),
                     strict=True)) for i in range(3)]  # fmt: skip
    rows[0]["label"] = "same"
    label.write_labels(rows, path)
    s = label.LabelSession(path)
    assert s.index == 1 and s.done == 1  # resumes at the first unlabeled pair
    s.answer("different", "  sister company  ")
    assert label.read_labels(path)[1]["label"] == "different"
    assert label.read_labels(path)[1]["note"] == "sister company"
    s.back()
    s.back()
    s.answer("unsure")  # change an earlier answer
    assert [r["label"] for r in label.read_labels(path)] == ["unsure", "different", ""]
    s.forward()
    s.answer("same")
    assert s.finished and s.current is None and s.done == 3
    with pytest.raises(ValueError):
        label.LabelSession(path).answer("maybe")


def test_labeler_shows_filing_dates_including_seller_side():
    from teleownermap.matching import label

    db = connect()
    db.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256, "
               "snapshot_label) VALUES ('fcc', 'fcc_uls_bulk', now(), 'x', 's')")  # fmt: skip
    for rid in ("r1", "r2", "r3"):
        db.execute("INSERT INTO records VALUES (?, 'fcc', 'x', NULL, 't')", [rid])
    for eid in ("frn:1", "frn:2", "frn:3", "lei:L"):
        db.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')", [eid])
    db.execute("INSERT INTO events VALUES ('e1', 'frn:1', NULL, 'assignment_application', "
               "DATE '2013-05-28', 'day', 'r1')")  # fmt: skip
    db.execute("INSERT INTO events VALUES ('e2', 'lei:L', NULL, 'lei_registration', "
               "DATE '2018-11-09', 'day', 'r3')")  # fmt: skip
    # frn:1 sells a license to frn:2 in 2018: only a relationship row names the seller.
    db.execute("INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
               "interest_type, graph, basis, assertion_status, filing_date, record_id) VALUES "
               "('x', 'frn:1', 'frn:2', 'assignor', 'none', 'documented', 'stated', "
               "DATE '2018-03-20', 'r2')")  # fmt: skip
    assert label.filing_dates(db, "frn:1") == ["2013-05-28 to 2018-03-20 (2 dates)"]
    assert label.filing_dates(db, "frn:2") == ["2018-03-20 (one date)"]
    assert label.filing_dates(db, "frn:3") == []
    fields = dict(label.describe(db, "frn:1"))
    assert fields["FCC filings"] == ["2013-05-28 to 2018-03-20 (2 dates)"]
    assert "FCC filings" not in dict(label.describe(db, "frn:3"))
    assert dict(label.describe(db, "lei:L"))["GLEIF dates"] == ["lei registration: 2018-11-09"]


def test_labeler_dates_each_name_by_its_application():
    from teleownermap.matching import label

    db = connect()
    db.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256, "
               "snapshot_label) VALUES ('a', 'fcc_uls_bulk', now(), 'x', 's')")  # fmt: skip
    db.execute("INSERT INTO entities (entity_id, entity_type) VALUES ('frn:1', 'company')")
    # Application 7 names the FRN "Old Co" (filed 2006); application 9 names it "New Co"
    # (filed 2011). Each name's EN row and the application's HD row share the FCC ID.
    for rid, usi in (("en7", "7"), ("hd7", "7"), ("en9", "9"), ("hd9", "9"), ("en5", "5")):
        db.execute("INSERT INTO records VALUES (?, 'a', 'x', ?, 't')",
                   [rid, f'{{"unique_system_identifier": "{usi}"}}'])  # fmt: skip
    for rid, name in (("en7", "Old Co"), ("en9", "New Co"), ("en5", "Undated Co")):
        db.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                   "VALUES (?, 'frn:1', 'name', ?, ?)", [rid, name, rid])  # fmt: skip
    for eid, rid, day in (("e7", "hd7", "2006-02-13"), ("e9", "hd9", "2011-10-31"),
                          ("ef", "hd9", "2099-01-01")):  # fmt: skip
        db.execute("INSERT INTO events VALUES (?, 'frn:1', NULL, 'application:TC', ?, 'day', ?)",
                   [eid, day, rid])  # fmt: skip
    assert label.name_years(db, "frn:1") == {"Old Co": (2006, 2006), "New Co": (2011, 2011)}
    assert dict(label.describe(db, "frn:1"))["Name"] == [
        "New Co  (2011)", "Old Co  (2006)", "Undated Co"]  # fmt: skip


def test_review_session_visits_only_unsure_and_skipped(tmp_path):
    from teleownermap.matching import label

    path = tmp_path / "labels.csv"
    answers = ["same", "unsure", "different", "", "unsure"]
    rows = [dict(zip(label.FIELDS, (f"frn:{i}", f"frn:{i + 10}", "org_fcc", "s", a, "n", ""),
                     strict=True)) for i, a in enumerate(answers)]  # fmt: skip
    label.write_labels(rows, path)
    s = label.LabelSession(path, review=True)
    assert s.order == [1, 3, 4] and s.index == 1
    s.answer("same", "checked")
    assert s.index == 3
    s.back()
    assert s.index == 1  # back stays within the round
    s.forward()
    s.forward()
    s.answer("unsure")
    assert s.finished
    assert [r["label"] for r in label.read_labels(path)] == [
        "same",
        "same",
        "different",
        "",
        "unsure",
    ]
    assert label.LabelSession(path, review=True).order == [3, 4]  # next round


def test_text_labeler_answers_notes_back_and_quit(con, tmp_path, capsys):
    from teleownermap.matching import label

    path = tmp_path / "labels.csv"
    label.write_labels(label.draw_sample(con, 6), path)
    keys = iter(["", "x", "s", "renamed", "b", "d", "", "q"])
    label.label_cli(con, path, ask=lambda prompt: next(keys))
    rows = label.read_labels(path)
    # Pair 1: same + note, then went back and changed to different, Enter kept the note.
    assert (rows[0]["label"], rows[0]["note"]) == ("different", "renamed")
    assert all(not r["label"] for r in rows[1:])
    out = capsys.readouterr().out
    assert "SAME LEGAL ENTITY" in out and "PUBLIC" in out  # the help explains both
    assert "RECORD A" in out and "RECORD B" in out and "=" * 78 in out
    assert "Please type s, d, u" in out  # invalid key is explained, not ignored


def test_evaluate_rescore_places_labels_by_current_scores(con, tmp_path):
    # M2: on a rerun database, labels move to the stratum their pair now has; pairs no
    # longer stored are left out and counted. Without rescore the drawn stratum is used.
    from teleownermap.matching import label

    rows = label.draw_sample(con, 40)
    for r in rows:
        r["label"] = "same"
    rows[0]["stratum"] = "rank1 0.0-0.5" if rows[0]["stratum"] != "rank1 0.0-0.5" else "rank2-5"
    gone = {
        "entity_a": "frn:none1",
        "entity_b": "frn:none2",
        "run": "org_fcc",
        "stratum": "rank1 0.99-1.01",
        "label": "different",
        "note": "",
        "labeled_at": "",
    }
    kept, counts = label.restratify(con, [*rows, gone])
    assert counts == {"kept": len(rows), "moved": 1, "not_stored": 1}
    assert len(kept) == len(rows) and all(r["entity_a"] != "frn:none1" for r in kept)
    # Reversed direction finds the same stored pair.
    flipped = {**rows[1], "entity_a": rows[1]["entity_b"], "entity_b": rows[1]["entity_a"]}
    assert label.restratify(con, [flipped])[1]["kept"] == 1
    path = tmp_path / "labels.csv"
    label.write_labels([*rows, gone], path)
    report = label.evaluate(con, path, rescore=True)
    assert "re-placed" in report and f"{len(rows) + 1} of {len(rows) + 1} pairs labeled" in report
    assert "re-placed" not in label.evaluate(con, path)


def test_help_key_shows_the_callers_intro(con, tmp_path, capsys):
    # Regression (2026-12-04): `h` printed the FCC intro even when a caller (the NANP/RMD
    # labeler) passed its own.
    from teleownermap.matching import label

    path = tmp_path / "labels.csv"
    label.write_labels(label.draw_sample(con, 2), path)
    keys = iter(["", "h", "q"])  # Enter to start, help, quit
    label.label_cli(con, path, ask=lambda prompt: next(keys), intro="CUSTOM INTRO TEXT")
    out = capsys.readouterr().out
    assert out.count("CUSTOM INTRO TEXT") == 2 and "SAME LEGAL ENTITY" not in out

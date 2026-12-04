"""Negative-control report: loading the FRN table, named upstream parties, report text."""

import datetime as dt

from teleownermap.negative_controls import (
    ControlFrn,
    _core,
    entity_names,
    load,
    named_upstream,
    run,
)
from teleownermap.schema import connect

SNAP = dt.date(2026, 10, 25)


def _db():
    con = connect()
    con.execute(
        "INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
        "VALUES ('s', 't', now(), 'x')"
    )
    con.execute("INSERT INTO records VALUES ('r', 's', 'x', NULL, 't')")
    for eid, name in (
        ("frn:1", "Lic LLC"),
        ("frn:2", "Mid Holdings LLC"),
        ("frn:3", "Parent Inc."),
        ("frn:4", "Old Investor plc"),
    ):
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')", [eid])
        con.execute(
            "INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
            "VALUES (?, ?, 'name', ?, 'r')",
            [f"a{eid}", eid, name],
        )

    def rel(rid, owner, owned, itype, graph, hi, filed=None):
        con.execute(
            "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
            "interest_type, graph, share_min, share_max, filing_date, basis, assertion_status, "
            "record_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'documented', 'stated', 'r')",
            [rid, owner, owned, itype, graph, hi if graph != "none" else 0.0, hi, filed],
        )

    rel("d", "frn:2", "frn:1", "shareholding", "equity", 1.0)
    rel("n", "frn:3", "frn:1", "named_indirect_holder", "none", 1.0)
    rel("future", "frn:4", "frn:1", "named_holding", "none", 0.45, dt.date(2027, 1, 1))
    return con


def test_named_upstream_excludes_walked_nodes_and_later_filings():
    con = _db()
    assert named_upstream(con, ["frn:1", "frn:2"], SNAP) == {"frn:3": 1.0}
    assert named_upstream(con, ["frn:1", "frn:3"], SNAP) == {}


def test_report_separates_equity_walk_from_named_parent():
    con = _db()
    c = ControlFrn("1", "1", "Lic LLC", "Parent Inc.", "yes", "")
    text = run(con, [c], SNAP)
    assert "| 1 | 1 | 1 | 100% | 0 | no | yes |" in text  # Mid files nothing: all unknown
    assert "Parent Inc. (≤100%)" in text
    assert "Old Investor" not in text


def test_core_and_load(tmp_path):
    assert _core("AT&T Inc.") == _core("AT&T INC") == "AT&T"
    (tmp_path / "c.csv").write_text("control_id,expected_top_parent\n1,P Inc.\n")
    (tmp_path / "f.csv").write_text(
        "control_id,frn,licensee_names,draft_include,verified\n"
        "1,0001,A,yes,\n1,0002,B,check,\n1,,C,yes,\n"
    )
    rows = load({"yes"}, tmp_path / "c.csv", tmp_path / "f.csv")
    assert [(r.frn, r.expected_top_parent) for r in rows] == [("0001", "P Inc.")]


def test_summary_counts_parent_reached_in_named_upstream_view():
    con = _db()
    c = ControlFrn("1", "1", "Lic LLC", "Parent Inc.", "yes", "")
    text = run(con, [c], SNAP)
    assert "reached in the named-upstream view: 1." in text
    # Mid holds 100% directly; Parent up to 100%: at the high end each is scaled to 50%.
    assert "| 1 | 1 | 1 | 100% | 0 | no | yes | yes | 100% | 50% |" in text


def test_parent_with_its_own_owners_still_counts_as_reached():
    con = _db()
    con.execute("INSERT INTO entities (entity_id, entity_type) VALUES ('frn:5', 'person')")
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, share_min, share_max, basis, assertion_status, record_id) "
        "VALUES ('top', 'frn:5', 'frn:3', 'shareholding', 'equity', 1.0, 1.0, 'documented', "
        "'stated', 'r')"
    )
    text = run(con, [ControlFrn("1", "1", "Lic LLC", "Parent Inc.", "yes", "")], SNAP)
    # Parent's share passes on to its owner, but 50% flows through Parent at the high end.
    assert "| 1 | 1 | 1 | 100% | 0 | no | yes | yes | 50%–100% | 50% |" in text


def test_report_marks_overallocation_activity_proposed_and_empty_controls():
    con = _db()
    rows = [
        ControlFrn("1", "1", "Lic LLC", "Parent Inc.", "yes", "", active_licenses=3),
        ControlFrn("1", "2", "Mid Holdings LLC", "Parent Inc.", "yes", "", active_licenses=0),
    ]
    text = run(con, rows, SNAP, controls={"1": "Parent Inc.", "17": "Leap / Cingular (AT&T)"})
    # FRN 1: documented owners sum to 100%; named-upstream adds Parent up to 100% -> 200%.
    assert "| 50% | no | yes | no | active |" in text
    assert "| no | no | no | inactive |" in text
    assert "- Active FRNs (active licenses at the snapshot): 1 FRNs." in text
    assert "- Inactive FRNs (no active licenses; their records may be old): 1 FRNs." in text
    assert "Controls with no FRNs run: 17 (Leap / Cingular (AT&T))." in text


def test_load_reads_active_licenses(tmp_path):
    (tmp_path / "c.csv").write_text("control_id,expected_top_parent\n1,P Inc.\n")
    (tmp_path / "f.csv").write_text(
        "control_id,frn,licensee_names,active_licenses,draft_include,verified\n"
        "1,0001,A,0,yes,\n1,0002,B,4,yes,\n"
    )
    rows = load({"yes"}, tmp_path / "c.csv", tmp_path / "f.csv")
    assert [r.active_licenses for r in rows] == [0, 4]


def test_proposed_use_names_the_view():
    from teleownermap.metrics.from_db import PROPOSED_LABEL, FilingRule
    from teleownermap.negative_controls import proposed_use

    class G:
        def __init__(self, notes):
            self.stakes = [type("S", (), {"notes": notes})()]

    class R:
        def __init__(self, notes):
            self.graph = G(notes)

    named = {"documented": R(()), "named_upstream": R((f"x: {PROPOSED_LABEL}",))}
    assert proposed_use(named, "frn:1", FilingRule()) == "named-upstream only"
    doc = {"documented": R((f"x: {PROPOSED_LABEL}",)), "named_upstream": R(())}
    assert proposed_use(doc, "frn:1", FilingRule()) == "documented"
    assert proposed_use(doc, "frn:1", FilingRule(p_only_filers=frozenset({"frn:1"}))) == "licensee"
    assert proposed_use({"documented": R(())}, "frn:1", FilingRule()) == "no"


def test_entity_names_picks_newest_dated_name_then_most_records_then_alphabetical():
    con = _db()
    con.execute("INSERT INTO entities (entity_id, entity_type) VALUES ('frn:9', 'company')")
    for aid, eid, name, since in (
        ("x1", "frn:1", "Lic Old LLC", dt.date(2010, 1, 1)),  # newest dated name wins
        ("x2", "frn:1", "Lic New LLC", dt.date(2020, 1, 1)),
        ("x3", "frn:2", "Mid Holdings LLC", None),  # 2 records beat 1
        ("x4", "frn:2", "AAA Mid", None),
        ("x5", "frn:9", "Zeta", None),  # tie on count: alphabetical
        ("x6", "frn:9", "Alpha", None),
    ):
        con.execute(
            "INSERT INTO attributes (attribute_id, entity_id, name, value, valid_from, record_id) "
            "VALUES (?, ?, 'name', ?, ?, 'r')",
            [aid, eid, name, since],
        )
    names = entity_names(con, ["frn:1", "frn:2", "frn:9"])
    assert names == {"frn:1": "Lic New LLC", "frn:2": "Mid Holdings LLC", "frn:9": "Alpha"}


def test_parent_walked_but_never_printed_still_counts_as_reached(monkeypatch):
    # Regression (2026-12-04): "reached in the named-upstream view" only recognized owners
    # whose names were looked up for printing. Here Parent is walked in that view but is not
    # an endpoint (its share passes to its owner), not a controller and, with the printed
    # "named upstream" lists stubbed out, never printed; it must still count.
    from teleownermap import negative_controls as nc

    con = _db()
    con.execute("INSERT INTO entities (entity_id, entity_type) VALUES ('frn:5', 'person')")
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, share_min, share_max, basis, assertion_status, record_id) "
        "VALUES ('top', 'frn:5', 'frn:3', 'shareholding', 'equity', 1.0, 1.0, 'documented', "
        "'stated', 'r')"
    )
    monkeypatch.setattr(nc, "named_upstream", lambda *a, **k: {})
    text = run(con, [ControlFrn("1", "1", "Lic LLC", "Parent Inc.", "yes", "")], SNAP)
    assert "reached in the named-upstream view: 1." in text

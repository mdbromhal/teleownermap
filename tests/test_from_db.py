"""Metrics on the database: documented view vs including unverified top matches."""

import datetime as dt

import pytest

from teleownermap.metrics.from_db import UNVERIFIED_LABEL, analyze_entity, load_graph
from teleownermap.schema import connect

SNAP = dt.date(2026, 10, 1)


@pytest.fixture
def con():
    con = connect()
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('s', 't', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('r', 's', 'x', NULL, 't')")
    for eid, etype in (("frn:X", "company"), ("frn:P", "person"), ("lei:B", "company"),
                       ("lei:PARENT", "company"), ("frn:Q", "person")):  # fmt: skip
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, ?)", [eid, etype])

    def rel(rid, owner, owned, lo, hi, graph="equity", end=None, status="stated"):
        con.execute(
            "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
            "interest_type, graph, share_min, share_max, end_date, end_precision, basis, "
            "assertion_status, record_id) VALUES (?, ?, ?, 'x', ?, ?, ?, ?, ?, 'documented', "
            "?, 'r')",
            [rid, owner, owned, graph, lo, hi, end, "year" if end else None, status],
        )

    rel("fcc602", "frn:P", "frn:X", 0.6, 0.6)
    rel("old", "frn:Q", "frn:X", 0.4, 0.4, end=dt.date(2019, 1, 1))  # ended before snapshot
    rel("gleif_ctrl", "lei:PARENT", "lei:B", None, None, graph="control")
    rel("gleif_eq", "lei:PARENT", "lei:B", 0.3, 0.3)
    con.execute("INSERT INTO match_links VALUES ('m1', 'frn:X', 'lei:B', 'v', 0.95, 1)")
    return con


def review(con, status, when="2026-11-01"):
    con.execute("INSERT INTO reviews VALUES (?, 'match', 'm1', ?, NULL, ?)",
                [f"rv{status}{when}", status, when])  # fmt: skip


def test_documented_view_ignores_unverified_match(con):
    g = load_graph(con, "frn:X", SNAP, "documented")
    assert {s.owner for s in g.stakes} == {"frn:P"} and not g.aliases


def test_unverified_view_pools_matched_owners_as_one_node(con):
    g = load_graph(con, "frn:X", SNAP, "unverified")
    owners = {(s.owner, s.owned, s.graph) for s in g.stakes}
    assert owners == {("frn:P", "frn:X", "equity"), ("lei:PARENT", "frn:X", "control"),
                      ("lei:PARENT", "frn:X", "equity")}  # fmt: skip
    pooled = [s for s in g.stakes if s.owner == "lei:PARENT"]
    assert all(UNVERIFIED_LABEL in s.notes[0] for s in pooled)
    res = analyze_entity(con, "frn:X", SNAP)
    # PARENT is a company with no recorded owners, so its 30% reaches its unknown owner.
    assert "unknown:lei:PARENT" not in res["documented"].ownership.probabilities
    lo, hi = res["unverified"].ownership.probabilities["unknown:lei:PARENT"]
    assert lo == pytest.approx(0.3) and hi == pytest.approx(0.3)
    assert res["unverified"].control == {"lei:PARENT": 1}


def test_rejected_match_is_left_out_and_confirmed_counts_in_both(con):
    review(con, "rejected")
    assert not load_graph(con, "frn:X", SNAP, "unverified").aliases
    review(con, "confirmed", "2026-11-02")  # the latest review wins
    for view in ("documented", "unverified"):
        g = load_graph(con, "frn:X", SNAP, view)
        assert [a.confirmed for a in g.aliases] == [True]


def test_disagreeing_statements_become_a_range(con):
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, share_min, share_max, basis, assertion_status, record_id) "
        "VALUES ('gleif_p', 'frn:P', 'lei:B', 'x', 'equity', 0.5, 0.5, 'documented', "
        "'stated', 'r')"
    )
    res = analyze_entity(con, "frn:X", SNAP)["unverified"].ownership
    lo, hi = res.probabilities["frn:P"]
    assert lo == pytest.approx(0.5) and hi == pytest.approx(0.6)
    assert any("disagree" in d for d in res.discrepancies)


def test_links_ended_before_snapshot_are_skipped(con):
    g = load_graph(con, "frn:X", SNAP)
    assert "frn:Q" not in {s.owner for s in g.stakes}
    g = load_graph(con, "frn:X", dt.date(2018, 6, 1))
    assert "frn:Q" in {s.owner for s in g.stakes}


def test_match_timing_against_auction_group(con):
    from teleownermap.metrics.from_db import group_by_license, match_timing

    con.execute("INSERT INTO entities (entity_id, entity_type) SELECT 'frn:G' || i, 'company' "
                "FROM range(5) t(i)")  # fmt: skip
    members = ["frn:X", "lei:B"] + [f"frn:G{i}" for i in range(5)]
    for i, e in enumerate(members):
        con.execute(
            "INSERT INTO licenses (license_id, auction_id, record_id) VALUES (?, '97', 'r')",
            [f"L{i}"],
        )
        con.execute(
            "INSERT INTO relationships (rel_id, interested_party_id, subject_license_id, "
            "interest_type, graph, basis, assertion_status, record_id) VALUES "
            "(?, ?, ?, 'license_holder', 'none', 'documented', 'stated', 'r')",
            [f"h{i}", e, f"L{i}"],
        )
        # X and B file one day apart; the rest are spread a month apart.
        day = dt.date(2014, 10, 1) + dt.timedelta(days=1 if e == "lei:B" else 30 * i)
        con.execute("INSERT INTO events VALUES (?, ?, NULL, 'form_175_filing', ?, 'day', 'r')",
                    [f"ev{i}", e, day])  # fmt: skip
    group = group_by_license(con, auction="97")
    assert group == sorted(members)
    res = match_timing(con, "m1", group)
    assert res.days == 1 and res.percentile == 0 and res.small_group
    assert res.entities == 7 and res.comparisons == 20


def _named(con, rid, owner, owned, hi, itype="named_indirect_holder", filed=None):
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, share_min, share_max, filing_date, basis, assertion_status, "
        "record_id) VALUES (?, ?, ?, ?, 'none', 0.0, ?, ?, 'documented', 'stated', 'r')",
        [rid, owner, owned, itype, hi, filed],
    )


def test_named_upstream_view_adds_modeled_links_with_zero_lower_bound(con):
    from teleownermap.metrics.from_db import NAMED_LABEL

    for eid in ("frn:TOP", "frn:GRAND", "frn:LATE"):
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')", [eid])
    _named(con, "ind", "frn:TOP", "frn:X", 1.0)
    _named(con, "hold", "frn:GRAND", "frn:TOP", 0.5, itype="named_holding")  # walked further
    _named(con, "dup", "frn:P", "frn:X", 1.0)  # P already holds 60% directly: not widened
    _named(con, "late", "frn:LATE", "frn:X", 1.0, filed=dt.date(2027, 1, 1))
    assert {s.owner for s in load_graph(con, "frn:X", SNAP, "documented").stakes} == {"frn:P"}
    g = load_graph(con, "frn:X", SNAP, "named_upstream")
    named = {(s.owner, s.owned): (s.lo, s.hi) for s in g.stakes if s.rel_ids[0] != "fcc602"}
    assert named == {("frn:TOP", "frn:X"): (0.0, 1.0), ("frn:GRAND", "frn:TOP"): (0.0, 0.5)}
    assert all(NAMED_LABEL in s.notes[0] for s in g.stakes if s.rel_ids[0] != "fcc602")
    assert not g.aliases  # unverified matches stay out of this view
    res = analyze_entity(con, "frn:X", SNAP)
    doc, mod = res["documented"].ownership, res["named_upstream"].ownership
    # Low end: named links at 0, so the documented result.
    assert mod.probabilities["frn:P"][1] == pytest.approx(doc.probabilities["frn:P"][1])
    # High end: X's owners sum to 160% and are scaled down together (P to 60/160).
    assert mod.probabilities["frn:P"][0] == pytest.approx(0.6 / 1.6)
    assert "frn:X" in mod.overallocated
    lo, hi = mod.probabilities["unknown:frn:TOP"]
    assert lo == pytest.approx(0.0) and hi == pytest.approx(1.0 / 1.6)


def _cp_db():
    """Filer X has a current (C) and a proposed (P) Form 602; filer Y has only a P filing."""
    import json

    con = connect()
    con.execute(
        "INSERT INTO sources (source_id, source_type, title, retrieved_at, sha256, "
        "snapshot_label) VALUES ('own', 'fcc_uls_bulk', 'owner.zip', now(), 'x', '2026-10-25')"
    )
    for eid in ("frn:X", "frn:Y", "frn:P", "frn:Z", "frn:W"):
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')", [eid])
    filings = (("O1", "1", "C", "frn:X"), ("O2", "2", "P", "frn:X"), ("O3", "3", "P", "frn:Y"))
    for rid, usi, ft, filer in filings:
        raw = {"record_type": "O", "unique_system_identifier": usi, "filing_type": ft,
               "form_num": "602"}  # fmt: skip
        con.execute("INSERT INTO records VALUES (?, 'own', 'x', ?, 't')", [rid, json.dumps(raw)])
        con.execute("INSERT INTO entity_records VALUES (?, ?)", [filer, rid])
        counsel = f"{rid}/counsel"  # the filing's counsel is not its filer
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')",
                    [counsel])  # fmt: skip
        con.execute("INSERT INTO entity_records VALUES (?, ?)", [counsel, rid])
    for rel_id, usi, ft, owner, owned in (("c_rel", "1", "C", "frn:P", "frn:X"),
                                          ("p_rel", "2", "P", "frn:Z", "frn:X"),
                                          ("p_only", "3", "P", "frn:W", "frn:Y")):  # fmt: skip
        raw = {"record_type": "D", "unique_system_identifier": usi}
        con.execute("INSERT INTO records VALUES (?, 'own', 'x', ?, 't')",
                    [f"D{rel_id}", json.dumps(raw)])  # fmt: skip
        con.execute(
            "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
            "interest_type, graph, share_min, share_max, basis, assertion_status, labels, "
            "record_id) VALUES (?, ?, ?, 'shareholding', 'equity', 1.0, 1.0, 'documented', "
            "'stated', ?, ?)",
            [rel_id, owner, owned, ["form_602", f"filing_type:{ft}"], f"D{rel_id}"],
        )
    return con


def test_cp_rule_drops_proposed_links_when_a_current_filing_exists():
    from teleownermap.metrics.from_db import PROPOSED_LABEL, filing_rule

    con = _cp_db()
    rule = filing_rule(con)
    assert rule.dropped == {"p_rel"} and rule.proposed == {"p_only"}
    assert rule.both_filers == {"frn:X"} and rule.p_only_filers == {"frn:Y"}
    for view in ("documented", "named_upstream"):
        assert {s.owner for s in load_graph(con, "frn:X", SNAP, view).stakes} == {"frn:P"}
    [stake] = load_graph(con, "frn:Y", SNAP).stakes
    assert stake.owner == "frn:W" and any(PROPOSED_LABEL in n for n in stake.notes)


def test_cp_rule_is_empty_without_an_ownership_snapshot(con):
    from teleownermap.metrics.from_db import filing_rule

    rule = filing_rule(con)
    assert not rule.dropped and not rule.proposed and not rule.p_only_filers


def _stake(owner, owned, hi, named=True, graph="equity"):
    from teleownermap.metrics.from_db import NAMED_LABEL
    from teleownermap.metrics.ownership import Stake

    notes = (f"r: {NAMED_LABEL}",) if named else ()
    return Stake(owner, owned, 0.0, hi, graph=graph, rel_ids=(f"{owner}>{owned}",), notes=notes)


def test_repeated_named_stake_counted_once():
    """NTT DoCoMo and its parent NTT are both named at <=16% on the licensee's filing for one
    stake; the ministry above NTT must not get 32%."""
    from teleownermap.metrics.from_db import drop_repeated_named
    from teleownermap.metrics.ownership import analyze_range

    stakes = [
        _stake("frn:P", "frn:L", 0.84, named=False),
        _stake("docomo", "frn:L", 0.16),
        _stake("ntt", "frn:L", 0.16),
        _stake("ntt", "docomo", 1.0),
        _stake("mof", "ntt", 0.4, named=False),
    ]
    types = {"frn:L": "company", "docomo": "company", "ntt": "company", "mof": "government",
             "frn:P": "person"}  # fmt: skip
    before = analyze_range(stakes, "frn:L", types).probabilities["mof"][1]
    notes: list[str] = []
    kept = drop_repeated_named(stakes, notes)
    assert {(s.owner, s.owned) for s in kept} == {
        ("frn:P", "frn:L"),
        ("docomo", "frn:L"),
        ("ntt", "docomo"),
        ("mof", "ntt"),
    }
    after = analyze_range(kept, "frn:L", types).probabilities["mof"][1]
    assert after < before and after == pytest.approx(0.16 * 0.4)
    assert any("named link dropped" in n for n in notes)


def test_repeated_named_stake_kept_when_dropping_would_undercount():
    """NTT is named at 40% but the route through DoCoMo carries at most 16%: keep it."""
    from teleownermap.metrics.from_db import drop_repeated_named

    stakes = [_stake("docomo", "frn:L", 0.16), _stake("ntt", "frn:L", 0.4),
              _stake("ntt", "docomo", 1.0)]  # fmt: skip
    notes: list[str] = []
    assert drop_repeated_named(stakes, notes) == stakes
    assert any("would undercount" in n for n in notes)


def test_documented_links_and_unrelated_named_links_are_never_dropped():
    from teleownermap.metrics.from_db import drop_repeated_named

    stakes = [
        _stake("a", "frn:L", 0.5, named=False),
        _stake("b", "frn:L", 0.5, named=False),
        _stake("a", "b", 1.0, named=False),  # documented repeat stays (not modeled)
        _stake("c", "frn:L", 0.2),  # named, no other route
        _stake("c", "frn:L", None, graph="control"),
    ]
    notes: list[str] = []
    assert drop_repeated_named(stakes, notes) == stakes and not notes


def test_named_links_through_a_loop_do_not_crash():
    from teleownermap.metrics.from_db import drop_repeated_named

    stakes = [_stake("x", "y", 0.5), _stake("y", "x", 0.5), _stake("x", "frn:L", 0.3),
              _stake("y", "frn:L", 0.3)]  # fmt: skip
    drop_repeated_named(stakes, [])


def test_closed_loop_in_listed_view_gives_no_ownership():
    # Y owns all of X, B owns all of Y, and an unverified match pools B into X: in the
    # unverified view ownership only circles. Listed views report it (ownership None);
    # unlisted views still raise (merge round, 2026-12-04).
    from teleownermap.metrics.ownership import ClosedOwnershipLoopError

    con = connect()
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('s', 't', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('r', 's', 'x', NULL, 't')")
    for eid in ("frn:X", "frn:Y", "frn:B"):
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, 'company')", [eid])
    for rid, owner, owned in (("e1", "frn:Y", "frn:X"), ("e2", "frn:B", "frn:Y")):
        con.execute(
            "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
            "interest_type, graph, share_min, share_max, basis, assertion_status, record_id) "
            "VALUES (?, ?, ?, 'x', 'equity', 1.0, 1.0, 'documented', 'stated', 'r')",
            [rid, owner, owned],
        )
    con.execute("INSERT INTO match_links VALUES ('m1', 'frn:X', 'frn:B', 'v', 0.99, 1)")
    with pytest.raises(ClosedOwnershipLoopError):
        analyze_entity(con, "frn:X", SNAP)
    res = analyze_entity(con, "frn:X", SNAP, loop_views=("unverified",))
    assert res["unverified"].ownership is None
    assert [a.record for a in res["unverified"].graph.aliases] == ["frn:B"]
    assert res["documented"].ownership.probabilities  # other views computed as usual

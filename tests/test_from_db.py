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

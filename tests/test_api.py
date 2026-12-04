"""Library API search and describe, on a small in-memory database."""

import pytest

from teleownermap import api
from teleownermap.schema import connect


@pytest.fixture
def con():
    return build(connect())


def build(con):
    con.execute("INSERT INTO sources (source_id, source_type, retrieved_at, sha256) "
                "VALUES ('s', 't', now(), 'x')")  # fmt: skip
    con.execute("INSERT INTO records VALUES ('r', 's', 'x', NULL, 't')")
    ents = [
        ("frn:0000000001", "company"),
        ("frn:0000000002", "company"),
        ("frn:0000000003", "person"),
        ("lei:5493001KJTIIGC8Y1R12", "company"),
        ("s:EN.dat:1", "person"),  # named only in a filing record
        ("s:EN.dat:2", "person"),  # same name, another filing record
        ("s:EN.dat:3", "company"),
    ]
    for eid, etype in ents:
        con.execute("INSERT INTO entities (entity_id, entity_type) VALUES (?, ?)", [eid, etype])
    n = 0

    def attr(eid, name, value, sensitive=False, h=None):
        nonlocal n
        n += 1
        con.execute(
            "INSERT INTO attributes (attribute_id, entity_id, name, value, is_sensitive, "
            "hmac_full, record_id) VALUES (?, ?, ?, ?, ?, ?, 'r')",
            [f"a{n}", eid, name, value, sensitive, h],
        )

    attr("frn:0000000001", "name", "Northstar Wireless, L.L.C.")
    attr("frn:0000000001", "address_state", "CO")
    attr("frn:0000000002", "name", "Northstar Wireless Holdings LLC")
    attr("frn:0000000002", "name", "AT&T Mobility Puerto Rico Inc.")
    attr("frn:0000000003", "name", "Muleta, John")
    attr("frn:0000000003", "address_state", "VA")
    attr("frn:0000000003", "address", None, sensitive=True, h="SECRETHASH")
    attr("frn:0000000003", "phone", None, sensitive=True, h="PHONEHASH")
    attr("lei:5493001KJTIIGC8Y1R12", "name", "Northstar Wireless LLC")
    attr("s:EN.dat:1", "name", "Doe, Jane")
    attr("s:EN.dat:2", "name", "DOE, JANE")
    attr("s:EN.dat:3", "name", "Northstar Wireless")
    con.execute(
        "INSERT INTO identifiers VALUES ('frn:0000000001', 'FRN', '0000000001', 'r', FALSE)"
    )
    con.execute(
        "INSERT INTO identifiers VALUES ('frn:0000000001', 'RMD', 'RMD0000042', 'r', FALSE)"
    )
    con.execute("INSERT INTO identifiers VALUES "
                "('lei:5493001KJTIIGC8Y1R12', 'LEI', '5493001KJTIIGC8Y1R12', 'r', FALSE)")  # fmt: skip  # noqa: E501
    con.execute("INSERT INTO licenses (license_id, call_sign, radio_service, status, record_id) "
                "VALUES ('L1', 'WQXX123', 'AW', 'A', 'r')")  # fmt: skip
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_license_id, "
        "interest_type, graph, basis, assertion_status, record_id) "
        "VALUES ('lh', 'frn:0000000001', 'L1', 'license_holder', 'none', 'documented', "
        "'stated', 'r')"
    )
    con.execute(
        "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
        "interest_type, graph, title_as_written, share_min, share_max, basis, assertion_status, "
        "record_id) VALUES ('own', 'frn:0000000003', 'frn:0000000001', 'shareholding', 'equity', "
        "NULL, 0.15, 0.15, 'documented', 'stated', 'r'), "
        "('dir', 'frn:0000000003', 'frn:0000000001', 'board_seat', 'control', 'Director', "
        "NULL, NULL, 'documented', 'stated', 'r')"
    )
    con.execute("INSERT INTO match_links VALUES "
                "('m1', 'frn:0000000001', 'lei:5493001KJTIIGC8Y1R12', 'v', 0.95, 1)")  # fmt: skip
    return con


def test_name_search_needs_every_word_and_ranks_exact_first(con):
    hits = api.find_entity(con, "northstar wireless")
    ids = [h.entity_ids[0] for h in hits]
    # exact cleaned name ("NORTHSTAR WIRELESS") ranks first; punctuation doesn't matter
    assert ids[0] == "s:EN.dat:3"
    assert set(ids) == {
        "s:EN.dat:3",
        "frn:0000000001",
        "frn:0000000002",
        "lei:5493001KJTIIGC8Y1R12",
    }
    assert api.find_entity(con, "northstar mobility") == []


def test_punctuation_and_ampersands_clean_like_matching(con):
    hits = api.find_entity(con, "AT&T mobility")
    assert [h.entity_ids for h in hits] == [["frn:0000000002"]]
    assert hits[0].matched_name == "AT&T Mobility Puerto Rico Inc."


def test_hits_are_labeled_by_kind(con):
    kinds = {h.entity_ids[0]: h.kind for h in api.find_entity(con, "northstar")}
    assert kinds["frn:0000000001"] == "FRN holder, RMD provider"
    assert kinds["frn:0000000002"] == "FRN holder"
    assert kinds["lei:5493001KJTIIGC8Y1R12"] == "GLEIF company"
    assert kinds["s:EN.dat:3"].startswith("named in a filing record")


def test_identifier_lookup(con):
    assert api.find_entity(con, "1")[0].entity_ids == ["frn:0000000001"]  # zero-padded
    assert api.find_entity(con, "FRN 0000000001")[0].entity_ids == ["frn:0000000001"]
    assert api.find_entity(con, "rmd0000042")[0].entity_ids == ["frn:0000000001"]
    lei = api.find_entity(con, "5493001KJTIIGC8Y1R12")[0]
    assert lei.entity_ids == ["lei:5493001KJTIIGC8Y1R12"]
    assert api.find_entity(con, "9999999999") == []


def test_people_only_in_person_search(con):
    assert api.find_entity(con, "muleta") == []
    (hit,) = api.find_person(con, "John Muleta")  # word order doesn't matter
    assert hit.entity_ids == ["frn:0000000003"]
    assert "address_state: VA" in hit.summary
    assert any("holds shareholding: Northstar Wireless, L.L.C. 15%" in s for s in hit.summary)


def test_filing_record_people_with_one_name_are_grouped_not_merged(con):
    (hit,) = api.find_person(con, "jane doe")
    assert hit.entity_ids == ["s:EN.dat:1", "s:EN.dat:2"]
    assert "same name only" in hit.note


def test_no_hash_or_contact_value_is_ever_returned(con):
    text = str(api.describe(con, "frn:0000000003")) + "".join(
        str(h) for h in api.find_person(con, "muleta")
    )
    assert "SECRETHASH" not in text and "PHONEHASH" not in text
    d = api.describe(con, "frn:0000000003")
    assert set(d.location) == {"address_state"}


def test_describe_shows_licenses_roles_and_unverified_candidate(con):
    d = api.describe(con, "frn:0000000001")
    assert d.license_count == 1 and d.licenses[0][0] == "WQXX123"
    held_by = {(r.role, r.share, r.title) for r in d.roles if r.direction == "held by"}
    assert held_by == {("shareholding", "15%", None), ("board_seat", None, "Director")}
    (c,) = d.candidates
    assert c.other_id == "lei:5493001KJTIIGC8Y1R12"
    assert c.label.startswith(api.UNVERIFIED_LABEL)


def test_rejected_candidate_is_labeled(con):
    con.execute("INSERT INTO reviews VALUES ('rv', 'match', 'm1', 'rejected', NULL, now())")
    assert api.describe(con, "frn:0000000001").candidates[0].label == "rejected by user"


def test_describe_unknown_entity(con):
    with pytest.raises(KeyError):
        api.describe(con, "frn:nope")


def test_command_line(tmp_path, capsys):
    db = tmp_path / "t.duckdb"
    build(connect(db)).close()
    api.main(["--db", str(db), "find", "northstar", "wireless", "--limit", "2"])
    out = capsys.readouterr().out
    assert out.startswith("Northstar Wireless  [company;")
    api.main(["--db", str(db), "person", "jane", "doe"])
    assert "same name only" in capsys.readouterr().out
    api.main(["--db", str(db), "describe", "frn:0000000001"])
    assert "licenses held: 1" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        api.main(["--db", str(db), "describe", "frn:nope"])


def test_ownership_names_owners_and_controllers_in_every_view(con):
    own = api.ownership(con, "frn:0000000001", "2026-10-25")
    assert own.name == "Northstar Wireless, L.L.C."
    assert set(own.views) == {"documented", "unverified", "named_upstream"}
    doc = own.views["documented"]
    by_kind = {o.kind: o for o in doc.owners}
    assert by_kind["named"].name == "Muleta, John" and by_kind["named"].share == (0.15, 0.15)
    assert by_kind["unknown"].name == "Unknown owners of Northstar Wireless, L.L.C."
    assert doc.unknown_share == (0.85, 0.85)
    assert [c.name for c in doc.controllers] == ["Muleta, John"]
    assert doc.raw is not None and doc.matches_used == []
    # the rank-1 match at 0.95 is pooled only in the unverified view, and labeled so
    assert any("unverified" in m for m in own.views["unverified"].matches_used)
    text = str(own)
    assert "[documented]" in text and "15.0%" in text and "SECRETHASH" not in text


def test_ownership_unknown_entity(con):
    with pytest.raises(KeyError):
        api.ownership(con, "frn:9999999999", "2026-10-25")


def test_undated_names_shown_by_most_records_and_dated_newest_wins(con):
    def add(eid, value, n, valid_from=None):
        for i in range(n):
            con.execute(
                "INSERT INTO attributes (attribute_id, entity_id, name, value, is_sensitive, "
                "valid_from, record_id) VALUES (?, ?, 'name', ?, FALSE, ?, 'r')",
                [f"x{eid}{value}{i}", eid, value, valid_from],
            )

    # frn 2 already has two undated names on one record each; one more record decides it
    add("frn:0000000002", "Northstar Wireless Holdings LLC", 2)
    assert api._display_name(con, "frn:0000000002") == "Northstar Wireless Holdings LLC"
    assert api.describe(con, "frn:0000000002").names[0] == "Northstar Wireless Holdings LLC"
    assert api._names(con, ["frn:0000000002"])["frn:0000000002"] == (
        "Northstar Wireless Holdings LLC"
    )
    add("frn:0000000002", "Zeta Renamed LLC", 1, "2020-01-01")  # a dated name beats counts
    assert api._display_name(con, "frn:0000000002") == "Zeta Renamed LLC"
    assert api._names(con, ["frn:0000000002"])["frn:0000000002"] == "Zeta Renamed LLC"

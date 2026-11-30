"""Tests for the planted-structure test."""

import duckdb
import pytest

from teleownermap import planted as pl
from teleownermap.metrics.from_db import VIEWS, FilingRule
from teleownermap.schema import connect


def marked():
    con = connect()
    con.execute(pl.MARKER_DDL)
    con.execute("INSERT INTO planted_marker VALUES ('x', now(), 'test')")
    return con


def test_generate_is_deterministic_prefixed_and_balanced():
    plants = pl.generate()
    assert [p.plant_id for p in plants] == [p.plant_id for p in pl.generate()]
    assert [p.relationships for p in plants] == [p.relationships for p in pl.generate()]
    assert {p.pattern for p in plants} == {"shell", "nominee", "gleif"}
    assert all(sum(p.pattern == k for p in plants) == 10 for k in ("shell", "nominee", "gleif"))
    ids = [e[0] for p in plants for e in p.entities] + [r["rel_id"] for p in plants
                                                         for r in p.relationships]  # fmt: skip
    assert all(i.startswith(pl.PREFIX) for i in ids) and len(ids) == len(set(ids))
    hops = sorted(sum(r["graph"] == "equity" for r in p.relationships) for p in plants
                  if p.variant == "documented chain")  # fmt: skip
    assert hops[0] == 2 and hops[-1] == 5


def test_plant_refuses_unmarked_database_and_main_path():
    with pytest.raises(SystemExit, match="planted_marker"):
        pl.plant(connect(), pl.generate(), ":memory:")
    with pytest.raises(SystemExit, match="main database"):
        pl.check_copy(marked(), pl.MAIN_DB)


def test_every_plant_matches_its_design():
    con = marked()
    plants = pl.generate()
    pl.plant(con, plants, ":memory:")
    scores = pl.score(con, plants, rule=FilingRule())
    assert [s.plant.plant_id for s in scores if s.found != s.plant.expected] == []
    gleif = next(s for s in scores if s.plant.variant == "match unverified")
    assert gleif.found == {"documented": False, "unverified": True, "named_upstream": False}
    assert "0 with" not in pl.report(scores) and "| **all** | | 30 |" in pl.report(scores)


def test_replanting_replaces_and_removal_leaves_nothing():
    con = marked()
    pl.plant(con, pl.generate(), ":memory:")
    pl.plant(con, pl.generate(), ":memory:")
    assert con.execute("SELECT count(*) FROM entities WHERE entity_id LIKE 'planted:%'").fetchone()[
        0
    ] == sum(len(p.entities) for p in pl.generate())
    pl.remove_plants(con)
    for table, col in (("entities", "entity_id"), ("relationships", "rel_id"),
                       ("match_links", "match_id"), ("reviews", "target_id")):  # fmt: skip
        assert (
            con.execute(f"SELECT count(*) FROM {table} WHERE {col} LIKE 'planted:%'").fetchone()[0]
            == 0
        )


def test_unplanted_licensee_scores_not_found(tmp_path):
    con = marked()
    p = pl.generate()[0]
    con.execute("INSERT INTO entities VALUES (?, 'company', NULL, NULL)", [p.licensee])
    [s] = pl.score(con, [p], rule=FilingRule())
    assert s.found == dict.fromkeys(VIEWS, False)


def test_make_copy_marks_copy(tmp_path):
    src = tmp_path / "main.duckdb"
    duckdb.connect(str(src)).close()
    dst = pl.make_copy(src, tmp_path / "copy" / "c.duckdb")
    con = duckdb.connect(str(dst))
    assert con.execute("SELECT count(*) FROM planted_marker").fetchone()[0] == 1


def test_nominee_mix_and_contact_evidence_come_from_the_real_builder():
    con = marked()
    plants = pl.generate()
    nominees = [p for p in plants if p.pattern == "nominee"]
    kinds = [p.variant.split(",")[0] for p in nominees]
    assert kinds.count("stated") == 5 and kinds.count("clue-only") == 3
    assert kinds.count("secret") == 2
    clue = [p for p in nominees if p.variant.startswith("clue-only")]
    assert all(a["value"] is None and a["is_sensitive"] for p in clue for a in p.attributes)
    pl.plant(con, plants, ":memory:")
    # Rows come from teleownermap.matching.shared.build, not inserted by hand.
    assert con.execute("SELECT count(*) FROM shared_contacts").fetchone()[0] == 3
    scores = {s.plant.plant_id: s for s in pl.score(con, plants, rule=FilingRule())}
    for p in nominees:
        s = scores[p.plant_id]
        assert s.shared == p.expected_shared
        assert s.found == dict.fromkeys(VIEWS, p.variant.startswith("stated"))


def test_shared_build_default_still_only_frn_entities():
    from teleownermap.matching import shared

    con = marked()
    pl.plant(con, pl.generate(), ":memory:")
    shared.build(con)
    assert con.execute("SELECT count(*) FROM shared_contacts").fetchone()[0] == 0

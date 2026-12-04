"""Tests for the held-out case study (hand-built graphs and the tool-run checklist)."""

from teleownermap import case_study as cs
from teleownermap import ground_truth as gt
from teleownermap import paper_tables as pt
from teleownermap.metrics.ownership import Stake, analyze_range
from teleownermap.schema import connect


def held(name):
    c = next(c for c in gt.load_cases(cs.HELD_OUT) if c.case == name)
    return {
        (r.start, r.view): r for r in gt.analyze_case(c, gt.load_links(cs.HELD_OUT / f"{name}.csv"))
    }


def test_held_out_graphs_load_through_the_schema_and_stay_out_of_dev_cases():
    con = connect()
    cases = gt.load_cases(cs.HELD_OUT)
    assert [c.case for c in cases] == ["P1", "P2", "P10", "P11", "P12"]
    for c in cases:
        path = cs.HELD_OUT / f"{c.case}.csv"
        gt.load_into_duckdb(con, path, gt.load_links(path))
    assert not {c.case for c in gt.load_cases()} & {c.case for c in cases}


def test_p1_hidden_part_is_closer_control_not_equity():
    r = held("P1")
    start = "Advantage Spectrum, L.P."
    d, f = r[(start, "disclosed")], r[(start, "full")]
    assert d.ownership.probabilities == f.ownership.probabilities
    assert d.control["United States Cellular Corp."] == 2
    assert f.control["United States Cellular Corp."] == 1
    rows = pt.held_out_cases().rows
    assert "United States Cellular Corp. (2→1 hops)" in rows[1][-1]


def test_p10_controller_only_in_full_view_and_p11_gap_unchanged():
    p10 = held("P10")
    assert not p10[("Unitel LLC", "disclosed")].control
    assert p10[("Unitel LLC", "full")].control_without_equity == {"Uzbek government official": 2}
    p11 = held("P11")
    assert (p11[("OOO Coscom", "disclosed")].ownership.probabilities
            == p11[("OOO Coscom", "full")].ownership.probabilities)  # fmt: skip


def test_p12_nominee_reaches_hidden_owner_only_in_full_view():
    r = held("P12")
    assert "Government Official A" not in r[("Takilant Ltd", "disclosed")].ownership.probabilities
    assert "Government Official A" in r[("Takilant Ltd", "full")].ownership.probabilities


def test_checklist_logic():
    lic = cs.Licensee("P1", "L", "L", "V")
    stakes = [Stake("USC", "L", 0.9, 0.9), Stake("F", "L", 0.1, 0.1),
              Stake("V", "L", None, None, graph="control")]  # fmt: skip
    types = {"L": "company", "USC": "company", "F": "company", "V": "person"}

    class G:
        pass

    g = G()
    g.stakes, g.entity_types = stakes, types

    class R:
        graph = g
        ownership = analyze_range(stakes, "L", types)
        control = {"V": 1}

    cs.US_CELLULAR, cs.TDS = "USC", "TDS"
    try:
        c = cs.check(lic, "documented", R())
    finally:
        cs.US_CELLULAR, cs.TDS = "frn:0004372322", "frn:0004943528"
    assert c.us_cellular == 0.9 and c.tds == 0
    assert (c.a, c.b, c.d) == (True, True, True)


def test_report_without_database_has_hand_graphs_only():
    text = cs.report(None)
    assert text.startswith("# Held-out case results")
    assert "Tool run on the FCC data" not in text and "## P12" in text


def test_main_out_path(tmp_path, capsys):
    # M3: --out writes elsewhere and leaves results/case_study.md alone.
    before = cs.OUT.read_text()
    out = tmp_path / "merged_x" / "case_study.md"
    cs.main(["--no-db", "--out", str(out)])
    assert out.read_text().startswith("#")
    assert cs.OUT.read_text() == before
    assert str(out) in capsys.readouterr().out

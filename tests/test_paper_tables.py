"""Tests for the paper results tables."""

from teleownermap import paper_tables as pt

NEG = """# Negative controls

## Summary

| Control | FRN | Links walked | Parent reached | Parent named upstream | Reached (named-upstream view) | Over-allocated (documented) | Over-allocated (named-upstream) | Activity |
|---|---|---|---|---|---|---|---|---|
| 1 | 0000000001 | 0 | no | yes | yes | no | yes | active |
| 1 | 0000000002 | 2 | yes | no | yes | yes | yes | inactive |
| 2 | 0000000003 | 0 | no | no | no | no | no | inactive |

## Details
"""  # noqa: E501


def test_md_table_after_heading():
    text = "# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## Next\n\n| c |\n|---|\n| 3 |\n"
    assert pt.md_table(text) == (["a", "b"], [["1", "2"]])
    assert pt.md_table(text, "## Next") == (["c"], [["3"]])


def test_tex_escape_keeps_math_and_escapes_specials():
    assert pt.tex_escape("10% & a_b #1") == r"10\% \& a\_b \#1"
    assert pt.tex_escape("rank-1 at $\\geq$0.9") == "rank-1 at $\\geq$0.9"
    assert pt.tex_escape("0%–30%") == r"0\%--30\%"


def test_negative_controls_aggregates_per_control(tmp_path):
    controls = tmp_path / "controls.csv"
    controls.write_text("control_id,expected_top_parent\n1,Parent One\n2,Parent Two\n")
    t = pt.negative_controls(NEG, controls)
    assert t.rows[0] == ["1", "Parent One", "2 (1)", "1", "1", "2", "1 / 2"]
    assert t.rows[1] == ["2", "Parent Two", "1 (0)", "0", "0", "0", "0 / 0"]
    assert t.rows[-1] == ["", "All", "3 (1)", "1", "1", "2", "1 / 2"]


def test_dev_cases_compare_views():
    t = pt.dev_cases()
    views = [r[2] for r in t.rows]
    assert views[:2] == ["disclosed", "full"] and len(views) % 2 == 0
    # P3's full view adds the hidden controller the filings leave out.
    assert t.rows[1][-1] == "Donald R. DePriest"


def test_renderers_produce_both_formats():
    t = pt.Table("tab:x", "Cap 10%", ["A", "B", "C"], [["x_1", "2", "3"]], ["Note."], wide=True)
    md, tex = pt.to_md(t), pt.to_tex(t)
    assert "| x_1 | 2 | 3 |" in md
    assert r"\begin{table*}" in tex and r"x\_1 & 2 & 3 \\" in tex and r"Cap 10\%" in tex


def test_alarm_table_applies_labels(tmp_path):
    from teleownermap.known_parties import FIELDS, write_parties

    report = NEG.replace(
        "## Details\n",
        "## Details\n\n### Control 2 · FRN 0000000003\n"
        "- **documented**: 1 links walked\n  - Outside Co (`frn:9`): 40%\n"
        "  - Old Holder (`frn:7`): 20%\n",
    )
    controls = tmp_path / "controls.csv"
    controls.write_text("control_id,expected_top_parent\n1,Parent One\n2,Parent Two\n")
    parties = tmp_path / "parties.csv"
    row = dict.fromkeys(FIELDS, "")
    write_parties([{**row, "control_id": "2", "owner": "Outside Co", "owner_id": "frn:9",
                    "role": "actual_owner", "verified": "user"},
                   {**row, "control_id": "2", "owner": "Old Holder", "owner_id": "frn:7",
                    "role": "stale_filing", "verified": "user"},
                   {**row, "control_id": "2", "owner": "Gone Co", "owner_id": "frn:8",
                    "role": "family"}], parties)  # fmt: skip
    t = pt.alarms(report, None, controls, parties)
    doc = t.rows[0]
    assert doc[0] == "documented"
    assert doc[1:5] == ["2 (67%)", "1", "0", "1 (33%)"]  # recovered, alarm, correct-only, false
    assert doc[5:10] == ["1", "0", "0", "0", "0 (0%)"]  # stale cause; none without stale
    note = t.notes[0]
    assert "1 named-upstream" not in note and "2 (control, owner) pairs alarm" in note
    assert "Gone Co" not in note and "not yet checked" in note  # Gone Co: label unverified


NANP_MD = """## What the file holds

|  | Count |
|---|---|
| OCNs (one entity each) | 11 |
|   OCN companies (excluding the MULT placeholder) | 10 |

### Exact cleaned name (headline; unverified)

| Linked to | OCN companies | Assigned blocks |
|---|---|---|
| Any FCC, RMD or GLEIF entity | 8 (80.0%) | 90 (90.0%) |

## Precision of exact-name links (hand labels)

- Precision (unsure left out): 30/30 = 100% (95% CI 89%–100%)
"""
RMD_GROUP = """| Target | Any candidate kept | Rank-1 score ≥ 0.9 | Exact-name partner, any score: \
providers (pairs) | Exact name among kept candidates |
|---|---|---|---|---|
| FCC | 1 (1.0%) | 1 (1.0%) | 2 (2.0%) (3) | 1 (1.0%) |
| FCC or GLEIF | {c} | {r} | {e} | 1 (1.0%) |
"""
RMD_MD = (
    "## FRN not in the database before the RMD import: 105 providers (100 matched; 5 with "
    "no usable name)\n\n"
    + RMD_GROUP.format(c="9 (9.0%)", r="5 (5.0%)", e="20 (20.0%) (30)")
    + "\n## All RMD providers: 210 providers (200 matched; 5 with no usable name)\n\n"
    + RMD_GROUP.format(c="30 (15.0%)", r="12 (6.0%)", e="40 (20.0%) (70)")
    + "\n## Precision (hand labels)\n\n- Precision (unsure left out): 26/30 = 87% "
    "(95% CI 70%–95%)\n"
)


def test_staging_links_reads_both_reports():
    f = pt.staging_link_facts(NANP_MD, RMD_MD)
    assert f["nanp"]["linked"] == 8 and f["nanp"]["total"] == 10 and f["nanp"]["blocks"] == 0.9
    assert f["nanp"]["precision"] == {"k": 30, "n": 30, "p": 1.0, "lo": 0.89, "hi": 1.0}
    assert f["rmd"]["new"] == {"total": 105, "matched": 100, "rank1": (5, 0.05),
                               "exact": (20, 0.2)}  # fmt: skip
    assert f["rmd"]["all"]["rank1"] == (12, 0.06)
    t = pt.staging_links(NANP_MD, RMD_MD)
    assert [r[3] for r in t.rows] == ["30/30 = 100% (89%–100%), per OCN",
                                      "26/30 = 87% (70%–95%), all providers pooled",
                                      "not measured"]  # fmt: skip
    assert t.rows[1][2] == "5 of 100 new (5.0%); 12 of 200 all (6.0%)"


def test_nanp_blocks_from_report():
    text = (
        "## What the file holds\n\n|  | Count |\n|---|---|\n| Central office codes "
        "(NPA-NXX blocks of 10,000 numbers) | 205,414 |\n"
    )
    assert pt.nanp_blocks(text) == 205414


def test_report_path_falls_back_to_results(tmp_path):
    # M3: a variant folder's own report wins; a missing one comes from results/ and is listed.
    (tmp_path / "negative_controls.md").write_text("variant")
    assert pt.report_path("negative_controls.md", tmp_path) == tmp_path / "negative_controls.md"
    assert pt.report_path("planted.md", tmp_path) == pt.RESULTS / "planted.md"
    assert "negative_controls.md" not in pt.fallbacks(tmp_path)
    assert "planted.md" in pt.fallbacks(tmp_path)
    assert pt.fallbacks(pt.RESULTS) == []


def test_main_out_folder_lists_fallbacks(tmp_path):
    # --results/--out write elsewhere, name every report read from results/, and leave
    # results/paper_tables.* untouched. No database, so only the report-based tables.
    before = pt.OUT_MD.read_text()
    variant = tmp_path / "merged_x"
    variant.mkdir()
    (variant / "negative_controls.md").write_text((pt.RESULTS / "negative_controls.md").read_text())
    pt.main(
        ["--db", str(tmp_path / "none.duckdb"), "--results", str(variant), "--out", str(variant)]
    )
    md = (variant / "paper_tables.md").read_text()
    tex = (variant / "paper_tables.tex").read_text()
    for name in ("planted.md", "match_eval.md", "rmd_matching.md"):
        assert f"`{name}`" in md and f"`{name}`" in tex
    assert "`negative_controls.md`" not in md.split("\n\n")[2]
    assert pt.OUT_MD.read_text() == before


def test_match_table_marks_rescored_runs_indicative():
    table = ("| Run | P | L | S | E |\n|---|---|---|---|---|\n"
             "| org_fcc | 100% (92%–100%; 43 labeled) | 7,907 | 94% | ~1 |\n")  # fmt: skip
    plain = pt.match_accuracy(table)
    assert plain.caption.startswith("Entity-matching accuracy on 206") and len(plain.notes) == 1
    rescored = pt.match_accuracy(
        "Labels re-placed by this database's own scores: 202 labeled pairs still stored (6 in "
        "a different stratum than when drawn), 4 no longer stored and left out.\n\n" + table
    )
    assert "202 of the 206" in rescored.caption and "indicative" in rescored.caption
    assert "4 no longer stored" in rescored.notes[1]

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


def test_alarm_note_counts_only_owners_that_still_alarm(tmp_path):
    from teleownermap.known_parties import FIELDS, write_parties

    report = NEG.replace(
        "## Details\n",
        "## Details\n\n### Control 2 · FRN 0000000003\n"
        "- **documented**: 1 links walked\n  - Outside Co (`frn:9`): 40%\n",
    )
    controls = tmp_path / "controls.csv"
    controls.write_text("control_id,expected_top_parent\n1,Parent One\n2,Parent Two\n")
    parties = tmp_path / "parties.csv"
    row = dict.fromkeys(FIELDS, "")
    write_parties([{**row, "control_id": "2", "owner": "Outside Co", "owner_id": "frn:9",
                    "role": "actual_owner"},
                   {**row, "control_id": "2", "owner": "Gone Co", "owner_id": "frn:8",
                    "role": "family"}], parties)  # fmt: skip
    t = pt.alarms(report, None, controls, parties)
    assert t.rows[0][1:3] == ["1 of 3", "1"]
    note = t.notes[0]
    assert "Of the 1 (control, owner) pairs that alarm, 1 are labeled" in note
    assert "1 actual owner)" in note and "family" not in note
    assert "1 labeled earlier no longer alarm" in note

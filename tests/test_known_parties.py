"""Tests for labeling the owners that trigger negative-control alarms."""

import csv

from teleownermap import known_parties as kp

REPORT = """# Negative controls

## Summary

## Details

### Control 2 · FRN 0003290673
- Licensee: CELLCO PARTNERSHIP
- **documented**: 4 links walked
  - GTE Corporation (`frn:0003758224`): 32%
  - Verizon Communications Inc. (`frn:0000000001`): 60%
  - Small Holder LLC (`frn:0000000002`): 5%
- **unverified**: 28 links walked
  - Ignored Unverified Co (`frn:0000000003`): 90%
- **named_upstream**: 179 links walked
  - GTE Corporation (`frn:0003758224`): 2%–42%

### Control 2 · FRN 0003800307
- **documented**: 5 links walked
  - GTE Corporation (`frn:0003758224`): 32%
"""

PARENTS = {"2": "Verizon Communications Inc."}


def test_candidates_skip_parent_small_and_unverified_and_group_by_owner():
    [c] = kp.candidates(REPORT, PARENTS)
    assert (c.control_id, c.owner, c.owner_id) == ("2", "GTE Corporation", "frn:0003758224")
    assert [(s.frn, s.view, s.share) for s in c.sightings] == [
        ("0003290673", "documented", "32%"),
        ("0003290673", "named-upstream", "2%–42%"),
        ("0003800307", "documented", "32%"),
    ]


def setup(tmp_path):
    report, controls, frns, path = (tmp_path / n for n in ("r.md", "c.csv", "f.csv", "p.csv"))
    report.write_text(REPORT)
    controls.write_text(
        "control_id,expected_top_parent,source_url\n2,Verizon Communications Inc.,x\n"
    )
    frns.write_text("control_id,frn,licensee_names\n2,0003290673,CELLCO PARTNERSHIP\n")
    return report, controls, frns, path


def test_build_keeps_existing_answers(tmp_path):
    report, controls, frns, path = setup(tmp_path)
    assert kp.build(report, controls, path) == 1
    rows = kp.read_parties(path)
    rows[0]["role"] = "family"
    kp.write_parties(rows, path)
    assert kp.build(report, controls, path) == 0
    assert kp.read_parties(path)[0]["role"] == "family"


def test_walk_saves_role_source_and_note(tmp_path, capsys):
    report, controls, frns, path = setup(tmp_path)
    kp.build(report, controls, path)
    answers = iter(["x", "e", "Form 602 lists it as officer", "officer, not a holder"])
    kp.walk(None, path, report, controls, frns, ask=lambda _: next(answers))
    out = capsys.readouterr().out
    assert "THE QUESTION" in out and "Who is GTE Corporation in relation to Verizon" in out
    [row] = list(csv.DictReader(path.open()))
    assert row["role"] == "data_error" and row["note"] == "officer, not a holder"
    assert row["source"] == "Form 602 lists it as officer" and row["verified"].startswith("user ")

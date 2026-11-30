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


def test_check_confirms_or_rejects_drafted_labels(tmp_path, capsys):
    controls = tmp_path / "controls.csv"
    controls.write_text("control_id,expected_top_parent\n1,Parent Inc.\n")
    parties = tmp_path / "parties.csv"
    base = dict.fromkeys(kp.FIELDS, "")
    rows = [
        {**base, "control_id": "1", "owner": "Old Holder", "owner_id": "frn:1",
         "role": "stale_filing", "rule": "1", "source": "https://example.test/a",
         "quote": "closed in 2008", "drafted": "claude 2026-11-30"},
        {**base, "control_id": "1", "owner": "Mixed Up", "owner_id": "frn:2",
         "role": "data_error", "rule": "6", "source": "FCC record", "drafted": "claude 2026-11-30"},
        {**base, "control_id": "1", "owner": "Users Own", "owner_id": "frn:3",
         "role": "family", "verified": "user 2026-11-23"},
    ]  # fmt: skip
    kp.write_parties(rows, parties)
    answers = iter(["y", "n", "quote not on the page"])
    kp.check(parties, controls, ask=lambda _: next(answers))
    out = {r["owner"]: r for r in kp.read_parties(parties)}
    assert out["Old Holder"]["verified"].startswith("user ")
    assert out["Old Holder"]["role"] == "stale_filing"
    assert out["Mixed Up"]["role"] == "unresolved"
    assert "quote not on the page" in out["Mixed Up"]["note"]
    assert out["Users Own"]["role"] == "family"  # not drafted, never shown
    assert "Users Own" not in capsys.readouterr().out


def test_per_frn_parent_overrides_the_controls():
    # FRN 0003800307 now has a different expected parent whose name contains "GTE".
    [c] = kp.candidates(REPORT, PARENTS, {"0003800307": "GTE Corporation"})
    assert {s.frn for s in c.sightings} == {"0003290673"}


def test_load_uses_frn_parent_when_set(tmp_path):
    from teleownermap import negative_controls as nc

    controls = tmp_path / "c.csv"
    controls.write_text("control_id,expected_top_parent\n7,Frontier Communications\n")
    frns = tmp_path / "f.csv"
    frns.write_text(
        "control_id,frn,licensee_names,draft_include,expected_top_parent\n"
        "7,0000000001,A,yes,Verizon Communications Inc.\n7,0000000002,B,yes,\n"
    )
    got = {c.frn: c.expected_top_parent for c in nc.load({"yes"}, controls, frns)}
    assert got == {"0000000001": "Verizon Communications Inc.",
                   "0000000002": "Frontier Communications"}  # fmt: skip
    assert nc.frn_parents(frns) == {"0000000001": "Verizon Communications Inc."}

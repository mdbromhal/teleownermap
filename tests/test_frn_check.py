"""Tests for the negative-control FRN check walk."""

import csv

from teleownermap import frn_check

FIELDS = ["control_id", "frn", "licensee_names", "active_licenses", "all_licenses",
          "f602_equity_links_above", "f602_control_links_above", "last_filing", "selected_by",
          "draft_include", "draft_reason", "verified", "user_notes"]  # fmt: skip


def row(cid, frn, include, reason, verified=""):
    return dict(zip(FIELDS, [cid, frn, "X CORP | X Corp.", "0", "1", "0", "0", "", "X%",
                             include, reason, verified, ""], strict=True))  # fmt: skip


def setup(tmp_path, monkeypatch):
    frns, controls = tmp_path / "frns.csv", tmp_path / "controls.csv"
    rows = [
        row("1", "001", "check", frn_check.NO_ACTIVE),
        row("2", "002", "check", "belongs under control 1"),
        row("1", "003", "yes", "active"),
        row("1", "004", "check", frn_check.NO_ACTIVE),
        row("1", "005", "check", frn_check.NO_ACTIVE, verified="user 2026-11-20"),
    ]
    frn_check.save(frns, FIELDS, rows)
    with controls.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["control_id", "licensee", "expected_top_parent"])
        w.writeheader()
        w.writerows(
            [
                {"control_id": "1", "licensee": "X", "expected_top_parent": "X Inc."},
                {"control_id": "2", "licensee": "Y", "expected_top_parent": "Y Inc."},
            ]
        )
    monkeypatch.setattr(
        frn_check, "newest_form602_parties", lambda con, frns: {f: (None, []) for f in frns}
    )
    return frns, controls


def test_specific_rows_first_and_answers_saved(tmp_path, monkeypatch, capsys):
    frns, controls = setup(tmp_path, monkeypatch)
    # Order: 002 (specific), then 001, 004; 003 isn't "check", 005 is already verified.
    answers = iter(["m", "9", "m", "1", "n", "sold", "y"])
    frn_check.run(None, frns, controls, ask=lambda _: next(answers))
    out = capsys.readouterr().out
    assert out.index("FRN 002") < out.index("FRN 001") < out.index("FRN 004")
    assert "FRN 003" not in out and "FRN 005" not in out and "No control '9'" in out
    got = {r["frn"]: r for r in csv.DictReader(frns.open())}
    assert got["002"]["control_id"] == "1" and got["002"]["draft_include"] == "yes"
    assert "moved by user from control 2 to 1" in got["002"]["user_notes"]
    assert got["001"]["draft_include"] == "no" and got["001"]["user_notes"] == "sold"
    assert got["004"]["draft_include"] == "yes" and got["004"]["verified"].startswith("user ")
    assert got["003"]["verified"] == ""


def test_quit_keeps_earlier_answers(tmp_path, monkeypatch):
    frns, controls = setup(tmp_path, monkeypatch)
    answers = iter(["s", "y", "q"])
    frn_check.run(None, frns, controls, ask=lambda _: next(answers))
    got = {r["frn"]: r for r in csv.DictReader(frns.open())}
    assert got["002"]["verified"] == "" and got["001"]["draft_include"] == "yes"
    assert got["004"]["draft_include"] == "check"


def test_parent_named_matches_loosely_and_on_any_part():
    owners = [
        "AT&T INC.",
        "Apollo Investment Fund IV, L.P.",
        "SHENANDOAH TELECOMMUNICATIONS COMPANY",
    ]
    assert frn_check.parent_named("Leap / Cingular (AT&T)", owners) == ["AT&T INC."]
    assert frn_check.parent_named("Shenandoah Telecommunications Company", owners) == [
        "SHENANDOAH TELECOMMUNICATIONS COMPANY"
    ]
    assert frn_check.parent_named("Verizon Communications Inc.", owners) == []


def test_status_option_walks_unverified_drafted_yes_rows(tmp_path, monkeypatch, capsys):
    frns, controls = setup(tmp_path, monkeypatch)
    answers = iter(["n", "same name, different company"])
    frn_check.run(None, frns, controls, ask=lambda _: next(answers), status="yes")
    out = capsys.readouterr().out
    assert "FRN 003" in out and "FRN 001" not in out and "drafted as 'yes'" in out
    got = {r["frn"]: r for r in csv.DictReader(frns.open())}
    assert got["003"]["draft_include"] == "no" and got["003"]["verified"].startswith("user ")

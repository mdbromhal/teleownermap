"""User review of matches: append-only decisions, newest wins, export, and the views use them."""

import csv
import time

import pytest
from test_api import build

from teleownermap import api, review
from teleownermap.schema import connect


@pytest.fixture
def con():
    return build(connect())


def test_record_checks_status_and_match(con):
    with pytest.raises(ValueError):
        review.record(con, "m1", "maybe")
    with pytest.raises(KeyError):
        review.record(con, "nope", "confirmed")
    assert con.execute("SELECT count(*) FROM reviews").fetchone()[0] == 0


def test_append_only_newest_wins_and_labels_follow(con):
    review.record(con, "m1", "confirmed", "same LEI in exhibit")
    assert api.describe(con, "frn:0000000001").candidates[0].label == "confirmed by user"
    time.sleep(0.01)
    review.record(con, "m1", "rejected")
    assert api.describe(con, "frn:0000000001").candidates[0].label == "rejected by user"
    time.sleep(0.01)
    review.record(con, "m1", "unsure")
    assert api.describe(con, "frn:0000000001").candidates[0].label.startswith(api.UNVERIFIED_LABEL)
    assert [r.status for r in review.history(con)] == ["confirmed", "rejected", "unsure"]
    (cur,) = review.current(con)
    assert cur.status == "unsure" and cur.entity_b == "lei:5493001KJTIIGC8Y1R12"
    assert api.describe(con, "frn:0000000001").candidates[0].match_id == "m1"


def test_export_and_command_line(tmp_path, capsys):
    db = tmp_path / "t.duckdb"
    build(connect(db)).close()
    review.main(["--db", str(db), "confirm", "m1", "--note", "checked"])
    assert "Recorded confirmed for m1" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        review.main(["--db", str(db), "reject", "nope"])
    review.main(["--db", str(db), "list"])
    assert "confirmed" in capsys.readouterr().out
    out = tmp_path / "audit.csv"
    review.main(["--db", str(db), "export", str(out)])
    rows = list(csv.DictReader(out.open()))
    assert [r["status"] for r in rows] == ["confirmed"]
    assert rows[0]["match_id"] == "m1" and rows[0]["note"] == "checked"
    assert tuple(rows[0]) == review.EXPORT_COLUMNS

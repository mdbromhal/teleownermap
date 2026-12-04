"""Staging label evaluation: precision gate, unsure handling, Wilson intervals."""

import csv

import pytest

from teleownermap.matching.label import wilson
from teleownermap.matching.staging_eval import COLUMNS, evaluate, main, read, report


def _write(path, labels: dict[str, list[str]]):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for sample, labs in labels.items():
            for i, lab in enumerate(labs, 1):
                w.writerow({"sample": sample, "pair_id": f"{sample}-{i:02d}",
                            "left_id": "x", "right_id": "y", "right_source": "frn",
                            "score": "", "exact_name": "true", "label": lab})  # fmt: skip
    return path


def test_incomplete_sample_shows_progress_only(tmp_path, capsys):
    path = _write(tmp_path / "l.csv", {"nanp": ["same", "", "different"], "rmd": [""] * 2})
    main(["--labels", str(path)])
    out = capsys.readouterr().out
    assert "2/3 labeled" in out and "0/2 labeled" in out
    assert "Precision" not in out and "%" not in out


def test_complete_sample_excludes_unsure_and_gives_worst_case(tmp_path):
    labs = ["same"] * 26 + ["different"] * 2 + ["unsure"] * 2
    text = report(evaluate(read(_write(tmp_path / "l.csv", {"nanp": labs, "rmd": [""]}))))
    lo, hi = wilson(26, 28)
    assert f"Precision (unsure left out): 26/28 = 93% (95% CI {lo:.0%}–{hi:.0%})" in text
    assert "Worst case (unsure counted as different): 26/30 = 87%" in text
    assert "per-OCN precision" in text  # NANP sampling note
    assert text.index("NANP") < text.index("RMD")
    assert "0/1 labeled" in text  # rmd still hidden


def test_all_unsure_sample_does_not_crash(tmp_path):
    text = report(evaluate(read(_write(tmp_path / "l.csv", {"rmd": ["unsure"] * 3}))))
    assert "Precision (unsure left out): — (no rows)" in text
    assert "0/3 = 0%" in text


@pytest.mark.parametrize("bad", ["yes", "Same"])
def test_unknown_label_is_rejected(tmp_path, bad):
    with pytest.raises(SystemExit, match="unknown label"):
        read(_write(tmp_path / "l.csv", {"nanp": [bad]}))


def test_duplicate_pair_and_bad_header_are_rejected(tmp_path):
    path = _write(tmp_path / "l.csv", {"nanp": ["same"]})
    path.write_text(path.read_text() + path.read_text().splitlines()[1] + "\n")
    with pytest.raises(SystemExit, match="duplicate"):
        read(path)
    path.write_text("sample,pair_id\nnanp,1\n")
    with pytest.raises(SystemExit, match="header"):
        read(path)

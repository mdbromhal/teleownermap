"""The results-figure parsers read the current results/ files correctly."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_result_figures.py"
spec = importlib.util.spec_from_file_location("make_result_figures", SCRIPT)
mrf = importlib.util.module_from_spec(spec)
sys.modules["make_result_figures"] = mrf
spec.loader.exec_module(mrf)


def test_pct_range():
    assert mrf.pct_range("15.0%") == (0.15, 0.15)
    assert mrf.pct_range("0.0%–30.0%") == (0.0, 0.3)
    with pytest.raises(ValueError):
        mrf.pct_range("n/a")


def test_dev_rows_collapse_and_hidden_controllers():
    rows = mrf.dev_rows(mrf.parse_dev_cases())
    labels = [r.label for r in rows]
    assert labels[0].startswith("P3") and labels[-1].startswith("P9")
    assert sum(lbl.startswith("P5") for lbl in labels) == 1  # five identical shells, one row
    by_case = {r.label.split()[0]: r for r in rows}
    assert by_case["P3"].hidden == ["Donald R. DePriest"]
    assert by_case["P4"].hidden == ["DISH Network Corp."]
    assert by_case["P9"].hidden == []
    for r in rows:  # lower bounds never exceed 100%
        assert sum(lo for lo, _ in r.mix.values()) <= 1.0 + 1e-9


def test_dev_rows_reject_differing_views():
    v = mrf.DevView("P0", "X", "disclosed", endpoints={"A": (1.0, 1.0)})
    w = mrf.DevView("P0", "X", "full", endpoints={"unknown:A": (1.0, 1.0)})
    with pytest.raises(ValueError, match="differ"):
        mrf.dev_rows([v, w])


def test_rmd_planted_match_parse():
    rmd = mrf.parse_rmd()
    assert rmd["All"]["Count"] == rmd["Domestic"]["Count"] + rmd["Foreign"]["Count"]
    cols, rows = mrf.parse_planted()
    assert set(cols) == set(mrf.PLANTED_COLS)
    assert sum(p for _, p, _ in rows) == 30
    match = mrf.parse_match()
    assert set(match) == set(mrf.MATCH_RUNS)
    for prec, below in match.values():
        for p, lo, hi, n in (prec, below):
            assert lo <= p <= hi and n > 0


def test_negative_control_scores_parse():
    frns, pairs = mrf.parse_neg_scores()
    assert set(frns) == set(pairs) and frns
    for v, f in frns.items():
        parts = ("no alarm", "correct only", "false and correct", "false only")
        assert sum(f[k] for k in parts) == f["total"]
        assert all(f[k] >= 0 for k in parts)
        assert set(mrf.CORRECT_LABELS + mrf.WRONG_LABELS) <= set(pairs[v])


def test_staging_links_figure_builds():
    fig = mrf.staging_links_figure()
    assert len(fig.axes) == 2
    mrf.plt.close(fig)

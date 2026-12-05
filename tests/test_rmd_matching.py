"""RMD matching report on a fake staging file built from U2's DDL."""

import csv
import datetime as dt
import json

import duckdb
import pytest

from teleownermap.matching.rmd import STAGING_DDL
from teleownermap.matching.staging_eval import COLUMNS
from teleownermap.rmd_matching import counts, main, report


def _staging(path):
    con = duckdb.connect(str(path))
    con.execute(STAGING_DDL)
    # entity, in_db_before, matched
    for eid, before, matched in (
        ("frn:1", False, True),
        ("frn:2", False, True),
        ("frn:3", True, True),
        ("frn:4", False, True),  # no candidates
        ("frn:5", False, False),  # left out: no usable name
    ):
        con.execute("INSERT INTO rmd_providers VALUES (?, 'company', FALSE, ?, ?)",
                    [eid, before, matched])  # fmt: skip
    # a, b, target, score, rank, exact
    for a, b, t, s, r, e in (
        ("frn:1", "frn:10", "fcc", 0.97, 1, True),
        ("frn:1", "frn:11", "fcc", 0.95, 2, False),  # rank 2: not a rank-1 hit
        ("frn:1", "lei:A", "gleif", 0.50, 1, True),
        ("frn:2", "lei:B", "gleif", 0.93, 1, False),
        ("frn:3", "frn:12", "fcc", 0.89, 1, False),  # just below threshold
    ):
        con.execute(
            "INSERT INTO rmd_match_links VALUES (?, ?, ?, ?, 'v', ?, 1.0, ?, 'x', 'y', ?)",
            [f"{a}>{b}", a, b, t, s, r, e],
        )
    # exact-name pairs before any cut: frn:4 has one though it has no kept candidate
    for a, b, t in (("frn:1", "frn:10", "fcc"), ("frn:1", "lei:A", "gleif"),
                    ("frn:4", "lei:C", "gleif"), ("frn:4", "lei:D", "gleif")):  # fmt: skip
        con.execute("INSERT INTO rmd_exact_names VALUES (?, ?, ?, 'x')", [a, b, t])
    con.execute(
        "INSERT INTO runs VALUES ('match:rmd:2026-12-04', '0', ['fcc_rmd/x'], ?, ?)",
        [json.dumps({"model_versions": {"fcc": "org_fcc:abc"}, "top_k": 5,
                     "unverified_threshold": 0.9, "min_weight": 0}),
         dt.datetime(2026, 12, 4)],
    )  # fmt: skip
    con.close()
    return path


def test_counts_split_by_group_and_target(tmp_path):
    con = duckdb.connect(str(_staging(tmp_path / "s.duckdb")), read_only=True)
    c = counts(con)
    assert c["providers"] == {"total": 5, "matched": 4, "left_out": 1}
    new, before, every = (c["groups"][g] for g in ("new", "before", "all"))
    assert (new["size"], before["size"], every["size"]) == (3, 1, 4)
    assert (new["no_name"], new["person"], before["no_name"]) == (1, 0, 0)
    assert (new["gleif"]["exact_any"], new["gleif"]["exact_any_pairs"]) == (2, 3)
    assert (new["either"]["exact_any"], new["either"]["exact_any_pairs"]) == (2, 4)
    keys = ("candidates", "rank1", "exact", "exact_any")
    assert [new["fcc"][k] for k in keys] == [1, 1, 1, 1]
    assert [new["gleif"][k] for k in keys] == [2, 1, 1, 2]
    assert [new["either"][k] for k in keys] == [2, 2, 1, 2]
    assert before["fcc"]["candidates"] == 1 and before["fcc"]["rank1"] == 0


def test_report_text_and_cli(tmp_path):
    path = _staging(tmp_path / "s.duckdb")
    labels = tmp_path / "labels.csv"
    _labels(labels, ["same", ""])
    text = report(duckdb.connect(str(path), read_only=True), labels)
    assert (
        "## FRN not in the database before the RMD import: 4 providers "
        "(3 matched; 1 with no usable name)" in text
    )
    assert "| FCC or GLEIF | 2 (66.7%) | 2 (66.7%) | 2 (66.7%) (4) | 1 (33.3%) |" in text
    assert "fcc `org_fcc:abc`" in text and "unverified" in text
    assert "1/2 labeled; precision is shown once all are." in text
    _labels(labels, ["same", "different"])
    out = tmp_path / "r.md"
    main(["--staging", str(path), "--out", str(out), "--labels", str(labels)])
    assert "Precision (unsure left out): 1/2 = 50%" in out.read_text()
    no_labels = report(duckdb.connect(str(path), read_only=True), tmp_path / "none.csv")
    assert "- Pending: no labeled sample yet." in no_labels


def _labels(path, labs):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerow({"sample": "nanp", "pair_id": "nanp-01", "label": "same"})
        for i, lab in enumerate(labs, 1):
            w.writerow({"sample": "rmd", "pair_id": f"rmd-{i:02d}", "label": lab})


def test_missing_staging_file_is_a_clear_error(tmp_path):
    with pytest.raises(SystemExit, match="matching.rmd run"):
        main(["--staging", str(tmp_path / "none.duckdb"), "--out", str(tmp_path / "r.md")])


def test_merged_db_counts_and_relabels(tmp_path):
    staging = _staging(tmp_path / "s.duckdb")
    db = tmp_path / "b.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE match_links (match_id VARCHAR, entity_a VARCHAR, entity_b "
        "VARCHAR, model_version VARCHAR, score DOUBLE, rank INTEGER)"
    )
    for a, b, m, s, r in (
        ("frn:1", "frn:10", "org_fcc", 0.97, 1),  # labeled, still rank 1
        ("frn:2", "lei:B", "org_gleif", 0.93, 2),  # labeled, now rank 2
        ("frn:4", "frn:2", "org_fcc", 0.95, 1),  # new provider -> another new provider
        ("frn:3", "frn:12", "org_nanp", 0.99, 1),  # not an FCC/GLEIF run: ignored
        ("frn:10", "frn:1", "org_fcc", 0.97, 1),  # not a provider as entity_a: ignored
    ):
        con.execute("INSERT INTO match_links VALUES (?, ?, ?, ?, ?, ?)",
                    [f"{a}>{b}", a, b, f"splink5.0.0-{m}-x", s, r])  # fmt: skip
    con.close()
    labels = tmp_path / "labels.csv"
    with labels.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for i, (a, b, lab) in enumerate((("frn:1", "frn:10", "same"),
                                         ("frn:2", "lei:B", "different"),
                                         ("frn:3", "frn:99", "same")), 1):  # fmt: skip
            w.writerow({"sample": "rmd", "pair_id": f"rmd-{i}", "left_id": a,
                        "right_id": b, "label": lab})  # fmt: skip
    out = tmp_path / "b.md"
    main(["--staging", str(staging), "--db", str(db), "--out", str(out),
          "--labels", str(labels)])  # fmt: skip
    text = out.read_text()
    assert text.startswith("# RMD name matching (unverified)")
    assert "| FCC or GLEIF | 3 (100.0%) | 2 (66.7%) | 2 (66.7%) (4) | 1 (33.3%) |" in text
    assert "1 go to another provider new to the database" in text
    assert "1 is still a rank-1 link at ≥ 0.9, 1 is stored but no longer one, 1 is no" in text
    assert "Precision (unsure left out): 1/1 = 100%" in text
    with pytest.raises(SystemExit, match="--db needs --out"):
        main(["--staging", str(staging), "--db", str(db)])

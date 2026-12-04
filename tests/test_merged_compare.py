"""Cell-by-cell comparison of paper tables across merge variants."""

from teleownermap import merged_compare as mc

BASE = """# Paper tables

## Data loaded.

`tab:data`

| Source | Snapshot | Records |
|---|---|---|
| FCC | 2026-10-25 | 100 |
| GLEIF | 2026-10-30 | 9 |

*Entities: 5 companies.*

## Negative controls.

`tab:negctl`

| Control | Parent | Reached |
|---|---|---|
| 1 | Verizon | yes |
"""


def _write(folder, text):
    folder.mkdir()
    (folder / "paper_tables.md").write_text(text)


def test_parse():
    t = mc.parse(BASE)
    assert list(t) == ["tab:data", "tab:negctl"]
    assert t["tab:data"].rows[1] == ["GLEIF", "2026-10-30", "9"]
    assert t["tab:data"].notes == ["Entities: 5 companies."]


def test_compare_finds_changed_cells_and_notes(tmp_path):
    changed = BASE.replace("| 9 |", "| 14 |").replace("5 companies", "6 companies")
    _write(tmp_path / "cur", BASE)
    _write(tmp_path / "a", changed)
    text = mc.report({"current": tmp_path / "cur", "A": tmp_path / "a", "B": tmp_path / "b"})
    assert "Not available yet: B" in text
    assert "## Unchanged tables (1)" in text and "`tab:negctl`" in text
    assert "| `tab:data` | GLEIF | Records | 9 | 14 |" in text
    assert (
        "| `tab:data` | (table note) |  | Entities: 5 companies. | Entities: 6 companies. |" in text
    )


def test_new_row_shows_as_missing_elsewhere(tmp_path):
    added = BASE.replace("| GLEIF |", "| NANPA | 2026-11-23 | 205 |\n| GLEIF |")
    _write(tmp_path / "cur", BASE)
    _write(tmp_path / "a", added)
    text = mc.report({"current": tmp_path / "cur", "A": tmp_path / "a"})
    assert "| `tab:data` | NANPA | Records | — | 205 |" in text


def test_row_identity_survives_a_changed_second_cell(tmp_path):
    changed = BASE.replace("| 1 | Verizon | yes |", "| 1 | Verizon Inc | yes |")
    _write(tmp_path / "cur", BASE)
    _write(tmp_path / "a", changed)
    text = mc.report({"current": tmp_path / "cur", "A": tmp_path / "a"})
    assert "## Changed cells (1)" in text
    assert "| `tab:negctl` | 1 | Parent | Verizon | Verizon Inc |" in text


DATA_MATCH = """## Data.

`tab:data`

| Source | Snapshot | Records |
|---|---|---|
| GLEIF golden copy | 2026-10-30 | {g} |
| NANPA codes | 2026-11-23 | {n} |

*{c} stored "possibly same" match candidates.*

## Match.

`tab:match`

| Run | Precision | Links | Below | Est |
|---|---|---|---|---|
| org_fcc | 100% (92%–100%; {k} labeled) | {l} | 90% | ~1 |

## Dev.

`tab:dev`

| Case | X |
|---|---|
| P3 | 1 |
"""


def test_merge_facts_and_table(tmp_path):
    from teleownermap.paper_tables import merge_table

    vals = {"merged_current": ("9", "205 code blocks (staging file)", "30", 44, "7,182"),
            "merged_a": ("14", "205", "45", 44, "7,182"),
            "merged_b": ("14", "205", "50", 43, "7,907")}  # fmt: skip
    for d, (g, n, c, k, links) in vals.items():
        _write(tmp_path / d, DATA_MATCH.format(g=g, n=n, c=c, k=k, l=links))
    f = mc.merge_facts(tmp_path)
    assert f["identical"] == ["tab:dev"]
    assert [f["versions"][v]["nanp_in_db"] for v in ("current", "A", "B")] == [False, True, True]
    assert f["versions"]["B"]["runs"]["org_fcc"]["n"] == 43
    t = merge_table(f)
    assert ["FCC company ↔ FCC company: links at ≥ 0.9", "7,182", "7,182", "7,907"] in t.rows
    assert t.notes[0].startswith("Identical in all three versions: tab:dev.")


def test_merge_facts_waits_for_all_folders(tmp_path):
    _write(tmp_path / "merged_current", BASE)
    assert mc.merge_facts(tmp_path) is None

"""Tests for the answer-key quote verification walk."""

from teleownermap import quote_check

PAGES = [
    ("page 1", "Header\n\nNothing here."),
    (
        "page 2",
        "Northstar Spectrum, LLC (“Northstar”), a limited\n   liability company, holds 100\n"
        "percent of all member interests.",
    ),
]

QUOTES_8 = '"Northstar Spectrum, LLC (“Northstar”) ... holds 100 percent" / "not in the text"'
CASES = f"""## P4. Example

| # | From | To | Jur. | Equity / control | Date | Quote | Source | Page | |
|---|---|---|---|---|---|---|---|---|---|
| 8 | A | B | US | 100% | 2021 | {QUOTES_8} | E1 | p. 2 | [ ] user to verify |
| 9 | C | D | US | 100% | 2023 | "holds 100 percent" | E2 | p. 2 | [ ] user to verify |

## P5. Next
| 8 | other case's row 8 | | | | | "x" | | | [ ] user to verify |
"""


def test_find_quote_ignores_line_breaks_and_handles_ellipsis():
    m = quote_check.find_quote("Northstar Spectrum, LLC (“Northstar”) ... holds 100 percent", PAGES)
    assert m.page == "page 2" and m.text.startswith("Northstar Spectrum") and "liability" in m.text
    assert quote_check.find_quote("holds 100 percent ... Northstar Spectrum", PAGES) is None


def test_row_line_stays_inside_the_case_section():
    lines = CASES.split("\n")
    i = quote_check.row_line(lines, "P4", "8")
    assert quote_check.quotes_in(lines[i]) == [
        "Northstar Spectrum, LLC (“Northstar”) ... holds 100 percent",
        "not in the text",
    ]
    assert "other case" in lines[quote_check.row_line(lines, "P5", "8")]


def test_run_saves_y_and_n_and_skips_checked_rows(tmp_path, monkeypatch, capsys):
    md = tmp_path / "cases.md"
    md.write_text(CASES)
    monkeypatch.setattr(quote_check, "exhibit_pages", lambda con, frn, fn: PAGES)
    checks = [{"case": "P4", "row": r, "source": s, "frn": "1", "file_num": "2"}
              for r, s in (("8", "E1"), ("9", "E2"))]  # fmt: skip
    answers = iter(["y", "n", "share differs"])
    quote_check.run(None, checks, md, ask=lambda _: next(answers))
    out = capsys.readouterr().out
    assert "1 of 2 quotes found" in out and "NOT FOUND" in out
    lines = md.read_text().split("\n")
    assert "[x] verified by user" in lines[quote_check.row_line(lines, "P4", "8")]
    assert "[ ] user flagged" in lines[quote_check.row_line(lines, "P4", "9")]
    assert "share differs" in lines[quote_check.row_line(lines, "P4", "9")]
    assert "[ ] user to verify" in lines[quote_check.row_line(lines, "P5", "8")]
    quote_check.run(None, checks, md, ask=lambda _: "q")
    assert "Nothing to verify" in capsys.readouterr().out

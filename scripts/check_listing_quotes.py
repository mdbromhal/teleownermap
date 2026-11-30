"""Walk the user through checking the publicly-traded quotes for P4 (DISH) and P9 (CITIC).

Shows one quote at a time: what it supports, the document URL, the page to open, a short
phrase to search for (Ctrl+F) and the exact quote expected. Answers:
  y  found, matches          n  not found / differs (asked what you saw)
  o  open the URL in a browser   s  skip   b  back   q  quit
Each answer is saved right away to ground_truth/publicly_traded_check.csv, and quotes
already answered are skipped on the next run (use --all to see them again).

    .venv/bin/python scripts/check_listing_quotes.py
"""

# ruff: noqa: E501  (long quote strings)
from __future__ import annotations

import argparse
import csv
import datetime as dt
import textwrap
import webbrowser
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "ground_truth" / "publicly_traded_check.csv"
FIELDS = ["id", "case", "company", "url", "page", "quote", "answer", "user_note", "checked"]

DISH_10K = (
    "https://www.sec.gov/Archives/edgar/data/1001082/000155837016003267/dish-20151231x10k.htm"
)
CTI_RESULTS = "https://www1.hkexnews.hk/listedco/listconews/sehk/2022/0315/2022031500180.pdf"
CL_RESULTS = "https://www1.hkexnews.hk/listedco/listconews/sehk/2022/0331/2022033101004.pdf"
CL_CIRCULAR = "https://www1.hkexnews.hk/listedco/listconews/sehk/2022/0218/2022021800195.pdf"

# (id, case, company, supports, document, url, page, search phrase, expected quote)
QUOTES = [
    (
        "dish-1",
        "P4",
        "DISH Network Corp.",
        "listed on Nasdaq (exchange of registration)",
        "DISH Network FY2015 Form 10-K (filed Feb 2016)",
        DISH_10K,
        "cover page",
        "Name of each exchange",
        "Class A common stock, $0.01 par value -- Name of each exchange on which registered: "
        "The Nasdaq Stock Market L.L.C.",
    ),
    (
        "dish-2",
        "P4",
        "DISH Network Corp.",
        "traded on Nasdaq on June 30, 2015 (before the 2015-08-17 snapshot)",
        "DISH Network FY2015 Form 10-K",
        DISH_10K,
        "cover page",
        "As of June 30, 2015",
        "As of June 30, 2015, the aggregate market value of Class A common stock held by "
        "non-affiliates of the registrant was $14.7 billion based upon the closing price of the "
        "Class A common stock as reported on the Nasdaq Global Select Market",
    ),
    (
        "dish-3",
        "P4",
        "DISH Network Corp.",
        "publicly traded, symbol DISH",
        "DISH Network FY2015 Form 10-K",
        DISH_10K,
        "Item 1. Business, Overview (p. 1)",
        "publicly traded on the Nasdaq",
        "Our common stock is publicly traded on the Nasdaq Global Select Market under the "
        "symbol “DISH.”",
    ),
    (
        "cti-1",
        "P9",
        "CITIC Telecom International Holdings Ltd",
        "HKEX stock code 01883 (listing implied)",
        "CITIC Telecom 2021 annual results announcement",
        CTI_RESULTS,
        "PDF page 1",
        "Stock Code",
        "(Stock Code: 01883) ANNOUNCEMENT OF ANNUAL RESULTS FOR THE YEAR ENDED 31 DECEMBER 2021",
    ),
    (
        "cti-2",
        "P9",
        "CITIC Telecom International Holdings Ltd",
        "dated 15 March 2022, one day before the 2022-03-16 snapshot",
        "CITIC Telecom 2021 annual results announcement",
        CTI_RESULTS,
        "PDF page 42",
        "By Order of the Board",
        "By Order of the Board / CITIC Telecom International Holdings Limited / Xin Yue Jiang / "
        "Chairman / Hong Kong, 15 March 2022",
    ),
    (
        "cti-3",
        "P9",
        "CITIC Telecom International Holdings Ltd",
        "explicitly listed on HKEX (before snapshot)",
        "CITIC Limited Medium Term Note offering circular (HKEXnews, 18 Feb 2022)",
        CL_CIRCULAR,
        "PDF page 137 (533-page file; use the viewer's page box)",
        "CITIC Telecom is listed",
        "CITIC Telecom is listed on the Hong Kong Stock Exchange.",
    ),
    (
        "cl-1",
        "P9",
        "CITIC Limited",
        "HKEX stock code 00267",
        "CITIC Limited 2021 annual results announcement",
        CL_RESULTS,
        "PDF page 1",
        "Stock Code",
        "(Stock Code: 00267) ANNOUNCEMENT OF RESULTS FOR THE YEAR ENDED 31 DECEMBER 2021",
    ),
    (
        "cl-2",
        "P9",
        "CITIC Limited",
        "shares listed on the HKEX Main Board (dated 31 Mar 2022, after snapshot)",
        "CITIC Limited 2021 annual results announcement",
        CL_RESULTS,
        "PDF page 10, note 1",
        "Main Board",
        "CITIC Limited (the “Company”) was incorporated in Hong Kong, the shares of which are "
        "listed on the Main Board of the Stock Exchange of Hong Kong Limited.",
    ),
    (
        "cl-3",
        "P9",
        "CITIC Limited",
        "listed on HKEX (Feb 2022, before snapshot)",
        "CITIC Limited Medium Term Note offering circular",
        CL_CIRCULAR,
        "PDF page 31",
        "As CITIC Limited is listed",
        "As CITIC Limited is listed on The Stock Exchange of Hong Kong Limited, it is required to "
        "publish an environmental, social and governance report annually.",
    ),
    (
        "cl-4",
        "P9",
        "CITIC Limited",
        "Hang Seng Index constituent; listed since 1986 under earlier names",
        "CITIC Limited Medium Term Note offering circular",
        CL_CIRCULAR,
        "PDF page 111",
        "Hang Seng Index",
        "It is a constituent stock of the Hang Seng Index. ... Tylfull Company Limited was "
        "incorporated in Hong Kong on 8 January 1985, listed on the Hong Kong Stock Exchange on "
        "26 February 1986 and renamed CITIC Pacific Limited on 22 August 1991. ... CITIC Pacific "
        "Limited changed its name to CITIC Limited on 26 August 2014.",
    ),
    (
        "row4-1",
        "P9",
        "CITIC Limited",
        "side finding for P9 row 4: CITIC Group holds 58.13% of CITIC Limited",
        "CITIC Limited 2021 annual results announcement",
        CL_RESULTS,
        "PDF page 10, note 1",
        "58.13%",
        "As at 31 December 2021, the equity interests held by CITIC Group in the Company through "
        "its overseas wholly-owned subsidiaries was 58.13% (31 December 2020: 58.13%).",
    ),
    (
        "row4-2",
        "P9",
        "CITIC Limited",
        "side finding for P9 row 4: ~58% as at 30 June 2021",
        "CITIC Limited Medium Term Note offering circular",
        CL_CIRCULAR,
        "PDF page 47",
        "approximately 58 per cent",
        "CITIC Group, itself a PRC entity, indirectly owns approximately 58 per cent. of CITIC "
        "Limited as at 30 June 2021.",
    ),
]


def load() -> dict[str, dict]:
    if not OUT.exists():
        return {}
    with OUT.open(newline="", encoding="utf-8") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def save(rows: dict[str, dict]) -> None:
    order = [q[0] for q in QUOTES]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for qid in order:
            if qid in rows:
                w.writerow(rows[qid])


def wrap(text: str, indent: str = "    ") -> str:
    return textwrap.fill(text, width=92, initial_indent=indent, subsequent_indent=indent)


def show(i: int, n: int, q: tuple, prev: dict | None) -> None:
    qid, case, company, supports, doc, url, page, phrase, quote = q
    print("\n" + "=" * 92)
    print(f"[{i + 1}/{n}]  {case} - {company}")
    print(f"  Supports: {supports}")
    print(f"  Document: {doc}")
    print(f"  URL:      {url}")
    print(f"  Where:    {page}")
    print(f'  Search:   "{phrase}"   (Ctrl+F)')
    print("  Expected quote:")
    print(wrap(quote))
    if prev:
        print(
            f"  (Earlier answer: {prev['answer']}"
            + (f", note: {prev['user_note']}" if prev.get("user_note") else "")
            + ")"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true", help="show quotes already answered too")
    args = ap.parse_args()

    rows = load()
    todo = [q for q in QUOTES if args.all or q[0] not in rows]
    if not todo:
        print(f"All {len(QUOTES)} quotes answered (see {OUT}). Use --all to review them.")
        return
    print(
        f"{len(todo)} quote(s) to check. Keys: y found / n not found or differs / "
        "o open URL / s skip / b back / q quit"
    )
    i = 0
    while 0 <= i < len(todo):
        q = todo[i]
        show(i, len(todo), q, rows.get(q[0]))
        ans = input("  > ").strip().lower()
        if ans == "o":
            webbrowser.open(q[5])
            continue
        if ans == "q":
            break
        if ans == "b":
            i = max(0, i - 1)
            continue
        if ans == "s":
            i += 1
            continue
        if ans not in ("y", "n"):
            print("  Type y, n, o, s, b or q.")
            continue
        note = ""
        if ans == "n":
            note = input("  What did you see instead (or why not)? ").strip()
        else:
            note = input("  Optional note (Enter to skip): ").strip()
        rows[q[0]] = {
            "id": q[0],
            "case": q[1],
            "company": q[2],
            "url": q[5],
            "page": q[6],
            "quote": q[8],
            "answer": "found" if ans == "y" else "not found / differs",
            "user_note": note,
            "checked": f"user {dt.date.today().isoformat()}",
        }
        save(rows)
        i += 1
    done = sum(1 for q in QUOTES if q[0] in rows)
    print(f"\n{done} of {len(QUOTES)} answered" + (f", saved in {OUT}." if done else "."))


if __name__ == "__main__":
    main()

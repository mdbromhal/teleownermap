"""Walk the user through checking the publicly-traded quotes for P4 (DISH), P9 (CITIC) and P6-P8.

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

CM_AR = "https://www.hkexnews.hk/listedco/listconews/sehk/2019/0412/ltn20190412542.pdf"
CM_20F = "https://www.sec.gov/Archives/edgar/data/1117795/000119312519123895/d657194d20f.htm"
CM_6K = "https://www.sec.gov/Archives/edgar/data/1117795/000156459019032950/chl-6k_20190823.htm"
CT_20F = "https://www.sec.gov/Archives/edgar/data/1191255/000119312521135257/d38433d20f.htm"
CT_INT = "https://www1.hkexnews.hk/listedco/listconews/sehk/2021/0810/2021081000196.pdf"
CT_6K = "https://www.sec.gov/Archives/edgar/data/1191255/000119312521269568/d146700d6k.htm"
CT_6K2 = "https://www.sec.gov/Archives/edgar/data/1191255/000119312521305510/d211800d6k.htm"
CT_15F = "https://www.sec.gov/Archives/edgar/data/1191255/000119312522053356/d581724d15f12b.htm"
CU_20F = "https://www.sec.gov/Archives/edgar/data/1113866/000119312521124687/d53456d20f.htm"
CU_INT = "https://www1.hkexnews.hk/listedco/listconews/sehk/2021/0907/2021090700474.pdf"
CU_AR = "https://www1.hkexnews.hk/listedco/listconews/sehk/2022/0311/2022031100323.pdf"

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
    # P6-P8 (added 2026-11-30)
    (
        "cm-1",
        "P6",
        "China Mobile Limited",
        "listed on NYSE and HKEX since Oct 1997",
        "China Mobile Annual Report 2018 (HKEXnews, 12 Apr 2019)",
        CM_AR,
        "PDF page 8",
        "23 October 1997, respectively",
        "The Company was listed on the New York Stock Exchange (“NYSE”) and The Stock Exchange of Hong Kong Limited (“HKEX” or the “Stock Exchange”) on 22 October 1997 and 23 October 1997, respectively.",
    ),
    (
        "cm-5",
        "P6",
        "China Mobile Limited",
        "listed on HKEX and NYSE, present tense (filed 29 Apr 2019, before the 2019-05-10 snapshot)",
        "China Mobile Form 20-F for FY2018 (SEC)",
        CM_20F,
        "Item 4, The History and Development of the Company",
        "Our ordinary shares are listed on the Hong Kong",
        "Our ordinary shares are listed on the Hong Kong Stock Exchange, and our ADSs, each currently representing the right to receive five ordinary shares, are listed on the New York Stock Exchange.",
    ),
    (
        "cm-6",
        "P6",
        "China Mobile Limited",
        "HKEX stock code 941",
        "China Mobile Form 20-F for FY2018 (SEC)",
        CM_20F,
        "Item 9, The Offer and Listing",
        "under the stock code",
        "Our shares were listed and commenced trading on the Hong Kong Stock Exchange on October 23, 1997 under the stock code “941”.",
    ),
    (
        "cm-10",
        "P6",
        "China Mobile Limited",
        "still listed after the snapshot (Aug 2019)",
        "China Mobile Form 6-K with the 2019 Interim Report (SEC, 26 Aug 2019)",
        CM_6K,
        "Note 1, General Information",
        "have been listed on The Stock Exchange",
        "The shares of the Company have been listed on The Stock Exchange of Hong Kong Limited since 23 October 1997 and the American Depositary Shares of the Company have been listed on the New York Stock Exchange since 22 October 1997.",
    ),
    (
        "cm-4",
        "P6",
        "China Mobile Limited",
        "side finding: CMCC held ~72.72% (31 Dec 2018)",
        "China Mobile Annual Report 2018",
        CM_AR,
        "PDF page 8 (also p. 44)",
        "indirectly held approximately 72.72%",
        "The Company’s ultimate controlling shareholder is China Mobile Communications Group Co., Ltd. (formerly known as China Mobile Communications Corporation, “CMCC”), which, as of 31 December 2018, indirectly held approximately 72.72% of the total number of issued shares of the Company. The remaining approximately 27.28% was held by public investors.",
    ),
    (
        "ct-1",
        "P7",
        "China Telecom Corporation Limited",
        "H shares listed on SEHK",
        "China Telecom Form 20-F for FY2020 (SEC, 28 Apr 2021)",
        CT_20F,
        "cover page",
        "H shares are ordinary shares",
        "H shares are ordinary shares of the Company listed on The Stock Exchange of Hong Kong Limited.",
    ),
    (
        "ct-3",
        "P7",
        "China Telecom Corporation Limited",
        "HKEX stock code 728 (Aug 2021, before the 2021-10-26 snapshot)",
        "China Telecom 2021 interim results announcement (HKEXnews, 10 Aug 2021)",
        CT_INT,
        "PDF page 1",
        "Stock Code: 728",
        "(Stock Code: 728)",
    ),
    (
        "ct-4",
        "P7",
        "China Telecom Corporation Limited",
        "NYSE ADSs (CHA) delisted 18 May 2021, before the snapshot",
        "China Telecom 2021 interim results announcement",
        CT_INT,
        "PDF page 29",
        "has taken effect on 18 May",
        "(NYSE stock ticker: CHA, the “ADSs”) and that a Committee of the Board of Directors of the NYSE has affirmed the Determination. The delisting of the Company’s ADSs has taken effect on 18 May 2021.",
    ),
    (
        "ct-5",
        "P7",
        "China Telecom Corporation Limited",
        "H shares traded on SEHK, present tense (10 Sep 2021)",
        "China Telecom Form 6-K with the ADS-termination announcement (SEC, 10 Sep 2021)",
        CT_6K,
        "announcement body",
        "H shares are traded on",
        "The Company’s H shares are traded on The Stock Exchange of Hong Kong Limited.",
    ),
    (
        "ct-8",
        "P7",
        "China Telecom Corporation Limited",
        "listed on SEHK since 2002 and through the 12 months before Feb 2022 (covers the snapshot)",
        "China Telecom Form 15F (SEC, 25 Feb 2022)",
        CT_15F,
        "Item 3.B",
        "at least the 12 months",
        "The Company was initially listed on the SEHK on November 15, 2002. The Company has maintained the listing of its H shares on the SEHK for at least the 12 months preceding the filing of this Form 15F.",
    ),
    (
        "ct-6",
        "P7",
        "China Telecom Corporation Limited",
        "side finding: China Telecommunications Corporation ~62.70% (22 Oct 2021)",
        "China Telecom Form 6-K with the Q3 2021 report (SEC, 22 Oct 2021)",
        CT_6K2,
        "section Implications of Hong Kong Listing Rules and Shanghai Listing Rules",
        "approximately 62.70%",
        "As of the date of this announcement, China Telecommunications Corporation is the Company’s controlling shareholder and holds approximately 62.70% of the issued share capital of the Company",
    ),
    (
        "cu-1",
        "P8",
        "China Unicom (Hong Kong) Limited",
        "HKSE stock code 762",
        "China Unicom Form 20-F for FY2020 (SEC, 21 Apr 2021)",
        CU_20F,
        "Item 9, The Offer and Listing",
        "under the stock code",
        "Our ordinary shares are listed and traded on the HKSE under the stock code “762.”",
    ),
    (
        "cu-4",
        "P8",
        "China Unicom (Hong Kong) Limited",
        "listed on SEHK since 22 June 2000 (Sep 2021, before the 2022-01-27 snapshot)",
        "China Unicom Interim Report 2021 (HKEXnews, 7 Sep 2021)",
        CU_INT,
        "PDF page 20",
        "on 22 June 2000",
        "The shares of the Company were listed on The Stock Exchange of Hong Kong Limited (“SEHK”) on 22 June 2000",
    ),
    (
        "cu-4b",
        "P8",
        "China Unicom (Hong Kong) Limited",
        'NYSE ADSs (CHU) delisted 18 May 2021, before the snapshot ("taken effective" is the filing\'s wording)',
        "China Unicom Interim Report 2021",
        CU_INT,
        "PDF page 20",
        "has taken effective on 18 May",
        "The NYSE filed Form 25 with the United States Securities and Exchange Commission on 7 May 2021 and the delisting of the Company’s ADSs has taken effective on 18 May 2021.",
    ),
    (
        "cu-5",
        "P8",
        "China Unicom (Hong Kong) Limited",
        "shares listed on the SEHK Main Board, present tense",
        "China Unicom Interim Report 2021",
        CU_INT,
        "PDF page 52",
        "Main Board of The Stock Exchange",
        "Investors who invest in the shares in the Company listed on the Main Board of The Stock Exchange of Hong Kong Limited through the Shanghai Stock Exchange or Shenzhen Stock Exchange",
    ),
    (
        "cu-7",
        "P8",
        "China Unicom (Hong Kong) Limited",
        "stock code 0762, after the snapshot (11 Mar 2022)",
        "China Unicom 2021 Annual Results Announcement (HKEXnews)",
        CU_AR,
        "PDF page 1",
        "Stock Code: 0762",
        "(Stock Code: 0762) 2021 ANNUAL RESULTS ANNOUNCEMENT",
    ),
    (
        "cu-6",
        "P8",
        "China Unicom (Hong Kong) Limited",
        "side finding: Unicom Group BVI 26.41% direct (30 June 2021)",
        "China Unicom Interim Report 2021",
        CU_INT,
        "PDF page 49",
        "representing 26.41%",
        "Unicom Group BVI holds 8,082,130,236 shares (representing 26.41% of the total issued shares) of the Company directly.",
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

"""Form 602/175 exhibits: guide the user to download them, then import their text.

FCC's bulk ownership file lists every exhibit (title, date, filing) but doesn't contain the
PDFs, and FCC's firewall refuses automated downloads, so the user downloads each exhibit in
their own browser (docs/decisions.md). This module:
- lists a filing's exhibits, ownership-related ones first, each marked read or unread, with
  step-by-step download instructions and a direct link to the ULS filing page;
- imports a downloaded file for one specific exhibit (ULS saves every attachment under a
  generic name, so the user picks the exhibit), fingerprints it, keeps an unaltered copy and
  extracts each page's text with PyMuPDF (no AI). Pages with no text layer (likely scans)
  are counted, not OCR'd.

    python -m teleownermap.exhibits list <file number or FRN>
    python -m teleownermap.exhibits add <file number or FRN> <number from list> <file>

Batch use (many filers at once):

    python -m teleownermap.exhibits plan <FRN> [<FRN> ...]   # every download + file name
    python -m teleownermap.exhibits walk [FRN csv]            # same, one FRN at a time
    python -m teleownermap.exhibits import-dir <folder>       # import all saved files

`plan` writes a manifest (data/fcc_exhibits/download_list.csv) mapping each suggested file
name to its exhibit record, so `import-dir` doesn't depend on list numbering staying stable.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pymupdf

from teleownermap.ingest.download import DEFAULT_DATA_DIR, sha256_file
from teleownermap.schema import connect

PARSER_VERSION = "exhibit_pymupdf/1"
ULS_FILING = (
    "https://wireless2.fcc.gov/ownerQryDetail/ownership-search-results-detail.htm"
    "?applId={}&edittype=R/O&OwnershipSearch=Y&reqPage=1"
)
# Attachment codes and title words that suggest the exhibit describes ownership
# (FCC code list: I = Indirect Ownership, N = Ownership).
OWNERSHIP_CODES = ("I", "N")
OWNERSHIP_WORDS = re.compile(
    r"owner|interest|disclosable|organi[sz]ational|chart|shareholder|partner|member|control",
    re.I,
)
LIVE_LOOKUP_WARNING = (
    "Privacy note: opening this link makes your browser ask FCC's website about this specific "
    "filing, which leaves a record on FCC's servers."
)


@dataclass(frozen=True)
class Exhibit:
    number: int
    record_id: str
    file_num: str
    title: str | None
    filed: date | None
    attachment_code: str | None
    ownership_related: bool
    read: bool
    filing_url: str
    fcc_filename: str | None = None  # the filer's original file name, as shown on ULS
    skip_reason: str | None = None  # set when the user marked it not downloadable


def skip_exhibit(con: duckdb.DuckDBPyConnection, exhibit: Exhibit, reason: str) -> None:
    con.execute(
        "INSERT OR REPLACE INTO exhibit_skips VALUES (?, ?, ?)",
        [exhibit.record_id, reason, datetime.now(UTC)],
    )


def unskip_exhibit(con: duckdb.DuckDBPyConnection, exhibit: Exhibit) -> None:
    con.execute("DELETE FROM exhibit_skips WHERE exhibit_record_id = ?", [exhibit.record_id])


def _date(value: str | None) -> date | None:
    try:
        return datetime.strptime(value, "%m/%d/%Y").date() if value else None
    except ValueError:
        return None


def list_exhibits(con: duckdb.DuckDBPyConnection, file_num_or_frn: str) -> list[Exhibit]:
    """Exhibits of the filing(s) with this file number, or filed by this FRN, from the
    newest ownership snapshot. Ownership-related exhibits come first."""
    rows = con.execute(
        """
        WITH latest AS (
            SELECT source_id FROM sources WHERE title = 'owner.zip'
            ORDER BY snapshot_label DESC LIMIT 1
        ),
        t AS (
            SELECT r.record_id, r.raw FROM records r JOIN latest USING (source_id)
            WHERE json_extract_string(r.raw, 'record_type') = 'T'
        ),
        filers AS (
            SELECT json_extract_string(r.raw, 'unique_system_identifier') AS usi,
                   json_extract_string(r.raw, 'frn_filer') AS frn
            FROM records r JOIN latest USING (source_id)
            WHERE json_extract_string(r.raw, 'record_type') = 'O'
        )
        SELECT t.record_id,
               json_extract_string(t.raw, 'file_num'),
               json_extract_string(t.raw, 'attachment_desc'),
               json_extract_string(t.raw, 'attachment_date'),
               json_extract_string(t.raw, 'attachment_code'),
               json_extract_string(t.raw, 'unique_system_identifier'),
               EXISTS (SELECT 1 FROM exhibit_files x WHERE x.exhibit_record_id = t.record_id),
               json_extract_string(t.raw, 'attachment_filename'),
               s.reason
        FROM t LEFT JOIN filers f
          ON f.usi = json_extract_string(t.raw, 'unique_system_identifier')
        LEFT JOIN exhibit_skips s ON s.exhibit_record_id = t.record_id
        WHERE json_extract_string(t.raw, 'file_num') = ? OR f.frn = ?
        """,
        [file_num_or_frn, file_num_or_frn],
    ).fetchall()
    exhibits = []
    for record_id, file_num, title, filed, code, usi, read, fname, skip in rows:
        related = code in OWNERSHIP_CODES or bool(OWNERSHIP_WORDS.search(title or ""))
        exhibits.append(
            dict(record_id=record_id, file_num=file_num, title=title, filed=_date(filed),
                 attachment_code=code, ownership_related=related, read=read,
                 filing_url=ULS_FILING.format(usi), fcc_filename=fname, skip_reason=skip)
        )  # fmt: skip
    # Numbers must not change when an exhibit is read or skipped, so neither is a sort key.
    exhibits.sort(
        key=lambda e: (not e["ownership_related"], e["filed"] or date.min, e["record_id"])
    )
    return [Exhibit(number=i + 1, **e) for i, e in enumerate(exhibits)]


def instructions(exhibit: Exhibit, target: str) -> str:
    """Download steps; `target` is the file number or FRN the list was made with."""
    return "\n".join([
        LIVE_LOOKUP_WARNING,
        f"1. Open the filing: {exhibit.filing_url}",
        "2. Click \"View All Attachments\".",
        f"3. Click \"{exhibit.title}\" ({exhibit.filed}) and save the file.",
        f"4. Run: python -m teleownermap.exhibits add {target} {exhibit.number} <saved file>",
    ])  # fmt: skip


def add_exhibit(
    con: duckdb.DuckDBPyConnection,
    exhibit: Exhibit,
    path: Path,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> tuple[int, int]:
    """Import a downloaded exhibit. Returns (pages, pages without text)."""
    path = Path(path)
    with path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError(f"{path} is not a PDF; ULS may have saved an error page instead")
    digest = sha256_file(path)
    dest = data_dir / "fcc_exhibits" / exhibit.file_num / f"{digest}.pdf"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(path, dest)
    source_id = f"fcc_exhibit/{digest}"
    now = datetime.now(UTC)
    con.execute(
        "INSERT INTO sources (source_id, source_type, publisher, title, url, retrieved_at, "
        "sha256, license, local_path) VALUES (?, 'fcc_exhibit', 'Federal Communications "
        "Commission (filed by the licensee)', ?, ?, ?, ?, 'filed with FCC; public record', ?) "
        "ON CONFLICT DO NOTHING",
        [source_id, exhibit.title, exhibit.filing_url, now, digest, str(dest)],
    )
    pages, blank = 0, 0
    with pymupdf.open(dest) as doc:
        for page in doc:
            pages += 1
            text = page.get_text("text", sort=True).strip()
            blank += not text
            con.execute(
                "INSERT INTO records (record_id, source_id, locator, raw, parser_version) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                [f"{source_id}:page{page.number + 1}", source_id, f"page {page.number + 1}",
                 json.dumps({"text": text, "has_text_layer": bool(text)}), PARSER_VERSION],
            )  # fmt: skip
    con.execute(
        "INSERT INTO exhibit_files VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        [exhibit.record_id, source_id, pages, blank, now],
    )
    return pages, blank


MANIFEST = DEFAULT_DATA_DIR / "fcc_exhibits" / "download_list.csv"
MANIFEST_COLUMNS = (
    "save_as", "frn", "file_num", "exhibit", "filed", "title", "fcc_filename", "url",
    "exhibit_record_id",
)  # fmt: skip


def plan_downloads(
    con: duckdb.DuckDBPyConnection, frns: list[str], include_all: bool = False
) -> list[dict[str, str]]:
    """One row per unread file to download (ownership-related only unless `include_all`),
    with a simple name to save it as: <FRN>_<exhibit number>.pdf. Exhibits of one filing
    that name the same file and date (one PDF listed under two codes) share a row; their
    record IDs are joined with ';' so one import covers all of them."""
    rows = []
    for frn in frns:
        seen: dict[tuple, dict[str, str]] = {}
        for e in list_exhibits(con, frn):
            if e.read or e.skip_reason or not (include_all or e.ownership_related):
                continue
            key = (e.filing_url, e.fcc_filename, e.filed, e.title)
            if e.fcc_filename and key in seen:
                seen[key]["exhibit_record_id"] += f";{e.record_id}"
                seen[key]["exhibit"] += f";{e.number}"
                continue
            row = {
                "save_as": f"{frn}_{e.number}.pdf", "frn": frn, "file_num": e.file_num,
                "exhibit": str(e.number), "filed": str(e.filed or ""), "title": e.title or "",
                "fcc_filename": e.fcc_filename or "", "url": e.filing_url,
                "exhibit_record_id": e.record_id,
            }  # fmt: skip
            seen[key] = row
            rows.append(row)
    return rows


def write_manifest(rows: list[dict[str, str]], path: Path = MANIFEST) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def import_dir(
    con: duckdb.DuckDBPyConnection,
    folder: Path,
    manifest: Path = MANIFEST,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> list[tuple[str, str]]:
    """Import every manifest file found in `folder`. Returns (file name, outcome) per row;
    a missing or bad file is reported, not fatal."""
    with Path(manifest).open(newline="") as f:
        rows = list(csv.DictReader(f))
    results = []
    for row in rows:
        path = Path(folder) / row["save_as"]
        if not path.exists():
            results.append((row["save_as"], "missing"))
            continue
        wanted = row["exhibit_record_id"].split(";")
        matched = [e for e in list_exhibits(con, row["frn"]) if e.record_id in wanted]
        if len(matched) != len(wanted):
            results.append((row["save_as"], "exhibit no longer listed; rerun `plan`"))
            continue
        try:
            for exhibit in matched:
                pages, blank = add_exhibit(con, exhibit, path, data_dir=data_dir)
        except ValueError as err:
            results.append((row["save_as"], f"rejected: {err}"))
            continue
        note = f", {blank} without text (likely scanned)" if blank else ""
        results.append((row["save_as"], f"imported: {pages} pages{note}"))
    return results


RULE = "=" * 72


def format_downloads(rows: list[dict[str, str]]) -> str:
    """Plan rows for one FRN, grouped so each filing URL is shown once with its
    attachments (and the name to save each as) underneath."""
    out = []
    by_url: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        by_url.setdefault(r["url"], []).append(r)
    for url, group in by_url.items():
        n = len(group)
        out += [
            f"  Filing {group[0]['file_num']}  "
            + ("(1 attachment)" if n == 1 else f"({n} attachments, all on the same page)"),
            "",
            "  Open this URL:",
            f"    {url}",
            "",
            '  Click "View All Attachments", then:',
        ]
        titles = [r["title"] for r in group]
        for r in group:
            same = titles.count(r["title"])
            nth = sum(t == r["title"] for t in titles[: group.index(r) + 1])
            dup = f"   <- #{nth} of {same} with this title (top to bottom)" if same > 1 else ""
            out += ["", f"    Click:    {r['title']}  (filed {r['filed']}){dup}"]
            if r.get("fcc_filename"):
                out.append(f"    FCC name: {r['fcc_filename']}")
            out.append(f"    Save as:  {r['save_as']}")
        out.append("")
    return "\n".join(out)


def read_frn_csv(path: Path) -> list[dict[str, str]]:
    """Rows with at least an `frn` column (optional `case`, `name`)."""
    with Path(path).open(newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("frn") or "").strip()]


def walk(
    con: duckdb.DuckDBPyConnection,
    filers: list[dict[str, str]],
    manifest: Path = MANIFEST,
    include_all: bool = False,
    ask=input,
) -> None:
    """Show one FRN's downloads at a time; the user types n for next, q to quit.
    The manifest for every FRN is written first, so `import-dir` works at any point."""
    frns = [f["frn"].strip() for f in filers]
    rows = plan_downloads(con, frns, include_all)
    if not rows:
        print("Nothing to download: every exhibit for these FRNs is already imported.")
        return
    write_manifest(rows, manifest)
    todo = [f for f in filers if any(r["frn"] == f["frn"].strip() for r in rows)]
    print(f"\n{LIVE_LOOKUP_WARNING}")
    print(f"\n{len(rows)} files to save across {len(todo)} filers. "
          "Save them all into one folder.")  # fmt: skip
    for i, filer in enumerate(todo, 1):
        frn = filer["frn"].strip()
        label = " - ".join(x for x in (filer.get("case"), filer.get("name")) if x)
        print(f"\n\n{RULE}\n  FRN {frn}   {label}   [{i} of {len(todo)}]\n{RULE}\n")
        print(format_downloads([r for r in rows if r["frn"] == frn]))
        if i == len(todo):
            break
        while True:
            try:
                answer = ask("  Type n for next FRN, q to quit: ").strip().lower()
            except EOFError:
                answer = "q"
            if answer in ("n", "q"):
                break
        if answer == "q":
            print("\nStopped. Rerun `walk` later; imported exhibits won't show again.")
            return
    print(f"\n{RULE}\n  Done. Copy the folder over, then run:\n"
          "    python -m teleownermap.exhibits import-dir <folder>\n"
          f"{RULE}")  # fmt: skip


def _print_list(exhibits: list[Exhibit], target: str) -> None:
    if not exhibits:
        print("No exhibits listed for that filing or FRN in the newest ownership snapshot.")
        return
    unread = sum(not e.read and not e.skip_reason for e in exhibits if e.ownership_related)
    print(f"{len(exhibits)} exhibits; {unread} ownership-related exhibits not yet read.\n")
    for e in exhibits:
        mark = "read   " if e.read else "SKIPPED" if e.skip_reason else "UNREAD "
        flag = " [ownership]" if e.ownership_related else ""
        why = f"  - skipped: {e.skip_reason}" if e.skip_reason and not e.read else ""
        print(f"{e.number:3d}. {mark} {e.filed}  {e.title}{flag}  (file {e.file_num}){why}")
    first = next((e for e in exhibits if not e.read and not e.skip_reason), None)
    if first:
        print(f"\nTo read exhibit {first.number}:\n{instructions(first, target)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="List and import Form 602/175 exhibits.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DATA_DIR / "teleownermap.duckdb")
    sub = parser.add_subparsers(dest="command", required=True)
    ls = sub.add_parser("list", help="list a filing's exhibits")
    ls.add_argument("target", help="FCC file number or filer FRN")
    add = sub.add_parser("add", help="import a downloaded exhibit")
    add.add_argument("target", help="file number or FRN used with `list`")
    add.add_argument("number", type=int, help="exhibit number from `list`")
    add.add_argument("file", type=Path)
    plan = sub.add_parser("plan", help="list every download for several FRNs, with file names")
    plan.add_argument("frns", nargs="+", help="filer FRNs")
    plan.add_argument("--all", action="store_true", help="include non-ownership exhibits")
    plan.add_argument("--manifest", type=Path, default=MANIFEST)
    wk = sub.add_parser("walk", help="show one FRN's downloads at a time from a CSV")
    frns_csv = Path(__file__).resolve().parents[2] / "ground_truth" / "exhibit_frns.csv"
    wk.add_argument("csv", type=Path, nargs="?", default=frns_csv,
                    help="CSV with an frn column (optional case, name)")  # fmt: skip
    wk.add_argument("--all", action="store_true", help="include non-ownership exhibits")
    wk.add_argument("--manifest", type=Path, default=MANIFEST)
    imp = sub.add_parser("import-dir", help="import all files saved under `plan` names")
    imp.add_argument("folder", type=Path)
    imp.add_argument("--manifest", type=Path, default=MANIFEST)
    sk = sub.add_parser("skip", help="mark an exhibit as not on the FCC page")
    sk.add_argument("target", help="file number or FRN used with `list`")
    sk.add_argument("number", type=int, help="exhibit number from `list`")
    sk.add_argument("--reason", default="not shown on the FCC filing page")
    un = sub.add_parser("unskip", help="undo `skip`")
    un.add_argument("target")
    un.add_argument("number", type=int)
    args = parser.parse_args()
    con = connect(args.db, read_only=args.command in ("plan", "walk", "list"))
    if args.command == "plan":
        rows = plan_downloads(con, args.frns, args.all)
        if not rows:
            print("Nothing to download: no unread exhibits for those FRNs.")
            return
        write_manifest(rows, args.manifest)
        print(f"\n{LIVE_LOOKUP_WARNING}")
        for frn in dict.fromkeys(r["frn"] for r in rows):
            print(f"\n\n{RULE}\n  FRN {frn}\n{RULE}\n")
            print(format_downloads([r for r in rows if r["frn"] == frn]))
        print(f"\n{len(rows)} files. Manifest: {args.manifest}")
        print("Put them all in one folder, then run: "
              "python -m teleownermap.exhibits import-dir <folder>")  # fmt: skip
        return
    if args.command == "walk":
        walk(con, read_frn_csv(args.csv), args.manifest, args.all)
        return
    if args.command == "import-dir":
        for name, outcome in import_dir(con, args.folder, args.manifest):
            print(f"{name}: {outcome}")
        return
    exhibits = list_exhibits(con, args.target)
    if args.command == "list":
        _print_list(exhibits, args.target)
        return
    exhibit = next((e for e in exhibits if e.number == args.number), None)
    if exhibit is None:
        raise SystemExit(f"no exhibit {args.number} for {args.target}; run `list` first")
    if args.command == "skip":
        skip_exhibit(con, exhibit, args.reason)
        print(f'Skipped "{exhibit.title}" ({exhibit.filed}): {args.reason}.')
        return
    if args.command == "unskip":
        unskip_exhibit(con, exhibit)
        print(f'"{exhibit.title}" ({exhibit.filed}) is back on the download list.')
        return
    pages, blank = add_exhibit(con, exhibit, args.file)
    note = f"; {blank} pages have no text layer (likely scanned)" if blank else ""
    print(f'Imported "{exhibit.title}": {pages} pages{note}.')


if __name__ == "__main__":
    main()

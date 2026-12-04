"""Download the newest bulk files and load them into the local database.

    python -m teleownermap.ingest fcc|gleif [--db data/teleownermap.duckdb] [--low-memory]
                                            [--no-download]
    python -m teleownermap.ingest rmd [--path CSV] [--label YYYY-MM-DD]
    python -m teleownermap.ingest nanp [--path TXT] [--label YYYY-MM-DD]
                                       [--db data/nanp_staging.duckdb]

Needs about 8 GB of RAM (`--low-memory`: about 4 GB, slower) and about 20 GB of free disk.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from teleownermap.ingest import fcc_owner, fcc_uls, gleif, nanp, rmd
from teleownermap.ingest._bulk import BATCH_ROWS, LOW_MEMORY_BATCH_ROWS
from teleownermap.ingest.download import (
    DEFAULT_DATA_DIR,
    FCC_BASE,
    FCC_FILES,
    GLEIF_FILES,
    _load_meta,
    download_fcc,
    download_gleif,
    register,
)
from teleownermap.ingest.hashing import load_or_create_key
from teleownermap.schema import connect, connect_nanp

# License files first: their entity types come from FCC's documented Applicant Type Code,
# and the first source to describe an FRN sets its entity type.
LOAD_ORDER = ("l_market", "l_cell", "l_paging", "l_coast", "a_market", "a_cell", "a_paging",
              "a_coast", "a_aatc", "owner")  # fmt: skip


def _latest_downloads(data_dir: Path):
    folder = data_dir / "snapshots" / "fcc_uls_bulk"
    found = []
    for name in FCC_FILES:
        editions = sorted(folder.glob(f"*/{name}.zip"))
        if not editions:
            raise FileNotFoundError(f"no download of {name}.zip; see {FCC_BASE}")
        found.append(_load_meta(editions[-1]))
    return found


def ingest_fcc(db: Path, data_dir: Path, *, low_memory: bool, download: bool) -> None:
    files = download_fcc(data_dir) if download else _latest_downloads(data_dir)
    by_name = {Path(d.local_path).stem: d for d in files}
    con = connect(db, low_memory=low_memory)
    register(con, files)
    key = load_or_create_key()
    batch = LOW_MEMORY_BATCH_ROWS if low_memory else BATCH_ROWS
    for name in LOAD_ORDER:
        d = by_name[name]
        start = time.monotonic()
        if name == "owner":
            report = fcc_owner.load(con, d.local_path, d.source_id, key)
        else:
            report = fcc_uls.load(con, d.local_path, d.source_id, key, batch_rows=batch)
        rows = sum(report.rows.values())
        note = f", {len(report.malformed)} malformed rows skipped" if report.malformed else ""
        print(f"{d.source_id}: {rows} rows in {time.monotonic() - start:.0f} s{note}")
    con.close()


def _latest_gleif(data_dir: Path):
    folder = data_dir / "snapshots" / "gleif_golden_copy"
    editions = sorted(p for p in folder.glob("*") if p.is_dir())
    if not editions:
        raise FileNotFoundError("no GLEIF download; run without --no-download")
    return [_load_meta(p) for p in sorted(editions[-1].glob("*.zip"))]


def ingest_gleif(db: Path, data_dir: Path, *, low_memory: bool, download: bool) -> None:
    files = download_gleif(data_dir) if download else _latest_gleif(data_dir)
    con = connect(db, low_memory=low_memory)
    register(con, files)
    staged = {}
    for d in files:
        name = next(n for n in GLEIF_FILES if f"-{n}-golden-copy" in d.local_path.name)
        staged[name] = (d.local_path, d.source_id)
    start = time.monotonic()
    batch = LOW_MEMORY_BATCH_ROWS if low_memory else BATCH_ROWS
    counts = gleif.load_staging(con, staged, load_or_create_key(), batch_rows=batch)
    for table, n in counts.items():
        print(f"{table}: {n} rows")
    print(f"GLEIF staged in {time.monotonic() - start:.0f} s")
    con.close()


def _latest_rmd(data_dir: Path) -> Path:
    found = sorted((data_dir / "snapshots" / "rmd").glob("*/*.csv"))
    if not found:
        raise FileNotFoundError(
            "no RMD export under data/snapshots/rmd/<date>/; download the "
            "CSV from the RMD welcome page and put it there"
        )
    return found[-1]


def ingest_rmd(db: Path, path: Path, label: str | None) -> None:
    """The RMD export is downloaded by the user; this only loads it. Reloading the same
    snapshot replaces the earlier load."""
    con = connect(db)
    start = time.monotonic()
    report = rmd.load(con, path, load_or_create_key(), label or path.parent.name)
    for name, n in report.items():
        print(f"{name}: {n}")
    print(f"RMD loaded in {time.monotonic() - start:.0f} s")
    con.close()


# Until the main database is writable again (after 2026-12-07), NANP loads into its own file.
NANP_STAGING_DB = DEFAULT_DATA_DIR / "nanp_staging.duckdb"
NANP_FILE = "CoCodeAssignment_Utilized_AllStates_Public.txt"


def _latest_nanp(data_dir: Path) -> Path:
    found = sorted((data_dir / "snapshots" / "nanpa").glob(f"*/{NANP_FILE}"))
    if not found:
        raise FileNotFoundError(
            f"no {NANP_FILE} under data/snapshots/nanpa/<date>/; download it from "
            f"{nanp.URL} and put it there"
        )
    return found[-1]


def ingest_nanp(db: Path, path: Path, label: str | None) -> None:
    """The NANPA file is downloaded by the user; this only loads it. Reloading the same
    snapshot replaces the earlier load."""
    con = connect_nanp(db)
    start = time.monotonic()
    report = nanp.load(con, path, label or path.parent.name)
    for name, n in report.items():
        print(f"{name}: {n}")
    print(f"NANP loaded into {db} in {time.monotonic() - start:.0f} s")
    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", choices=("fcc", "gleif", "rmd", "nanp"))
    parser.add_argument("--path", type=Path, help="rmd/nanp: the file to load (default: newest)")
    parser.add_argument("--label", help="rmd/nanp: snapshot date (default: its folder name)")
    parser.add_argument(
        "--db",
        type=Path,
        help="default: data/teleownermap.duckdb "
        "(nanp: data/nanp_staging.duckdb until the main database is writable)",
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--low-memory", action="store_true", help="for 4 GB machines; slower")
    parser.add_argument("--no-download", action="store_true", help="use the newest downloads")
    args = parser.parse_args()
    if args.db is None:
        main_db = DEFAULT_DATA_DIR / "teleownermap.duckdb"
        args.db = NANP_STAGING_DB if args.source == "nanp" else main_db
    args.db.parent.mkdir(parents=True, exist_ok=True)
    if args.source == "nanp":
        ingest_nanp(args.db, args.path or _latest_nanp(args.data_dir), args.label)
        return
    if args.source == "rmd":
        ingest_rmd(args.db, args.path or _latest_rmd(args.data_dir), args.label)
        return
    run = ingest_fcc if args.source == "fcc" else ingest_gleif
    run(args.db, args.data_dir, low_memory=args.low_memory, download=not args.no_download)


if __name__ == "__main__":
    main()

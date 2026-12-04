"""NANPA Central Office Code assignments (NPA-NXX blocks and their OCNs) into the database.

NANPA publishes which company holds each central office code (NPA-NXX, a block of 10,000
numbers), identified by its Operating Company Number (OCN). The user downloads the
all-states "Utilized" file from NANPA's CO code reports page; it is loaded as one dated
snapshot (docs/decisions.md, 2026-11-23 and 2026-12-03):

- One entity per OCN (`ocn:XXXX`). The name is kept as written (`nanp:name_as_written`)
  and cleaned: "DBA" / "D/B/A" splits it into a legal name and a DBA name (both `name`); a
  trailing two-letter state tag (" - IL") and tags in parentheses ("(UNITED)") move into
  `nanp:name_note`; "S/I/I" names are left whole and flagged (`nanp:name_flag`). NANPA cuts
  names off at 50 characters, so a 50-character name is flagged as possibly cut off.
- OCNs with the same name as written are linked as evidence (`same_name_in_nanpa`, graph
  `none`), never merged.
- Every row goes into `number_blocks`, so a phone number resolves to its code holder.
  Unavailable rows without an OCN keep a null OCN. OCN MULT ("MULTIPLE OCN LISTING") is a
  placeholder: its entity is labeled `nanp_placeholder_name` and left out of matching.
- An OCN names the code holder. Numbers in a pooled code may be held in thousands-blocks by
  other carriers, and ported numbers move to other carriers; neither is in this file.

    python -m teleownermap.ingest nanp [--path TXT] [--label 2026-11-23]
                                       [--db data/nanp_staging.duckdb]
"""

from __future__ import annotations

import csv
import datetime as dt
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from teleownermap.ingest._bulk import bulk_insert
from teleownermap.ingest.download import sha256_file

PARSER_VERSION = "nanpa_co_codes/1"
SOURCE_TYPE = "nanpa_co_codes"
URL = "https://nanpa.com/reports/co-code-reports/cocodes_assign"
NAME_WIDTH = 50  # longest name in the file; NANPA cuts names off here
PLACEHOLDER_NAMES = {"MULTIPLE OCN LISTING"}
PLACEHOLDER_LABEL = "nanp_placeholder_name"
COLUMNS = ("state", "npa_nxx", "ocn", "company", "rate_center", "effective_date", "use",
           "assign_date", "initial_growth", "pooled", "in_service")  # fmt: skip
STATE_CODES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR VI GU AS MP".split()
)
_STATE_TAG = re.compile(r"\s*-\s*([A-Z]{2})[\s-]*$")
_PAREN = re.compile(r"\s*\(([^()]*)\)")
_DBA = re.compile(r"[\s,]+(?:D/B/A|D\.B\.A\.?|DBA)\s+", re.IGNORECASE)
_SII = re.compile(r"\bS/I/I\b", re.IGNORECASE)


def _strip_tags(text: str, notes: list[str]) -> str:
    """Peel trailing state tags (" - VA", "- MT-") and tags in parentheses off one name part,
    appending each to `notes`, until none are left ("VERIZON SOUTH, INC. - VA (CONTEL)")."""
    changed = True
    while changed:
        changed = False
        m = _STATE_TAG.search(text)
        if m and m.group(1) in STATE_CODES:
            notes.append(m.group(1))
            text = text[: m.start()].rstrip(" ,-")
            changed = True
        for m in reversed(list(_PAREN.finditer(text))):
            notes.append(m.group(1).strip())
            text = (text[: m.start()] + text[m.end() :]).strip()
            changed = True
    return text


def parse_name(raw: str) -> dict:
    """Split one NANPA company name. Returns legal name, DBA name (or None), notes (state
    tags and parenthetical tags, in order found) and flags. Tags are stripped from each part
    after the DBA split, since they also sit before "DBA" ("NAVAJO COMM CO INC - AZ DBA ...")."""
    notes: list[str] = []
    text = raw.strip()
    flags = []
    if _SII.search(text):
        flags.append("S/I/I in name (meaning to check); not split")
        parts = [text]
    else:
        parts = _DBA.split(text, maxsplit=1)
    parts = [_strip_tags(part, notes).strip(" ,") for part in parts]
    legal = parts[0]
    dba = parts[1] if len(parts) > 1 else None
    if len(raw.strip()) >= NAME_WIDTH:
        flags.append(f"possibly cut off at {NAME_WIDTH} characters")
    return {"legal": legal or None, "dba": dba or None, "notes": notes, "flags": flags}


def _date(value: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(value, "%m/%d/%Y").date() if value else None
    except ValueError:
        return None


def read_rows(path: Path) -> tuple[str | None, list[dict[str, str]]]:
    """(file date from the header, rows). The header's last cell is "File Updated MM/DD/YYYY",
    not a column; values are tab-separated and padded with spaces."""
    with Path(path).open(newline="", encoding="latin-1") as f:
        reader = csv.reader(f, delimiter="\t")
        header = [h.strip() for h in next(reader)]
        m = re.search(r"File Updated (\d\d/\d\d/\d{4})", " ".join(header))
        rows = []
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if len(cells) != len(COLUMNS):
                raise ValueError(f"row {len(rows) + 1}: {len(cells)} cells, expected 11")
            rows.append({k: v.strip() for k, v in zip(COLUMNS, cells, strict=True)})
    updated = _date(m.group(1)) if m else None
    return (updated.isoformat() if updated else None), rows


class _Loader:
    def __init__(self, source_id: str):
        self.source_id = source_id
        self.tables: dict[str, list[dict]] = defaultdict(list)
        self.ocns: dict[str, str] = {}  # OCN -> entity_id
        self.by_name: dict[str, list[str]] = defaultdict(list)
        self.report = {"rows": 0, "rows_without_ocn": 0, "ocns": 0, "placeholder_ocns": 0,
                       "dba_names": 0, "names_with_notes": 0, "names_flagged": 0,
                       "same_name_links": 0}  # fmt: skip

    def attr(self, entity_id: str, name: str, value, rid: str) -> None:
        if value is None:
            return
        n = len(self.tables["attributes"])
        self.tables["attributes"].append({"attribute_id": f"{rid}/attr{n}",
                                          "entity_id": entity_id, "name": name, "value": value,
                                          "record_id": rid})  # fmt: skip

    def new_ocn(self, ocn: str, company: str, rid: str) -> str:
        entity_id = f"ocn:{ocn}"
        self.ocns[ocn] = entity_id
        self.report["ocns"] += 1
        placeholder = company.upper() in PLACEHOLDER_NAMES
        labels = [PLACEHOLDER_LABEL] if placeholder else None
        self.tables["entities"].append(
            {"entity_id": entity_id, "entity_type": "company", "labels": labels}
        )
        self.tables["identifiers"].append(
            {"entity_id": entity_id, "scheme": "OCN", "value": ocn, "record_id": rid}
        )
        self.attr(entity_id, "nanp:name_as_written", company or None, rid)
        if placeholder:
            self.report["placeholder_ocns"] += 1
            return entity_id
        if company:
            p = parse_name(company)
            self.attr(entity_id, "name", p["legal"], rid)
            if p["dba"]:
                self.attr(entity_id, "name", p["dba"], rid)
                self.report["dba_names"] += 1
            if p["notes"]:
                self.attr(entity_id, "nanp:name_note", "; ".join(p["notes"]), rid)
                self.report["names_with_notes"] += 1
            for flag in p["flags"]:
                self.attr(entity_id, "nanp:name_flag", flag, rid)
            self.report["names_flagged"] += bool(p["flags"])
            self.by_name[company].append(entity_id)
        return entity_id

    def row(self, n: int, r: dict[str, str]) -> None:
        rid = f"{self.source_id}:row{n}"
        self.tables["records"].append({"record_id": rid, "source_id": self.source_id,
                                       "locator": f"row {n} ({r['npa_nxx']})", "raw": r,
                                       "parser_version": PARSER_VERSION})  # fmt: skip
        self.report["rows"] += 1
        ocn = r["ocn"] or None
        entity_id = None
        if ocn:
            entity_id = self.ocns.get(ocn) or self.new_ocn(ocn, r["company"], rid)
            self.tables["entity_records"].append({"entity_id": entity_id, "record_id": rid})
        else:
            self.report["rows_without_ocn"] += 1
        npa, _, nxx = r["npa_nxx"].partition("-")
        self.tables["number_blocks"].append({
            "npa_nxx": r["npa_nxx"], "npa": npa, "nxx": nxx, "state": r["state"] or None,
            "ocn": ocn, "entity_id": entity_id, "company_as_written": r["company"] or None,
            "rate_center": r["rate_center"] or None,
            "effective_date": _date(r["effective_date"]), "use": r["use"] or None,
            "assign_date": _date(r["assign_date"]),
            "initial_growth": r["initial_growth"] or None,
            "pooled": {"Y": True, "N": False}.get(r["pooled"]),
            "in_service": {"Yes": True, "No": False}.get(r["in_service"]),
            "source_id": self.source_id, "record_id": rid})  # fmt: skip

    def same_name_links(self) -> None:
        """Pairwise "same name" evidence between OCNs whose names are identical as written."""
        for name, ids in self.by_name.items():
            for i, a in enumerate(ids):
                for b in ids[i + 1 :]:
                    self.tables["relationships"].append({
                        "rel_id": f"{self.source_id}/same_name:{a}>{b}", "interested_party_id": a,
                        "subject_entity_id": b, "interest_type": "same_name_in_nanpa",
                        "graph": "none", "title_as_written": name, "basis": "inferred",
                        "assertion_status": "found", "labels": ["nanp_same_name"]})  # fmt: skip
                    self.report["same_name_links"] += 1


def delete_source(con: duckdb.DuckDBPyConnection, source_id: str) -> None:
    """Remove an earlier load of this snapshot. OCN entities are removed only when nothing
    else still describes or references them."""
    recs = "SELECT record_id FROM records WHERE source_id = ?"
    con.execute("CREATE TEMP TABLE IF NOT EXISTS _nanp_drop (entity_id VARCHAR)")
    con.execute("DELETE FROM _nanp_drop")
    con.execute(
        f"INSERT INTO _nanp_drop SELECT DISTINCT entity_id FROM entity_records "
        f"WHERE record_id IN ({recs})",
        [source_id],
    )
    con.execute("DELETE FROM number_blocks WHERE source_id = ?", [source_id])
    con.execute("DELETE FROM relationships WHERE rel_id LIKE ? || '/same_name:%'", [source_id])
    for table in ("attributes", "identifiers", "entity_records"):
        con.execute(f"DELETE FROM {table} WHERE record_id IN ({recs})", [source_id])
    for table, col in (("entity_records", "entity_id"), ("relationships", "interested_party_id"),
                       ("relationships", "subject_entity_id"), ("identifiers", "entity_id"),
                       ("attributes", "entity_id"), ("events", "entity_id"),
                       ("match_links", "entity_a"), ("match_links", "entity_b")):  # fmt: skip
        con.execute(
            f"DELETE FROM _nanp_drop WHERE entity_id IN "
            f"(SELECT t.{col} FROM {table} t JOIN _nanp_drop d ON t.{col} = d.entity_id)"
        )
    con.execute("DELETE FROM entities WHERE entity_id IN (SELECT entity_id FROM _nanp_drop)")
    con.execute("DELETE FROM records WHERE source_id = ?", [source_id])
    con.execute("DELETE FROM sources WHERE source_id = ?", [source_id])


def load(con: duckdb.DuckDBPyConnection, path: Path, label: str | None = None) -> dict[str, int]:
    """Load (or reload, replacing the earlier load of the same snapshot) a NANPA file."""
    path = Path(path)
    file_date, rows = read_rows(path)
    label = label or file_date or dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
    source_id = f"{SOURCE_TYPE}/{label}/{path.stem}"
    delete_source(con, source_id)
    con.execute(
        "INSERT INTO sources (source_id, source_type, publisher, title, url, retrieved_at, "
        "sha256, license, snapshot_label, local_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [source_id, SOURCE_TYPE, "North American Numbering Plan Administrator (NANPA)",
         f"Central Office Code assignments, utilized codes ({path.name}; file updated "
         f"{file_date or 'unknown'})", URL,
         dt.datetime.fromtimestamp(path.stat().st_mtime), sha256_file(path),
         "NANPA public report; downloaded by the user", label, str(path)],
    )  # fmt: skip
    loader = _Loader(source_id)
    for n, r in enumerate(rows, start=1):
        loader.row(n, r)
    loader.same_name_links()
    bulk_insert(con, "records", loader.tables["records"])
    bulk_insert(con, "entities", loader.tables["entities"], or_ignore=True)
    for table in ("entity_records", "identifiers", "attributes", "relationships",
                  "number_blocks"):  # fmt: skip
        bulk_insert(con, table, loader.tables[table])
    return loader.report

"""FCC Robocall Mitigation Database (RMD) CSV export into the statement tables.

The RMD lists every voice provider (including VoIP, gateway and foreign providers) that
certified its robocall mitigation to the FCC. The user downloads the CSV export from the
RMD welcome page; it is loaded as one dated snapshot (docs/decisions.md):

- Each filing attaches to the entity with the same FRN (records sharing an FRN are one
  entity, as for FCC's bulk files); a filing without an FRN is its own entity.
- Business, other DBA and previous DBA names are stored as `name` attributes; previous
  ones are marked ended (`valid_to_status = 'ended'`).
- Each "other FRN" the filer lists becomes a `self_reported_same_company` link (graph
  `none`): evidence only, never a merge.
- The robocall mitigation contact person keeps their name and title, as a contact role
  (not an owner). Their phone and address are stored only as keyed hashes; the contact
  phone hash is also put on the provider, so providers sharing it show up as "shares
  contact details". The business address is kept as written (it's a company's address).
- Foreign status, country, STIR/SHAKEN implementation, provider types and dates are
  attributes named `rmd:...`.
- Parents and affiliates appear only on each filing's web page, not in the export, so
  they aren't loaded.

    python -m teleownermap.ingest rmd [path to the CSV] [--label 2026-11-23]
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
from teleownermap.ingest.hashing import hash_address, hash_value, standardize_phone

PARSER_VERSION = "rmd_csv/1"
SOURCE_TYPE = "fcc_rmd"
EMPTY = {"", "none", "n/a", "na", "-", "null"}
# Contact fields never stored as written (hashed instead).
REDACTED = ("contact_telephone_number", "contact_phone_extension", "contact_business_address")
FLAGS = {
    "foreign_voice_provider": "rmd:foreign_provider",
    "country": "rmd:country",
    "implementation": "rmd:implementation",
    "voice_service_provider_choice": "rmd:voice_service_provider",
    "gateway_provider_choice": "rmd:gateway_provider",
    "intermediate_provider_choice": "rmd:intermediate_provider",
    "last_updated": "rmd:last_updated",
    "last_recertified": "rmd:last_recertified",
    "filing_url": "rmd:filing_url",
}
_US_LAST_LINE = re.compile(
    r"^(?P<city>.*?)[,\s]+(?P<state>[A-Za-z]{2})\.?\s+(?P<zip>\d{5}(?:-\d{4})?)$"
)
_FRN_TOKEN = re.compile(r"\d[\d\- ]{8,16}\d")


def clean(value: str | None) -> str | None:
    value = (value or "").replace("\x00", "").strip()
    return None if value.lower() in EMPTY else value


def split_names(value: str | None) -> list[str]:
    """DBA lists are separated by line breaks or semicolons. Commas are left alone, since
    they also appear inside names ("Vonage Business Solutions, Inc.")."""
    value = clean(value)
    if not value:
        return []
    parts = [p.strip(" ,;\t") for p in re.split(r"[\r\n;]+", value)]
    return list(dict.fromkeys(p for p in parts if clean(p)))


def other_frns(value: str | None, own: str | None) -> list[tuple[str, str]]:
    """(FRN, the text line it came from) for each 10-digit FRN listed; dashes and spaces
    inside a number are ignored ("0004-3210-06"). FRNs are assigned in sequence and all
    start with "00" today, so other 10-digit numbers (phone numbers) are skipped, as is the
    filer's own FRN."""
    value = clean(value)
    if not value:
        return []
    out: dict[str, str] = {}
    for line in re.split(r"[\r\n;]+", value):
        for token in _FRN_TOKEN.findall(line):
            digits = re.sub(r"\D", "", token)
            if len(digits) == 10 and digits.startswith("00") and digits != own:
                out.setdefault(digits, line.strip())
    return list(out.items())


def parse_address(text: str | None) -> dict[str, str | None]:
    """Split the export's multi-line address. A US-style last line ("City ST 12345") gives
    city, state and ZIP; anything else stays in the street lines with no city or ZIP."""
    lines = [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]
    if not lines:
        return {"street": None, "street2": None, "city": None, "state": None, "zip": None}
    m = _US_LAST_LINE.match(lines[-1])
    if m:
        street = lines[:-1]
        return {"street": street[0] if street else None,
                "street2": " ".join(street[1:]) or None, "city": m["city"].strip(" ,") or None,
                "state": m["state"].upper(), "zip": m["zip"]}  # fmt: skip
    return {"street": lines[0], "street2": " ".join(lines[1:]) or None, "city": None,
            "state": None, "zip": None}  # fmt: skip


def _date(value: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value) if value else None
    except ValueError:
        return None


class _Loader:
    def __init__(self, source_id: str, key: bytes):
        self.source_id = source_id
        self.key = key
        self.tables: dict[str, list[dict]] = defaultdict(list)
        self.entities: dict[str, str] = {}
        self.providers: set[str] = set()
        self.report = {"filings": 0, "no_frn": 0, "other_frn_links": 0, "contacts": 0,
                       "names": 0, "previous_names": 0}  # fmt: skip

    def entity(self, entity_id: str, etype: str, rid: str, frn: str | None = None) -> str:
        self.entities.setdefault(entity_id, etype)
        self.tables["entity_records"].append({"entity_id": entity_id, "record_id": rid})
        if frn:
            self.tables["identifiers"].append(
                {"entity_id": entity_id, "scheme": "FRN", "value": frn, "record_id": rid}
            )
        return entity_id

    def attr(self, entity_id: str, name: str, value, rid: str, **extra) -> None:
        if value is None and not extra.get("is_sensitive"):
            return
        n = len(self.tables["attributes"])
        self.tables["attributes"].append({"attribute_id": f"{rid}/attr{n}", "entity_id": entity_id,
                                          "name": name, "value": value, "record_id": rid,
                                          "is_sensitive": False, **extra})  # fmt: skip

    def address(self, entity_id: str, rid: str, text: str | None, country: str | None,
                person: bool) -> None:  # fmt: skip
        a = parse_address(text)
        if not any(a.values()):
            return
        h = hash_address(self.key, street=a["street"], street2=a["street2"], city=a["city"],
                         state=a["state"], zip_code=a["zip"], country=country)  # fmt: skip
        plain = ", ".join(ln.strip() for ln in (text or "").splitlines() if ln.strip())
        self.attr(entity_id, "address", None if person else plain, rid, is_sensitive=person,
                  hmac_full=h.full, hmac_zip=h.zip, hmac_city=h.city)  # fmt: skip
        if person:
            self.attr(entity_id, "address_state", a["state"], rid)
            self.attr(entity_id, "address_country", country, rid)

    def filing(self, n: int, f: dict[str, str | None]) -> None:
        rid = f"{self.source_id}:row{n}"
        raw = {k: (None if k in REDACTED else v) for k, v in f.items()}
        raw["redacted"] = [k for k in REDACTED if clean(f.get(k))]
        self.tables["records"].append({"record_id": rid, "source_id": self.source_id,
                                       "locator": f"row {n} ({f.get('number')})", "raw": raw,
                                       "parser_version": PARSER_VERSION})  # fmt: skip
        self.report["filings"] += 1
        frn = clean(f.get("frn"))
        if frn and not re.fullmatch(r"\d{10}", frn):
            frn = None
        if not frn:
            self.report["no_frn"] += 1
        provider = self.entity(f"frn:{frn}" if frn else rid, "company", rid, frn)
        self.providers.add(provider)
        if clean(f.get("number")):
            self.tables["identifiers"].append({"entity_id": provider, "scheme": "RMD",
                                               "value": f["number"], "record_id": rid})  # fmt: skip
        if clean(f.get("business_name")):
            self.attr(provider, "name", clean(f["business_name"]), rid)
            self.report["names"] += 1
        for name in split_names(f.get("other_dba_names")):
            self.attr(provider, "name", name, rid)
            self.report["names"] += 1
        for name in split_names(f.get("previous_dba_names")):
            self.attr(provider, "name", name, rid, valid_to_status="ended")
            self.report["previous_names"] += 1
        country = clean(f.get("country"))
        self.address(provider, rid, f.get("business_address"), country, person=False)
        for col, name in FLAGS.items():
            self.attr(provider, name, clean(f.get(col)), rid)
        updated = _date(clean(f.get("last_updated")))
        if updated:
            self.tables["events"].append({"event_id": f"{rid}/updated", "entity_id": provider,
                                          "event_type": "rmd_filing_updated", "date": updated,
                                          "precision": "day", "record_id": rid})  # fmt: skip

        for other, line in other_frns(f.get("other_frns"), frn):
            party = self.entity(f"frn:{other}", "unclassified", rid, other)
            self.tables["relationships"].append({
                "rel_id": f"{rid}/other_frn:{other}", "interested_party_id": party,
                "subject_entity_id": provider, "interest_type": "self_reported_same_company",
                "graph": "none", "title_as_written": line[:300], "basis": "documented",
                "assertion_status": "stated", "labels": ["rmd_other_frn", "self_reported"],
                "record_id": rid})  # fmt: skip
            self.report["other_frn_links"] += 1

        contact_name = clean(f.get("robocall_mitigation_contact_name"))
        phone = standardize_phone(clean(f.get("contact_telephone_number")))
        phone_hash = hash_value(self.key, "phone", phone) if phone else None
        if phone_hash:  # on the provider too, so shared phones link providers
            self.attr(provider, "phone", None, rid, is_sensitive=True, hmac_full=phone_hash)
        if contact_name or phone_hash:
            contact = self.entity(f"{rid}/contact", "person", rid)
            self.attr(contact, "name", contact_name, rid)
            self.attr(contact, "title", clean(f.get("contact_title")), rid)
            self.attr(contact, "department", clean(f.get("contact_department")), rid)
            if phone_hash:
                self.attr(contact, "phone", None, rid, is_sensitive=True, hmac_full=phone_hash)
            self.address(contact, rid, f.get("contact_business_address"),
                         clean(f.get("contact_country")), person=True)  # fmt: skip
            self.tables["relationships"].append({
                "rel_id": f"{rid}/contact", "interested_party_id": contact,
                "subject_entity_id": provider, "interest_type": "robocall_mitigation_contact",
                "graph": "none", "title_as_written": clean(f.get("contact_title")),
                "role_class": "(contact)", "basis": "documented", "assertion_status": "stated",
                "filing_date": updated, "labels": ["rmd_contact"], "record_id": rid})  # fmt: skip
            self.report["contacts"] += 1


def delete_source(con: duckdb.DuckDBPyConnection, source_id: str) -> None:
    """Remove a previous load of this snapshot. One statement at a time: DuckDB can't delete
    a row and rows referencing it inside one transaction. Entities are removed only when no
    other source still describes or references them. The candidates are kept in a small
    table until they're gone, so a reload interrupted partway finishes the cleanup next time."""
    recs = "SELECT record_id FROM records WHERE source_id = ?"
    con.execute("CREATE TABLE IF NOT EXISTS _rmd_drop (entity_id VARCHAR)")
    con.execute(
        f"INSERT INTO _rmd_drop SELECT DISTINCT entity_id FROM entity_records "
        f"WHERE record_id IN ({recs})",
        [source_id],
    )
    for table in ("relationships", "attributes", "identifiers", "events", "entity_records"):
        con.execute(f"DELETE FROM {table} WHERE record_id IN ({recs})", [source_id])
    # Narrow the candidates step by step (NOT IN over the big tables runs out of memory).
    for table, col in (("entity_records", "entity_id"),
                       ("relationships", "interested_party_id"),
                       ("relationships", "subject_entity_id"),
                       ("identifiers", "entity_id"), ("attributes", "entity_id"),
                       ("events", "entity_id"),
                       ("match_links", "entity_a"), ("match_links", "entity_b"),
                       ("frn_name_conflicts", "entity_id")):  # fmt: skip
        con.execute(
            f"DELETE FROM _rmd_drop WHERE entity_id IN "
            f"(SELECT t.{col} FROM {table} t JOIN _rmd_drop d ON t.{col} = d.entity_id)"
        )
    con.execute("DELETE FROM entities WHERE entity_id IN (SELECT entity_id FROM _rmd_drop)")
    con.execute("DELETE FROM _rmd_drop")
    con.execute("DELETE FROM records WHERE source_id = ?", [source_id])
    con.execute("DELETE FROM sources WHERE source_id = ?", [source_id])


def load(con: duckdb.DuckDBPyConnection, path: Path, key: bytes,
         label: str | None = None) -> dict[str, int]:  # fmt: skip
    """Load (or reload, replacing the earlier load of the same snapshot) the RMD export."""
    path = Path(path)
    label = label or dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
    source_id = f"{SOURCE_TYPE}/{label}/{path.stem}"
    delete_source(con, source_id)
    con.execute(
        "INSERT INTO sources (source_id, source_type, publisher, title, url, retrieved_at, "
        "sha256, license, snapshot_label, local_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [source_id, SOURCE_TYPE, "Federal Communications Commission",
         "Robocall Mitigation Database (CSV export of all filings)",
         "https://fccprod.servicenowservices.com/rmd?id=rmd_welcome",
         dt.datetime.fromtimestamp(path.stat().st_mtime), sha256_file(path),
         "FCC public filings; downloaded by the user", label, str(path)],
    )  # fmt: skip
    loader = _Loader(source_id, key)
    with path.open(newline="", encoding="utf-8-sig") as f:
        for n, row in enumerate(csv.DictReader(f), start=1):
            loader.filing(n, row)
    existing = {e for (e,) in con.execute(
        "SELECT entity_id FROM entities WHERE list_contains(?, entity_id)",
        [list(loader.entities)]).fetchall()}  # fmt: skip
    bulk_insert(con, "records", loader.tables["records"])
    bulk_insert(con, "entities", [{"entity_id": e, "entity_type": t}
                                  for e, t in loader.entities.items()], or_ignore=True)  # fmt: skip
    for table in ("entity_records", "identifiers", "attributes", "relationships", "events"):
        bulk_insert(con, table, loader.tables[table])
    others = {e for e in loader.entities if e.startswith("frn:")} - loader.providers
    loader.report["providers_reused"] = len(existing & loader.providers)
    loader.report["providers_new"] = len(loader.providers - existing)
    loader.report["other_frn_entities_reused"] = len(existing & others)
    loader.report["other_frn_entities_new"] = len(others - existing)
    return loader.report

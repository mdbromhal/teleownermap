"""Who holds a phone number? Look up its NANP code (area code + prefix) in the NANP staging file.

Only the first six digits (NPA-NXX) are used: NANPA assigns numbers in blocks of 10,000, so
the answer is the company that holds the block, not the subscriber. Shown for the block:
state, rate center, assignment status, pooled and in-service flags; for its code holder
(OCN): the name as NANPA writes it, other OCNs with the same name, and the "possibly
same" FCC/RMD/GLEIF candidates from the NANP-only matching run, each labeled unverified with
its score. Names of candidates come from the main database, opened read-only. Contact
details and hashes are never shown.

    python -m teleownermap.matching.nanp lookup 919-555-0142
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap.matching.nanp import clean
from teleownermap.schema import sql_path

POOLED_NOTE = (
    "Pooled code: blocks of 1,000 numbers within it may be held by other carriers "
    "(pooling data not imported)."
)
PORTING_NOTE = (
    "A number may have been ported to another carrier, and the code holder is not "
    "necessarily the provider that makes calls from it."
)
NAMES_SHOWN = 3


def npa_nxx(number: str) -> str:
    """'NPA-NXX' from a phone number in any common format ("(919) 555-0142",
    "+1 919 555 0142", "919555", "919-555"). Raises ValueError if it isn't a NANP number."""
    digits = re.sub(r"\D", "", number)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 7:
        raise ValueError(f"seven digits have no area code: {number!r}")
    if len(digits) not in (6, 10):
        raise ValueError(f"not a NANP phone number: {number!r}")
    npa, nxx = digits[:3], digits[3:6]
    if npa[0] in "01" or nxx[0] in "01":
        raise ValueError(f"area code and prefix can't start with 0 or 1: {number!r}")
    return f"{npa}-{nxx}"


@dataclass
class Candidate:
    rank: int
    entity_id: str
    source: str  # "FRN" or "GLEIF (LEI)"
    score: float
    names: list[str]
    matched_on: str  # cleaned names of the best-scoring pair, "A vs B"
    rmd_filer: bool | None = None


@dataclass
class Lookup:
    number: str
    npa_nxx: str
    found: bool
    state: str | None = None
    rate_center: str | None = None
    use: str | None = None
    pooled: bool | None = None
    in_service: bool | None = None
    assign_date: str | None = None
    ocn: str | None = None
    entity_id: str | None = None
    name_as_written: str | None = None
    placeholder: bool = False
    same_name_ocns: list[str] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    snapshot: str | None = None
    notes: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        if not self.found:
            return (f"{self.npa_nxx}: not in the NANPA snapshot ({self.snapshot or 'none loaded'})."
                    " It may be unassigned, or assigned after the snapshot.")  # fmt: skip
        flag = {True: "yes", False: "no", None: "not stated"}
        use = {"AS": "assigned", "UA": "unavailable for assignment"}.get(self.use or "", self.use)
        lines = [
            f"{self.npa_nxx} (from {self.number}), NANPA snapshot {self.snapshot}",
            f"  State: {self.state or '-'}   Rate center: {self.rate_center or '-'}",
            f"  Status: {use}   In service: {flag[self.in_service]}   "
            f"Pooled: {flag[self.pooled]}   Assigned: {self.assign_date or 'not stated'}",
        ]
        if not self.ocn:
            lines.append("  Code holder: none listed (unavailable code)")
        else:
            lines.append(f'  Code holder: OCN {self.ocn}, "{self.name_as_written}"')
            if self.placeholder:
                lines.append("    (placeholder name, not a company: not matched)")
            if self.same_name_ocns:
                lines.append("    Same name as OCNs " + ", ".join(self.same_name_ocns)
                             + " (same name only, not linked or merged)")  # fmt: skip
            if self.candidates:
                lines.append("  Possibly same (unverified, name match only):")
                for c in self.candidates:
                    rmd = " (files in the RMD)" if c.rmd_filer else ""
                    names = "; ".join(c.names[:NAMES_SHOWN]) if c.names else "(no name found)"
                    if len(c.names) > NAMES_SHOWN:
                        names += f" (+{len(c.names) - NAMES_SHOWN} more)"
                    lines.append(f"    {c.rank}. {c.entity_id}{rmd}, score {c.score:.2f}: {names}")
                    lines.append(f"       matched on {c.matched_on}")
            elif not self.placeholder:
                lines.append("  Possibly same: no candidates (or matching not run)")
        lines += [f"  Note: {n}" for n in self.notes]
        return "\n".join(lines)


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    return bool(con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE database_name = current_database() "
        "AND table_name = ?", [table]).fetchone()[0])  # fmt: skip


def lookup(con: duckdb.DuckDBPyConnection, number: str, *, main_attached: bool = False) -> Lookup:
    """Look up a number on a staging connection. With `main_attached` (the main database
    attached read-only as `m`), candidate names and RMD status are filled in."""
    code = npa_nxx(number)
    snap = con.execute(
        "SELECT source_id, snapshot_label FROM sources WHERE source_type = 'nanpa_co_codes' "
        "ORDER BY snapshot_label DESC LIMIT 1"
    ).fetchone()
    if not snap:
        return Lookup(number, code, found=False)
    row = con.execute(
        "SELECT state, rate_center, use, pooled, in_service, assign_date, ocn, entity_id, "
        "company_as_written FROM number_blocks WHERE source_id = ? AND npa_nxx = ?",
        [snap[0], code],
    ).fetchone()
    if not row:
        return Lookup(number, code, found=False, snapshot=snap[1])
    r = Lookup(number, code, True, state=row[0], rate_center=row[1], use=row[2], pooled=row[3],
               in_service=row[4], assign_date=row[5].isoformat() if row[5] else None,
               ocn=row[6], entity_id=row[7], name_as_written=row[8],
               snapshot=snap[1])  # fmt: skip
    if r.pooled:
        r.notes.append(POOLED_NOTE)
    if not r.entity_id:
        return r
    r.notes.append(PORTING_NOTE)
    labels = con.execute(
        "SELECT labels FROM entities WHERE entity_id = ?", [r.entity_id]
    ).fetchone()
    r.placeholder = bool(labels and labels[0] and "nanp_placeholder_name" in labels[0])
    r.same_name_ocns = sorted(
        o[4:] for (o,) in con.execute(
            "SELECT CASE WHEN interested_party_id = $e THEN subject_entity_id "
            "ELSE interested_party_id END FROM relationships "
            "WHERE interest_type = 'same_name_in_nanpa' "
            "AND $e IN (interested_party_id, subject_entity_id)", {"e": r.entity_id}).fetchall()
    )  # fmt: skip
    if not _has(con, "nanp_match_links"):
        return r
    for rank, b, source_b, score, name_a, name_b in con.execute(
        "SELECT rank, entity_b, source_b, score, name_a, name_b FROM nanp_match_links "
        "WHERE entity_a = ? ORDER BY rank", [r.entity_id]).fetchall():  # fmt: skip
        c = Candidate(rank, b, "GLEIF (LEI)" if source_b == "gleif" else "FRN", score, [],
                      f"{name_a} vs {name_b}")  # fmt: skip
        if main_attached:
            if source_b == "gleif":
                c.names = [n for (n,) in con.execute(
                    "SELECT legal_name FROM m.gleif_entities WHERE lei = ? "
                    "ORDER BY source_id DESC LIMIT 1", [b[4:]]).fetchall() if n]  # fmt: skip
            else:
                names = [n for (n,) in con.execute(
                    "SELECT DISTINCT value FROM m.attributes WHERE entity_id = ? "
                    "AND name = 'name' AND value IS NOT NULL ORDER BY value",
                    [b]).fetchall()]  # fmt: skip
                # Names that clean to the matched name first, so the reason for the match shows.
                c.names = sorted(names, key=lambda n: clean(n)[0] != name_b)
                c.rmd_filer = con.execute(
                    "SELECT count(*) > 0 FROM m.identifiers WHERE entity_id = ? AND scheme = 'RMD'",
                    [b]).fetchone()[0]  # fmt: skip
        r.candidates.append(c)
    return r


def lookup_numbers(numbers: list[str], staging: Path, main: Path | None) -> list[Lookup]:
    """Open the staging file read-only (and the main database, if it exists, read-only)."""
    if not Path(staging).exists():
        raise SystemExit(f"{staging} not found; run `python -m teleownermap.ingest nanp` first")
    con = duckdb.connect(str(staging), read_only=True)
    attached = False
    if main and Path(main).exists():
        con.execute(f"ATTACH {sql_path(main)} AS m (READ_ONLY)")
        attached = True
    try:
        return [lookup(con, n, main_attached=attached) for n in numbers]
    finally:
        con.close()

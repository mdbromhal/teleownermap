"""Library API: find licensees, companies and people, and see what the data says about them.

    from teleownermap import api
    con = api.open_db()                      # read-only
    hits = api.find_entity(con, "northstar wireless")
    hits = api.find_entity(con, "0024288620")   # an FRN, LEI or RMD number works too
    people = api.find_person(con, "muleta")
    print(api.describe(con, hits[0].entity_ids[0]))
    print(api.ownership(con, hits[0].entity_ids[0], "2026-10-25"))  # all three views

Choices (docs/decisions.md, 2026-11-30):
- Search covers every entity, each labeled with what it is (FRN holder, RMD provider,
  GLEIF company, or named only in a filing record), so owners and officers that appear
  only inside filings can still be found.
- A name hit must contain every word of the query (after the same cleaning entity matching
  uses: romanized, uppercased, punctuation removed). Exact matches come first, then by
  Jaro-Winkler similarity; there is no hidden similarity cutoff.
- People are shown with their roles, state and country only. No contact detail or hash
  value is ever returned.
- Entities named only in a filing record get one entity per record. Hits with the same
  cleaned name, type and kind are grouped into one result listing every entity ID; this is
  display only: they are not linked or merged, and the result says "same name only".
- Each entity is shown under its newest dated name, typos included; when its names are
  undated, under the name on the most records (2026-12-04), then alphabetical.

Nothing here writes to the database.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap.matching.names import normalize_person

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "teleownermap.duckdb"
UNVERIFIED_LABEL = "Possible match, unverified"
NAME_ATTRS = ("name", "other_name_1", "other_name_2", "other_name_3", "other_name_4",
              "other_name_5")  # fmt: skip
LOCATION_ATTRS = ("address_state", "address_country", "rmd:country", "jurisdiction")
MAX_CANDIDATES = 1_000_000  # (entity, name) rows read before word filtering; protects memory

_FRN = re.compile(r"^(?:FRN:?)?\s*(\d{1,10})$", re.I)
_LEI = re.compile(r"^(?:LEI:?)?\s*([A-Z0-9]{18}\d{2})$", re.I)
_RMD = re.compile(r"^(RMD\d+)$", re.I)


@dataclass
class Hit:
    """One search result. `entity_ids` has more than one ID only for grouped filing-record
    entities that share a name (same name only; not linked)."""

    name: str
    entity_type: str
    kind: str
    entity_ids: list[str]
    identifiers: dict[str, str] = field(default_factory=dict)
    matched_name: str | None = None
    note: str | None = None
    summary: list[str] = field(default_factory=list)
    """For people: state/country and a few roles (see `describe` for all)."""

    def __str__(self) -> str:
        ids = ", ".join(f"{k} {v}" for k, v in self.identifiers.items())
        head = f"{self.name}  [{self.entity_type}; {self.kind}{'; ' + ids if ids else ''}]"
        lines = [head]
        if self.matched_name and self.matched_name != self.name:
            lines.append(f"  matched name: {self.matched_name}")
        if len(self.entity_ids) == 1:
            lines.append(f"  id: {self.entity_ids[0]}")
        elif self.entity_ids:
            lines.append(f"  ids ({len(self.entity_ids)}): {', '.join(self.entity_ids[:5])}"
                         + (" ..." if len(self.entity_ids) > 5 else ""))  # fmt: skip
        if self.note:
            lines.append(f"  note: {self.note}")
        lines.extend(f"  {s}" for s in self.summary)
        return "\n".join(lines)


@dataclass
class Role:
    """One statement linking the entity to something: what it is, to whom, and the source."""

    role: str
    direction: str  # "holds" (entity is the interested party) or "held by"
    other: str
    other_id: str | None
    title: str | None
    share: str | None
    status: str
    basis: str
    date: str | None
    record_id: str | None


@dataclass
class Candidate:
    """A stored "possibly same" match candidate. Never a merge."""

    other_id: str
    other_name: str
    score: float
    rank: int | None
    label: str
    match_id: str | None = None  # for recording a review (teleownermap.review)


@dataclass
class Description:
    entity_id: str
    entity_type: str
    kind: str
    names: list[str]
    identifiers: dict[str, list[str]]
    location: dict[str, list[str]]
    roles: list[Role]
    licenses: list[tuple[str | None, str | None, str | None]]
    license_count: int
    candidates: list[Candidate]
    flags: list[str]

    def __str__(self) -> str:
        out = [f"{self.names[0] if self.names else self.entity_id}",
               f"  id: {self.entity_id}  [{self.entity_type}; {self.kind}]"]  # fmt: skip
        if len(self.names) > 1:
            out.append("  other names: " + "; ".join(self.names[1:]))
        for scheme, vals in self.identifiers.items():
            out.append(f"  {scheme}: {', '.join(vals)}")
        for name, vals in self.location.items():
            out.append(f"  {name}: {', '.join(vals)}")
        for f in self.flags:
            out.append(f"  flag: {f}")
        if self.license_count:
            shown = ", ".join(f"{c or '?'} ({s or '?'}, {st or '?'})" for c, s, st in self.licenses)
            out.append(f"  licenses held: {self.license_count} (e.g. {shown})")
        if self.roles:
            out.append(f"  statements ({len(self.roles)}):")
            for r in self.roles:
                extra = "; ".join(x for x in (r.title, r.share, r.status, r.basis, r.date) if x)
                out.append(f"    {r.direction} {r.role}: {r.other} ({extra}) [{r.record_id}]")
        if self.candidates:
            out.append("  possibly same (not merged):")
            for c in self.candidates:
                rank = f"rank {c.rank}, " if c.rank is not None else ""
                out.append(
                    f"    {c.other_name} [{c.other_id}] {rank}score {c.score:.3f}: {c.label}"
                )
        return "\n".join(out)


def open_db(path: str | Path = DEFAULT_DB, *, read_only: bool = True) -> duckdb.DuckDBPyConnection:
    """Open the database read-only (default), so searching never blocks or changes anything.
    `read_only=False` only for recording reviews (`teleownermap.review`, web app --reviews)."""
    con = duckdb.connect(str(path), read_only=read_only)
    con.execute("SET memory_limit = '1GB'")
    return con


def _words(text: str) -> list[str]:
    """The cleaning entity matching uses (romanize, uppercase, drop punctuation), as words."""
    return (normalize_person(text) or "").split()


def _kind(con, entity_id: str) -> str:
    if entity_id.startswith("planted:"):
        return "planted (synthetic test data)"
    if entity_id.startswith("lei:"):
        return "GLEIF company"
    if entity_id.startswith("frn:"):
        rmd = con.execute(
            "SELECT 1 FROM identifiers WHERE entity_id = ? AND scheme = 'RMD' LIMIT 1",
            [entity_id],
        ).fetchone()
        return "FRN holder, RMD provider" if rmd else "FRN holder"
    return "named in a filing record (no FRN of its own)"


# Which name to show (decisions 2026-11-30 and 2026-12-04): the newest dated name, typos
# included; among undated names, the one on the most records; then alphabetical.
NAME_ORDER = "max(valid_from) DESC NULLS LAST, count(*) DESC, value"


def _display_name(con, entity_id: str) -> str:
    row = con.execute(
        "SELECT value FROM attributes WHERE entity_id = ? AND name = 'name' AND value IS NOT NULL "
        f"GROUP BY value ORDER BY {NAME_ORDER} LIMIT 1",
        [entity_id],
    ).fetchone()
    return row[0] if row else entity_id


def _ids(con, entity_ids: list[str]) -> dict[str, str]:
    rows = con.execute(
        "SELECT scheme, min(value) FROM identifiers WHERE entity_id IN (SELECT unnest(?)) "
        "AND NOT conflict_flag GROUP BY scheme ORDER BY scheme",
        [entity_ids],
    ).fetchall()
    return dict(rows)


def _by_identifier(con, query: str) -> list[str] | None:
    """Entity IDs for an FRN, LEI or RMD number, or None if the query isn't one."""
    q = query.strip()
    if m := _FRN.match(q):
        return [f"frn:{m.group(1).zfill(10)}"] if con.execute(
            "SELECT 1 FROM entities WHERE entity_id = ?", [f"frn:{m.group(1).zfill(10)}"]
        ).fetchone() else []  # fmt: skip
    if m := _LEI.match(q):
        scheme, value = "LEI", m.group(1).upper()
    elif m := _RMD.match(q):
        scheme, value = "RMD", m.group(1).upper()
    else:
        return None
    rows = con.execute(
        "SELECT DISTINCT entity_id FROM identifiers WHERE scheme = ? AND value = ?",
        [scheme, value],
    ).fetchall()
    return [r[0] for r in rows]


def _hit(con, entity_id: str, matched: str | None = None) -> Hit:
    etype = con.execute("SELECT entity_type FROM entities WHERE entity_id = ?", [entity_id])
    row = etype.fetchone()
    return Hit(
        name=_display_name(con, entity_id),
        entity_type=row[0] if row else "?",
        kind=_kind(con, entity_id),
        entity_ids=[entity_id],
        identifiers=_ids(con, [entity_id]),
        matched_name=matched,
    )


def _search(con, query: str, limit: int, person: bool | None) -> list[Hit]:
    by_id = _by_identifier(con, query)
    if by_id is not None:
        return [_hit(con, e) for e in by_id[:limit]]
    words = _words(query)
    if not words:
        return []
    # Cheap SQL prefilter on punctuation-free uppercase text (AT&T -> ATT, L.L.C. -> LLC);
    # the exact word test below uses the same cleaning as entity matching.
    squash = "regexp_replace(upper(a.value), '[^A-Z0-9]+', '', 'g')"
    conds = " AND ".join(f"contains({squash}, ?)" for _ in words)
    type_cond = {True: "AND e.entity_type = 'person'",
                 False: "AND e.entity_type <> 'person'", None: ""}[person]  # fmt: skip
    rows = con.execute(
        f"""
        SELECT DISTINCT a.entity_id, e.entity_type, a.value,
               jaro_winkler_similarity(
                   trim(regexp_replace(upper(a.value), '[^A-Z0-9]+', ' ', 'g')), ?) AS jw
        FROM attributes a JOIN entities e USING (entity_id)
        WHERE a.name IN (SELECT unnest(?)) AND a.value IS NOT NULL
          AND e.entity_type <> 'unknown_owner' {type_cond} AND {conds}
        LIMIT {MAX_CANDIDATES}
        """,
        [" ".join(words), list(NAME_ATTRS), *words],
    ).fetchall()
    want = set(words)
    best: dict[str, tuple] = {}
    cache: dict[str, list[str]] = {}
    for entity_id, etype, value, jw in rows:
        name_words = cache.get(value)
        if name_words is None:
            name_words = cache[value] = _words(value)
        if not want <= set(name_words):
            continue
        exact = name_words == words
        key = (exact, jw)
        if entity_id not in best or key > best[entity_id][0]:
            best[entity_id] = (key, etype, value, " ".join(name_words))
    # Group filing-record entities (one per record) that share a cleaned name and type.
    groups: dict[tuple, dict] = {}
    for entity_id, (key, etype, value, clean) in best.items():
        filing_only = not entity_id.startswith(("frn:", "lei:", "planted:"))
        gkey = ("filing", clean, etype) if filing_only else ("own", entity_id)
        g = groups.setdefault(gkey, {"key": key, "ids": [], "value": value, "etype": etype})
        g["ids"].append(entity_id)
        g["key"] = max(g["key"], key)
    ranked = sorted(groups.values(), key=lambda g: (g["key"], -len(g["ids"])), reverse=True)
    hits = []
    for g in ranked[:limit]:
        ids = sorted(g["ids"])
        if len(ids) == 1:
            h = _hit(con, ids[0], g["value"])
        else:
            h = Hit(
                name=g["value"],
                entity_type=g["etype"],
                kind="named in filing records (no FRN of its own)",
                entity_ids=ids,
                identifiers=_ids(con, ids),
                matched_name=g["value"],
                note=f"{len(ids)} filing-record entities with this name; same name only, "
                "not linked or merged",
            )
        hits.append(h)
    if len(rows) >= MAX_CANDIDATES:
        hits.append(Hit(name="(search stopped early)", entity_type="-", kind="-", entity_ids=[],
                        note=f"more than {MAX_CANDIDATES:,} candidate names; add words to "
                        "narrow the search"))  # fmt: skip
    return hits


def find_entity(con: duckdb.DuckDBPyConnection, query: str, *, limit: int = 25) -> list[Hit]:
    """Licensees, companies, governments and unclassified parties by name, FRN, LEI or RMD
    number. People are left out of name search (use `find_person`) but an FRN that belongs
    to a person is still returned."""
    return _search(con, query, limit, person=False if _by_identifier(con, query) is None else None)


def find_person(con: duckdb.DuckDBPyConnection, name: str, *, limit: int = 25) -> list[Hit]:
    """People by name. FCC writes most person names "Last, First Middle"; word order doesn't
    matter here."""
    hits = _search(con, name, limit, person=True)
    for h in hits:
        if not h.entity_ids:
            continue
        d = describe(con, h.entity_ids[0], max_roles=3, candidates=False)
        h.summary = [f"{k}: {', '.join(v)}" for k, v in d.location.items()]
        h.summary += [
            f"{r.direction} {r.role}: {r.other}"
            + (f" ({r.title})" if r.title else "")
            + (f" {r.share}" if r.share else "")
            for r in d.roles
        ]
        if len(h.entity_ids) > 1:
            h.summary.append("(roles shown for the first ID only)")
    return hits


def _share(lo: float | None, hi: float | None) -> str | None:
    if lo is None and hi is None:
        return None
    fmt = lambda v: "?" if v is None else f"{v:.0%}" if v * 100 == int(v * 100) else f"{v:.2%}"  # noqa: E731
    return fmt(lo) if lo == hi else f"{fmt(lo)}-{fmt(hi)}"


def describe(
    con: duckdb.DuckDBPyConnection, entity_id: str, *, max_roles: int = 50, candidates: bool = True
) -> Description:
    """What the data says about one entity: names, identifiers, state/country, licenses,
    statements it makes or is the subject of, and stored "possibly same" candidates."""
    row = con.execute(
        "SELECT entity_type FROM entities WHERE entity_id = ?", [entity_id]
    ).fetchone()
    if row is None:
        raise KeyError(f"no entity {entity_id!r}")
    names = [r[0] for r in con.execute(
        "SELECT value FROM attributes WHERE entity_id = ? AND name IN (SELECT unnest(?)) "
        f"AND value IS NOT NULL GROUP BY value ORDER BY {NAME_ORDER}",
        [entity_id, list(NAME_ATTRS)],
    ).fetchall()]  # fmt: skip
    idents: dict[str, list[str]] = {}
    for scheme, value in con.execute(
        "SELECT DISTINCT scheme, value FROM identifiers WHERE entity_id = ? ORDER BY 1, 2",
        [entity_id],
    ).fetchall():
        idents.setdefault(scheme, []).append(value)
    location: dict[str, list[str]] = {}
    for name, value in con.execute(
        "SELECT DISTINCT name, value FROM attributes WHERE entity_id = ? "
        "AND name IN (SELECT unnest(?)) AND value IS NOT NULL AND NOT is_sensitive ORDER BY 1, 2",
        [entity_id, list(LOCATION_ATTRS)],
    ).fetchall():
        location.setdefault(name, []).append(value)

    rels = con.execute(
        f"""
        SELECT 'holds' AS dir, r.interest_type, coalesce(r.subject_entity_id, r.subject_license_id),
               r.subject_license_id IS NOT NULL, r.title_as_written, r.share_min, r.share_max,
               r.assertion_status, r.basis, coalesce(r.filing_date, r.start_date), r.record_id
        FROM relationships r WHERE r.interested_party_id = ? AND r.interest_type <> 'license_holder'
        UNION ALL
        SELECT 'held by', r.interest_type, r.interested_party_id, FALSE, r.title_as_written,
               r.share_min, r.share_max, r.assertion_status, r.basis,
               coalesce(r.filing_date, r.start_date), r.record_id
        FROM relationships r WHERE r.subject_entity_id = ?
        ORDER BY 10 DESC NULLS LAST LIMIT {int(max_roles)}
        """,
        [entity_id, entity_id],
    ).fetchall()
    roles = []
    for d, itype, other, is_lic, title, lo, hi, status, basis, date, rec in rels:
        if is_lic:
            cs = con.execute(
                "SELECT call_sign FROM licenses WHERE license_id = ?", [other]
            ).fetchone()
            other_name = f"license {cs[0] if cs and cs[0] else other}"
        else:
            other_name = _display_name(con, other)
        roles.append(Role(itype, d, other_name, other, title, _share(lo, hi), status, basis,
                          str(date) if date else None, rec))  # fmt: skip

    lic_rows = con.execute(
        "SELECT l.call_sign, l.radio_service, l.status FROM relationships r "
        "JOIN licenses l ON l.license_id = r.subject_license_id "
        "WHERE r.interested_party_id = ? AND r.interest_type = 'license_holder' "
        "ORDER BY l.grant_date DESC NULLS LAST",
        [entity_id],
    ).fetchall()

    cands = []
    if candidates:
        cands = _candidates(con, entity_id)

    flags = []
    if con.execute("SELECT 1 FROM frn_name_conflicts WHERE entity_id = ?", [entity_id]).fetchone():
        flags.append("carries unrelated names in FCC records (renamed, or one FRN used for "
                     "several organizations)")  # fmt: skip
    return Description(
        entity_id=entity_id,
        entity_type=row[0],
        kind=_kind(con, entity_id),
        names=names,
        identifiers=idents,
        location=location,
        roles=roles,
        licenses=lic_rows[:5],
        license_count=len(lic_rows),
        candidates=cands,
        flags=flags,
    )


def _candidates(con, entity_id: str) -> list[Candidate]:
    from teleownermap.matching.run import UNVERIFIED_THRESHOLD  # imports Splink; only here

    reviews = dict(con.execute("""
        SELECT target_id, status FROM reviews WHERE target_type = 'match'
        QUALIFY row_number() OVER (PARTITION BY target_id ORDER BY created_at DESC) = 1
    """).fetchall())  # fmt: skip
    cands = []
    for match_id, other, score, rank in con.execute(
        "SELECT match_id, entity_b, score, rank FROM match_links WHERE entity_a = ? "
        "ORDER BY rank NULLS LAST, score DESC LIMIT 5",
        [entity_id],
    ).fetchall():
        review = reviews.get(match_id)
        if review == "confirmed":
            label = "confirmed by user"
        elif review == "rejected":
            label = "rejected by user"
        elif rank == 1 and score >= UNVERIFIED_THRESHOLD:
            label = f"{UNVERIFIED_LABEL} (counts as same in the unverified view)"
        else:
            label = "candidate only (below the unverified-view threshold)"
        cands.append(Candidate(other, _display_name(con, other), score, rank, label, match_id))
    return cands


# --- Ownership --------------------------------------------------------------------------------

VIEW_LABELS = {
    "documented": "Documented: links the filings state, plus matches the user confirmed",
    "unverified": f"Adds rank-1 matches at score >= 0.9 ({UNVERIFIED_LABEL})",
    "named_upstream": "Adds parties Form 602 names upstream (modeled: 0 up to the stated share)",
}


@dataclass
class Owner:
    """One place ownership can end: a named party, a company's public shareholders, or the
    unaccounted part of a company's ownership. `share` is the (lower, upper) probability."""

    entity_id: str
    name: str
    kind: str  # "named", "public" or "unknown"
    share: tuple[float, float]


@dataclass
class Controller:
    entity_id: str
    name: str
    hops: int
    without_equity: bool
    """Controls the chain without holding equity in it (shown as 0% equity)."""


@dataclass
class ViewResult:
    """One view's result. Every metric is a (lower, upper) bound over reported share ranges."""

    view: str
    label: str
    owners: list[Owner]
    unknown_share: tuple[float, float]
    public_share: tuple[float, float]
    entropy_bits: tuple[float, float]
    anonymity_set_size: tuple[int, int]
    expected_hops: tuple[float, float]
    controllers: list[Controller]
    matches_used: list[str]
    """Records pooled into a node by entity matching, with their label (confirmed/unverified)."""
    links: int
    exact: bool
    """False if the bounds come from a sample of share combinations (too many to check all)."""
    overallocated: list[str]
    """Companies whose stated owners add up to more than 100%."""
    raw: object = field(default=None, repr=False)
    """The full `from_db.LicenseeResult` (graph, stakes, notes) this summary came from."""


@dataclass
class Ownership:
    entity_id: str
    name: str
    snapshot: dt.date
    views: dict[str, ViewResult]

    def __str__(self) -> str:
        out = [f"{self.name}", f"  id: {self.entity_id}  snapshot: {self.snapshot}"]
        for v in self.views.values():
            sampled = "" if v.exact else " (bounds from a sample of share combinations)"
            out += [f"  [{v.view}] {v.label}",
                    f"    links walked: {v.links}; unknown {_rng(v.unknown_share)}; public "
                    f"{_rng(v.public_share)}; entropy {_rng(v.entropy_bits, '{:.2f}')} bits; "
                    f"anonymity set {_rng(v.anonymity_set_size, '{}')}; expected hops "
                    f"{_rng(v.expected_hops, '{:.2f}')}"
                    + sampled]  # fmt: skip
            for o in v.owners:
                out.append(f"    {_rng(o.share):>13}  {o.name} [{o.entity_id}]")
            for c in v.controllers:
                extra = ", no equity in the chain" if c.without_equity else ""
                hops = f"{c.hops} hop{'' if c.hops == 1 else 's'}"
                out.append(f"    controls ({hops}{extra}): {c.name} [{c.entity_id}]")
            out += [f"    match used: {m}" for m in v.matches_used]
            out += [f"    owners add up to over 100%: {c}" for c in v.overallocated]
        return "\n".join(out)


def _rng(r: tuple, fmt: str = "{:.1%}") -> str:
    lo, hi = (fmt.format(0 if abs(x) < 1e-9 else x) for x in r)  # no "-0.00"
    return lo if lo == hi else f"{lo}–{hi}"


def ownership(
    con: duckdb.DuckDBPyConnection,
    entity_id: str,
    snapshot: dt.date | str,
    *,
    publicly_traded: tuple[str, ...] = (),
) -> Ownership:
    """Who owns and controls `entity_id` at `snapshot`, in all three views side by side
    (documented, unverified, named_upstream), so unverified matches and modeled links never
    silently change the answer. Wraps `metrics.from_db.analyze_entity`; the full result per
    view is kept on `ViewResult.raw`. `publicly_traded` lists entity IDs to treat as
    publicly traded (their unaccounted ownership is shown as public shareholders)."""
    from teleownermap.metrics.from_db import analyze_entity
    from teleownermap.metrics.ownership import is_public, is_unknown

    if isinstance(snapshot, str):
        snapshot = dt.date.fromisoformat(snapshot)
    if not con.execute("SELECT 1 FROM entities WHERE entity_id = ?", [entity_id]).fetchone():
        raise KeyError(f"no entity {entity_id!r}")
    res = analyze_entity(con, entity_id, snapshot, publicly_traded=tuple(publicly_traded))
    names: dict[str, str] = {}

    def name(eid: str) -> str:
        if eid not in names:
            names[eid] = _display_name(con, eid)
        return names[eid]

    views = {}
    for view, r in res.items():
        own = r.ownership
        owners = []
        for node, share in own.probabilities.items():
            if is_unknown(node) or is_public(node):
                company = node.split(":", 1)[1]
                kind = "unknown" if is_unknown(node) else "public"
                label = "Unknown owners of" if kind == "unknown" else "Public shareholders of"
                owners.append(Owner(node, f"{label} {name(company)}", kind, share))
            else:
                owners.append(Owner(node, name(node), "named", share))
        owners.sort(key=lambda o: (-o.share[1], -o.share[0], o.name))
        controllers = [
            Controller(c, name(c), hops, c in r.control_without_equity)
            for c, hops in sorted(r.control.items(), key=lambda kv: (kv[1], kv[0]))
        ]
        matches = [
            f"{name(a.record)} [{a.record}] treated as {name(a.node)} "
            f"({'confirmed match' if a.confirmed else UNVERIFIED_LABEL}, {a.match_id}, "
            f"score {a.score:.3f})"
            for a in r.graph.aliases
        ]
        views[view] = ViewResult(
            view=view,
            label=VIEW_LABELS[view],
            owners=owners,
            unknown_share=own.unknown_share,
            public_share=own.public_share,
            entropy_bits=own.entropy_bits,
            anonymity_set_size=own.anonymity_set_size,
            expected_hops=own.expected_hops,
            controllers=controllers,
            matches_used=matches,
            links=len(r.graph.stakes),
            exact=own.exact,
            overallocated=[name(c) for c in own.overallocated],
            raw=r,
        )
    return Ownership(entity_id, name(entity_id), snapshot, views)


# --- Graph and evidence (for the web app) -----------------------------------------------------

MAX_PROPAGATIONS = 200_000  # guards the flow bound against ownership loops
GROUP_OVER = 5  # more control-only parties than this on one company are drawn as one node


def _names(con, ids: list[str]) -> dict[str, str]:
    """`_display_name` for many entities in one query; falls back to the ID."""
    rows = con.execute(
        "SELECT entity_id, value FROM attributes WHERE entity_id IN (SELECT unnest(?)) "
        "AND name = 'name' AND value IS NOT NULL GROUP BY entity_id, value "
        f"QUALIFY row_number() OVER (PARTITION BY entity_id ORDER BY {NAME_ORDER}) = 1",
        [ids],
    ).fetchall()
    out = dict(rows)
    return {i: out.get(i, i) for i in ids}


def flow_upper_bounds(stakes: list, start: str) -> dict[str, float]:
    """Upper bound of the start's ownership that can pass through each node, following
    equity and nominee links at their upper share (capped at 100%). Used only to decide
    what to draw, never as a metric."""
    owners: dict[str, list] = {}
    for s in stakes:
        if s.graph in ("equity", "nominee"):
            owners.setdefault(s.owned, []).append(s)
    flow = {start: 1.0}
    queue = [(start, 1.0)]
    steps = 0
    while queue and steps < MAX_PROPAGATIONS:
        node, delta = queue.pop()
        for s in owners.get(node, ()):
            steps += 1
            add = delta * s.hi
            if add < 1e-4:
                continue
            before = flow.get(s.owner, 0.0)
            flow[s.owner] = min(1.0, before + add)
            gained = flow[s.owner] - before
            if gained >= 1e-4:
                queue.append((s.owner, gained))
    return flow


def _edge_kind(s) -> str:
    from teleownermap.metrics.from_db import NAMED_LABEL

    notes = " ".join(s.notes)
    if NAMED_LABEL in notes:
        return "modeled"
    if UNVERIFIED_LABEL in notes:
        return "unverified"
    return s.graph  # equity, control or nominee


def view_graph(con: duckdb.DuckDBPyConnection, v: ViewResult, *, min_share: float = 0.01) -> dict:
    """Nodes and edges of one view for drawing. Kept: the start, every node that can carry at
    least `min_share` of the start's ownership (upper bound), every controller, and endpoints
    (unknown owners, public shareholders) at or above `min_share`. Everything else is counted
    in `hidden_nodes` / `hidden_edges`, never silently dropped."""
    from teleownermap.metrics.from_db import PROPOSED_LABEL

    g = v.raw.graph
    start = g.start
    flow = flow_upper_bounds(g.stakes, start)
    controllers = {c.entity_id: c for c in v.controllers}
    keep = {n for n, f in flow.items() if f >= min_share} | set(controllers) | {start}
    all_nodes = {start} | {s.owner for s in g.stakes} | {s.owned for s in g.stakes}
    edges, hidden_edges = [], 0
    for s in g.stakes:
        if s.owner in keep and s.owned in keep:
            edges.append({
                "source": s.owner, "target": s.owned, "kind": _edge_kind(s),
                "share": [s.lo, s.hi], "rel_ids": list(s.rel_ids), "notes": list(s.notes),
                "proposed": any(PROPOSED_LABEL in n for n in s.notes),
            })  # fmt: skip
        else:
            hidden_edges += 1
    share_of = {o.entity_id: o.share for o in v.owners}
    names = _names(con, sorted(keep))
    nodes = [
        {
            "id": n, "name": names[n], "type": g.entity_types.get(n, "unclassified"),
            "role": "start" if n == start else "controller" if n in controllers else "owner",
            "flow_ub": round(flow.get(n, 0.0), 4), "end_share": share_of.get(n),
            "control_hops": controllers[n].hops if n in controllers else None,
            "without_equity": controllers[n].without_equity if n in controllers else False,
        }
        for n in sorted(keep)
    ]  # fmt: skip
    for o in v.owners:  # unknown owners and public shareholders hang off their company
        if o.kind != "named" and o.share[1] >= min_share:
            company = o.entity_id.split(":", 1)[1]
            if company in keep:
                nodes.append({"id": o.entity_id, "name": o.name, "type": o.kind, "role": o.kind,
                              "flow_ub": None, "end_share": o.share, "control_hops": None,
                              "without_equity": False})  # fmt: skip
                edges.append({"source": o.entity_id, "target": company, "kind": o.kind,
                              "share": list(o.share), "rel_ids": [], "notes": [],
                              "proposed": False})  # fmt: skip
    nodes, edges = _group_control_only(nodes, edges)
    return {"nodes": nodes, "edges": edges, "hidden_nodes": len(all_nodes - keep),
            "hidden_edges": hidden_edges, "min_share": min_share}  # fmt: skip


def _group_control_only(nodes: list[dict], edges: list[dict]) -> tuple[list[dict], list[dict]]:
    """Display only (decision 2026-12-04): a company's control-only parties (every link they
    have is a control link into that one company, and nothing is drawn above them) become one
    node when there are more than GROUP_OVER of them, listing each member."""
    incoming = {e["target"] for e in edges}
    out: dict[str, list[dict]] = {}
    for e in edges:
        out.setdefault(e["source"], []).append(e)
    by_target: dict[str, list[str]] = {}
    for n in nodes:
        es = out.get(n["id"], [])
        if (n["role"] in ("controller", "owner") and n["id"] not in incoming and es
                and all(e["kind"] == "control" for e in es)
                and len({e["target"] for e in es}) == 1):  # fmt: skip
            by_target.setdefault(es[0]["target"], []).append(n["id"])
    grouped = {m: t for t, ms in by_target.items() if len(ms) > GROUP_OVER for m in ms}
    if not grouped:
        return nodes, edges
    node_by_id = {n["id"]: n for n in nodes}
    new_nodes = [n for n in nodes if n["id"] not in grouped]
    new_edges = [e for e in edges if e["source"] not in grouped]
    for target, members in by_target.items():
        if len(members) <= GROUP_OVER:
            continue
        gid = f"group:{target}"
        rels = {m: [r for e in out[m] for r in e["rel_ids"]] for m in members}
        member_info = sorted(
            ({"id": m, "name": node_by_id[m]["name"], "type": node_by_id[m]["type"],
              "control_hops": node_by_id[m]["control_hops"],
              "without_equity": node_by_id[m]["without_equity"], "rel_ids": rels[m]}
             for m in members), key=lambda x: x["name"])  # fmt: skip
        new_nodes.append({"id": gid, "name": f"{len(members)} controlling parties",
                          "type": "group", "role": "group", "flow_ub": None,
                          "end_share": None, "control_hops": None, "without_equity": False,
                          "members": member_info})  # fmt: skip
        new_edges.append({"source": gid, "target": target, "kind": "control",
                          "share": [0.0, 0.0], "rel_ids": [], "notes": [],
                          "proposed": False, "members": len(members)})  # fmt: skip
    return new_nodes, new_edges


def evidence(con: duckdb.DuckDBPyConnection, rel_ids: list[str]) -> list[dict]:
    """The statements behind an edge: who said what, with status, basis, dates and the source
    document (title, URL, snapshot, location within it). Raw record contents aren't returned."""
    rows = con.execute(
        """
        SELECT r.rel_id, r.interested_party_id, r.subject_entity_id, r.subject_license_id,
               r.interest_type, r.graph, r.title_as_written, r.share_min, r.share_max,
               r.assertion_status, r.basis, r.filing_date, r.start_date, r.end_date,
               r.record_id, rec.locator, s.source_type, s.publisher, s.title, s.url,
               s.snapshot_label
        FROM relationships r
        LEFT JOIN records rec ON rec.record_id = r.record_id
        LEFT JOIN sources s ON s.source_id = rec.source_id
        WHERE r.rel_id IN (SELECT unnest(?))
        ORDER BY r.filing_date DESC NULLS LAST, r.rel_id
        """,
        [list(rel_ids)],
    ).fetchall()
    ids = sorted({x for r in rows for x in (r[1], r[2]) if x})
    names = _names(con, ids) if ids else {}
    out = []
    for (rel, party, subj, lic, itype, graph_, title, lo, hi, status, basis, filed, start,
         end, rec, locator, stype, publisher, stitle, url, snap) in rows:  # fmt: skip
        out.append({
            "rel_id": rel, "holder": names.get(party, party), "holder_id": party,
            "subject": names.get(subj, subj) if subj else f"license {lic}", "subject_id": subj,
            "interest_type": itype, "graph": graph_, "title_as_written": title,
            "share": _share(lo, hi), "status": status, "basis": basis,
            "filing_date": str(filed) if filed else None,
            "start_date": str(start) if start else None,
            "end_date": str(end) if end else None,
            "record_id": rec, "locator": locator, "source_type": stype,
            "publisher": publisher, "source_title": stitle, "url": url, "snapshot": snap,
        })  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> None:
    """Command line: python -m teleownermap.api find|person|describe|ownership ..."""
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m teleownermap.api",
        description="Search the local database (read-only).",
    )
    ap.add_argument("--db", default=str(DEFAULT_DB), help="database path")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("find", "companies and other parties by name, FRN, LEI or RMD number"),
                        ("person", "people by name")):  # fmt: skip
        p = sub.add_parser(name, help=help_)
        p.add_argument("query", nargs="+")
        p.add_argument("--limit", type=int, default=25)
    p = sub.add_parser("describe", help="everything the data says about one entity ID")
    p.add_argument("entity_id")
    p.add_argument("--max-roles", type=int, default=50)
    p = sub.add_parser("ownership", help="who owns and controls one entity ID, all three views")
    p.add_argument("entity_id")
    p.add_argument("snapshot", help="date, YYYY-MM-DD")
    args = ap.parse_args(argv)

    con = open_db(args.db)
    if args.cmd in ("describe", "ownership"):
        try:
            if args.cmd == "describe":
                print(describe(con, args.entity_id, max_roles=args.max_roles))
            else:
                print(ownership(con, args.entity_id, args.snapshot))
        except KeyError as e:
            raise SystemExit(e.args[0]) from None
        return
    search = find_entity if args.cmd == "find" else find_person
    hits = search(con, " ".join(args.query), limit=args.limit)
    if not hits:
        print("No matches.")
    for h in hits:
        print(h, end="\n\n")


if __name__ == "__main__":
    main()

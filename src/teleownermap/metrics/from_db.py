"""Run the ownership metrics on the database, with and without unverified matches.

Two views (docs/decisions.md):
- "documented": documented links, plus matches the user confirmed;
- "unverified": also each entity's rank-1 candidate with match probability >= 0.9 that the
  user hasn't rejected, labeled "Possible match, unverified".

A match makes two records one node for the view only: the matched record's owner
statements are pooled with the entity's own, and disagreements become ranges by the usual
rules. Nothing is merged in the database. Only an entity's own match is used, never the
matched record's matches, so links are never chained.
"""

from __future__ import annotations

import datetime as dt
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

import duckdb

from teleownermap.matching.run import UNVERIFIED_THRESHOLD
from teleownermap.metrics.ownership import (
    RangeResult,
    Stake,
    analyze_range,
    control_reach,
    control_without_equity,
)

View = Literal["documented", "unverified"]
UNVERIFIED_LABEL = "Possible match, unverified"
WALKED = ("equity", "control", "nominee")


@dataclass(frozen=True)
class Alias:
    record: str
    """The matched record pooled into the node."""
    node: str
    """The entity whose node it joins."""
    match_id: str
    score: float
    confirmed: bool


@dataclass
class DbGraph:
    start: str
    view: View
    snapshot: dt.date
    stakes: list[Stake]
    entity_types: dict[str, str]
    aliases: list[Alias] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _period_end(d: dt.date, precision: str | None) -> dt.date:
    if precision == "year":
        return dt.date(d.year, 12, 31)
    if precision == "month":
        nxt = dt.date(d.year + d.month // 12, d.month % 12 + 1, 1)
        return nxt - dt.timedelta(days=1)
    return d


def _valid(start, end, end_precision, snapshot: dt.date) -> bool:
    """Missing dates count as possibly valid; an end in the snapshot's year/month (at the
    stated precision) is included."""
    if start and start > snapshot:
        return False
    return not (end and _period_end(end, end_precision) < snapshot)


def _reviews(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Latest review status per match."""
    rows = con.execute("""
        SELECT target_id, status FROM reviews WHERE target_type = 'match'
        QUALIFY row_number() OVER (PARTITION BY target_id ORDER BY created_at DESC) = 1
    """).fetchall()
    return dict(rows)


def _alias_for(con, entity: str, view: View, reviews: dict[str, str]) -> Alias | None:
    """The record a node absorbs in this view: a confirmed match (best-ranked first), or in
    the unverified view the rank-1 candidate at the threshold unless rejected."""
    rows = con.execute(
        "SELECT match_id, entity_b, score, rank FROM match_links WHERE entity_a = ? "
        "ORDER BY rank, score DESC",
        [entity],
    ).fetchall()
    for match_id, other, score, _ in rows:
        if reviews.get(match_id) == "confirmed":
            return Alias(other, entity, match_id, score, True)
    if view == "unverified":
        for match_id, other, score, rank in rows:
            if rank == 1 and score >= UNVERIFIED_THRESHOLD and reviews.get(match_id) != "rejected":
                return Alias(other, entity, match_id, score, False)
    return None


def load_graph(
    con: duckdb.DuckDBPyConnection,
    start: str,
    snapshot: dt.date,
    view: View = "documented",
    max_nodes: int = 5000,
) -> DbGraph:
    """Walk ownership, control and nominee links upward from `start` as of `snapshot`."""
    reviews = _reviews(con)
    graph = DbGraph(start, view, snapshot, [], {})
    node_of: dict[str, str] = {}  # record -> node it was pooled into
    queue, seen = deque([start]), {start}
    while queue:
        node = queue.popleft()
        if len(seen) > max_nodes:
            graph.notes.append(f"walk stopped after {max_nodes} entities")
            break
        records = [node]
        alias = _alias_for(con, node, view, reviews)
        if alias and alias.record not in seen and alias.record not in node_of:
            records.append(alias.record)
            node_of[alias.record] = node
            graph.aliases.append(alias)
        etypes = dict(con.execute(
            "SELECT entity_id, entity_type FROM entities WHERE list_contains(?, entity_id)",
            [records],
        ).fetchall())  # fmt: skip
        graph.entity_types[node] = etypes.get(node, "unclassified")
        if len(records) > 1 and etypes.get(records[1]) not in (None, etypes.get(node)):
            graph.notes.append(f"{node} ({etypes.get(node)}) matched to {records[1]} "
                               f"({etypes.get(records[1])}): entity types differ")  # fmt: skip
        rows = con.execute(
            """
            SELECT rel_id, interested_party_id, subject_entity_id, graph, share_min,
                   share_max, start_date, end_date, end_precision, assertion_status
            FROM relationships
            WHERE list_contains(?, subject_entity_id) AND list_contains(?, graph)
            ORDER BY rel_id
            """,
            [records, list(WALKED)],
        ).fetchall()
        for rel_id, owner, subject, kind, lo, hi, s, e, e_prec, status in rows:
            if not _valid(s, e, e_prec, snapshot):
                continue
            owner = node_of.get(owner, owner)
            if owner == node:
                graph.notes.append(f"{rel_id}: owner is the same node after matching; skipped")
                continue
            notes = []
            if subject != node:
                a = next(x for x in graph.aliases if x.record == subject)
                label = "confirmed match" if a.confirmed else UNVERIFIED_LABEL
                notes.append(f"{label}: {subject} treated as {node} ({a.match_id}, "
                             f"score {a.score:.3f})")  # fmt: skip
            if status != "stated":
                notes.append(f"{rel_id}: {status}")
            graph.stakes.append(Stake(owner, node, lo, hi, graph=kind, rel_ids=(rel_id,),
                                      notes=tuple(notes)))  # fmt: skip
            if owner not in seen:
                seen.add(owner)
                queue.append(owner)
    for s in graph.stakes:  # owners never walked from (e.g. the max_nodes cut) still get types
        if s.owner not in graph.entity_types:
            row = con.execute("SELECT entity_type FROM entities WHERE entity_id = ?",
                              [s.owner]).fetchone()  # fmt: skip
            graph.entity_types[s.owner] = row[0] if row else "unclassified"
    return graph


# -- timing evidence for linked pairs ---------------------------------------------------


def group_by_license(con: duckdb.DuckDBPyConnection, *, auction: str | None = None,
                     service: str | None = None) -> list[str]:  # fmt: skip
    """Entities holding a license from one auction or in one radio service (a comparison
    group the user chooses)."""
    col, value = ("auction_id", auction) if auction else ("radio_service", service)
    rows = con.execute(
        f"""
        SELECT DISTINCT r.interested_party_id FROM relationships r
        JOIN licenses l ON l.license_id = r.subject_license_id
        WHERE r.interest_type = 'license_holder' AND l.{col} = ?
        """,
        [value],
    ).fetchall()
    return sorted(e for (e,) in rows)


def entity_events(con: duckdb.DuckDBPyConnection, entities: list[str],
                  event_types: list[str] | None = None) -> dict[str, list[dt.date]]:  # fmt: skip
    """Each entity's own event dates (filings, applications, transfers, LEI dates),
    optionally limited to some event types."""
    where = "AND list_contains(?, event_type)" if event_types else ""
    params: list = [entities] + ([event_types] if event_types else [])
    out: dict[str, list[dt.date]] = {e: [] for e in entities}
    for entity, day in con.execute(
        f"SELECT entity_id, date FROM events WHERE list_contains(?, entity_id) {where}", params
    ).fetchall():
        out[entity].append(day)
    return out


def match_timing(con: duckdb.DuckDBPyConnection, match_id: str, group: list[str],
                 event_types: list[str] | None = None):  # fmt: skip
    """Pair timing for the two entities of one match link against every other pair in
    `group` (evidence only; never feeds scores or metrics)."""
    from teleownermap.metrics.timing import pair_timing

    a, b = con.execute("SELECT entity_a, entity_b FROM match_links WHERE match_id = ?",
                       [match_id]).fetchone()  # fmt: skip
    members = sorted(set(group) | {a, b})
    return pair_timing(entity_events(con, members, event_types), a, b)


@dataclass
class LicenseeResult:
    graph: DbGraph
    ownership: RangeResult
    control: dict[str, int]
    control_without_equity: dict[str, int]


def analyze_entity(
    con: duckdb.DuckDBPyConnection,
    start: str,
    snapshot: dt.date,
    publicly_traded: tuple[str, ...] = (),
) -> dict[View, LicenseeResult]:
    """Both views side by side, so unverified matches never silently change results."""
    out: dict[View, LicenseeResult] = {}
    for view in ("documented", "unverified"):
        g = load_graph(con, start, snapshot, view)
        out[view] = LicenseeResult(
            graph=g,
            ownership=analyze_range(g.stakes, start, g.entity_types, publicly_traded),
            control=control_reach(g.stakes, start),
            control_without_equity=control_without_equity(g.stakes, start),
        )
    return out

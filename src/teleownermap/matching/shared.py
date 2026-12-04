"""'Shares contact details' evidence: FRN entities with the same address, phone or email.

Shared contact details mean entities are related (affiliates, one office, one law firm or
consultant), not that they are the same entity, so they are kept apart from "possibly
same" matches and never pooled in the metrics (docs/decisions.md). Each shared value is
one row listing every entity that has it, with its commonness: a phone shared by 3
entities says much more than one shared by 3,000. Only keyed hashes are read or stored.
"""

from __future__ import annotations

import duckdb

KINDS = {"address": ("address", "hmac_full"), "phone": ("phone", "hmac_full"),
         "email": ("email", "hmac_full")}  # fmt: skip


def build(con: duckdb.DuckDBPyConnection,
          entity_prefixes: tuple[str, ...] = ("frn:",)) -> dict[str, int]:  # fmt: skip
    """Rebuild shared_contacts from the FRN entities' attributes. Returns rows per kind.
    `entity_prefixes` widens the entity set (the planted-structure test adds "planted:")."""
    con.execute("DELETE FROM shared_contacts")
    for kind, (attr, col) in KINDS.items():
        con.execute(
            f"""
            INSERT INTO shared_contacts
            SELECT ?, {col}, list(DISTINCT entity_id ORDER BY entity_id),
                   count(DISTINCT entity_id), list(DISTINCT record_id ORDER BY record_id)
            FROM attributes
            WHERE name = ? AND {col} IS NOT NULL
              AND len(list_filter(?, lambda x: starts_with(entity_id, x))) > 0
            GROUP BY {col}
            HAVING count(DISTINCT entity_id) >= 2
            """,
            [kind, attr, list(entity_prefixes)],
        )
    rows = con.execute("SELECT kind, count(*) FROM shared_contacts GROUP BY kind").fetchall()
    return dict(rows)


def shared_with(con: duckdb.DuckDBPyConnection, entity_id: str,
                max_commonness: int | None = None) -> list[tuple[str, int, list[str]]]:  # fmt: skip
    """(kind, commonness, other entities) for each contact detail `entity_id` shares,
    least common first. `max_commonness` hides values shared by very many entities."""
    where = "AND commonness <= ?" if max_commonness else ""
    params: list = [entity_id] + ([max_commonness] if max_commonness else [])
    rows = con.execute(
        f"""
        SELECT kind, commonness, list_filter(entity_ids, lambda e: e <> $1)
        FROM shared_contacts WHERE list_contains(entity_ids, $1) {where.replace("?", "$2")}
        ORDER BY commonness, kind
        """,
        params,
    ).fetchall()
    return [(k, n, others) for k, n, others in rows]

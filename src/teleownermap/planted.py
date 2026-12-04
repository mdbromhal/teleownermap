"""Planted structures: hide known owners in a marked copy of the database and see which the
metrics find (docs/decisions.md: three patterns, about 10 of each, "planted:" ID prefix, a
plant counts as found when the hidden owner's probability range is above zero).

Patterns (each attached to its own synthetic licensee, so plants never change real results
or each other):
- shell: a chain of 2-5 hops (1-4 shell companies) between the licensee and the hidden
  owner. Half are fully documented (Form 602-shaped direct holdings at every level). Half
  have a gap: the top shell never files, and only the licensee's own filing names the
  hidden owner as an indirect holder, so only the named-upstream view can reach it.
- nominee: a person holds the licensee (or a shell above it) as a registered holder, and a
  stated "nominee for" link (as an enforcement order would allege) says they act for the
  hidden owner; the nominee rule must pass ownership through the person.
- gleif: an FCC holding company owns the licensee; its foreign parent appears only in
  GLEIF-shaped records of a separate LEI entity, joined to the holding company by a match
  link. Most matches are automatic rank-1 matches at or above the unverified threshold
  (only the unverified view uses them); two are user-confirmed (every view uses them); two
  score below the threshold (no view uses them).

Each plant states up front which views should find it, so the report shows expected vs.
actual and nothing is tuned after the fact.

    python -m teleownermap.planted make-copy   # data/planted/teleownermap_planted.duckdb
    python -m teleownermap.planted plant       # insert the plants into the copy
    python -m teleownermap.planted run         # score them, write results/planted.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.ingest.hashing import hash_address, hash_value, load_or_create_key
from teleownermap.matching import shared
from teleownermap.matching.run import UNVERIFIED_THRESHOLD
from teleownermap.metrics.from_db import VIEWS, FilingRule, View, analyze_entity, filing_rule
from teleownermap.metrics.ownership import public_shareholders, unknown_owner
from teleownermap.schema import connect

MAIN_DB = DEFAULT_DATA_DIR / "teleownermap.duckdb"
COPY_DB = DEFAULT_DATA_DIR / "planted" / "teleownermap_planted.duckdb"
OUT = Path(__file__).resolve().parents[2] / "results" / "planted.md"
PREFIX = "planted:"
SOURCE_ID = "planted:source"
SEED = 20261123
SNAPSHOT = dt.date(2026, 10, 25)
TEST_KEY = b"planted-structures-test-key"  # tests only; `plant` uses the installation key
EPS = 1e-9
MARKER_DDL = """
CREATE TABLE IF NOT EXISTS planted_marker (
    copy_of    VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL,
    note       VARCHAR NOT NULL
)
"""


@dataclass
class Plant:
    plant_id: str
    pattern: str
    variant: str
    licensee: str
    hidden_owner: str
    description: str
    expected: dict[str, bool]
    entities: list[tuple[str, str, str]] = field(default_factory=list)  # id, type, name
    relationships: list[dict] = field(default_factory=list)
    matches: list[tuple[str, str, str, float, int]] = field(default_factory=list)
    confirmed: list[str] = field(default_factory=list)  # match_ids reviewed "confirmed"
    attributes: list[dict] = field(default_factory=list)  # hashed contact details
    nominee: str | None = None  # the listed holder, for the "shares contact details" check
    expected_shared: bool | None = None  # nominee and hidden owner share a contact detail


# -- generation ------------------------------------------------------------------------


def _rel(plant: Plant, n: int, owner: str, subject: str, graph: str, interest: str,
         lo: float | None, hi: float | None, status: str = "stated", **extra) -> dict:  # fmt: skip
    return {
        "rel_id": f"{plant.plant_id}/rel{n}", "interested_party_id": owner,
        "subject_entity_id": subject, "interest_type": interest, "graph": graph,
        "share_min": lo, "share_max": hi, "assertion_status": status,
        "filing_date": extra.get("filing_date"), "labels": ["planted", *extra.get("labels", [])],
    }  # fmt: skip


def _share(rng: random.Random) -> float:
    """A controlling share: 100% most of the time, otherwise 51-90%."""
    return 1.0 if rng.random() < 0.6 else round(rng.uniform(0.51, 0.9), 2)


def _contact(eid: str, kind: str, key: bytes, i: int) -> dict:
    """A synthetic contact detail, hashed exactly as the FCC import hashes a person's.
    The address and email are fake and unique to one plant, so only its pair shares them."""
    row = {"attribute_id": f"{eid}/{kind}", "entity_id": eid, "name": kind, "value": None,
           "is_sensitive": True, "hmac_full": None, "hmac_zip": None,
           "hmac_city": None}  # fmt: skip
    if kind == "address":
        h = hash_address(key, street=f"{i} Planted Test Way", street2=f"Suite N{i:02d}",
                         city="Planted Testville", state="ZZ", zip_code="00000",
                         country=None)  # fmt: skip
        row.update(hmac_full=h.full, hmac_zip=h.zip, hmac_city=h.city)
    else:  # a contact person's email, as FCC's records list one per filing
        row["hmac_full"] = hash_value(key, "email", f"contact{i:02d}@planted-test.invalid")
    return row


def generate(seed: int = SEED, key: bytes = TEST_KEY) -> list[Plant]:
    """The ~30 plants, deterministic for a given seed and hash key (pass the installation's
    key when planting, so contact hashes are made exactly like real ones)."""
    rng = random.Random(seed)
    plants: list[Plant] = []
    every = dict.fromkeys(VIEWS, True)
    none_ = dict.fromkeys(VIEWS, False)

    # Shell chains: hops 2-5, twice each, plus 3 and 4 once more; first five documented.
    for i, hops in enumerate([2, 3, 4, 5, 3, 2, 3, 4, 5, 4], start=1):
        gap = i > 5
        pid = f"{PREFIX}shell{i:02d}"
        lic, owner = f"{pid}:licensee", f"{pid}:owner"
        expected = dict(documented=not gap, unverified=not gap, named_upstream=True)
        variant = "named-only gap" if gap else "documented chain"
        p = Plant(pid, "shell", variant, lic, owner, "", expected)
        p.entities.append((lic, "company", f"PLANTED Shell Test {i:02d} Licensee LLC"))
        owner_type = "person" if rng.random() < 0.5 else "company"
        p.entities.append((owner, owner_type, f"PLANTED Hidden Owner S{i:02d}"))
        chain = [lic] + [f"{pid}:shell{k}" for k in range(1, hops)]
        for k, sid in enumerate(chain[1:], start=1):
            p.entities.append((sid, "company", f"PLANTED Shell {i:02d}-{k} Holdings LLC"))
        n = 0
        for lower, upper in zip(chain, chain[1:], strict=False):
            n += 1
            p.relationships.append(_rel(p, n, upper, lower, "equity", "shareholding",
                                        *(2 * (_share(rng),))))  # fmt: skip
        top = _share(rng)
        if gap:  # the top shell never files; the licensee's filing names the hidden owner
            p.relationships.append(_rel(p, n + 1, owner, lic, "none", "named_indirect_holder",
                                        None, top, filing_date=dt.date(2025, 6, 30)))  # fmt: skip
            p.description = (f"{hops - 1} documented shell level(s) above the licensee; the "
                             f"top shell has no filing, and the licensee's own filing names the "
                             f"hidden owner as an indirect holder (up to {top:.0%})")  # fmt: skip
        else:
            p.relationships.append(_rel(p, n + 1, owner, chain[-1], "equity", "shareholding",
                                        top, top))  # fmt: skip
            p.description = (f"{hops} documented hops from the licensee to the hidden owner "
                             f"(top share {top:.0%})")  # fmt: skip
        plants.append(p)

    # Nominees: a person registered as holder acts for the hidden owner. Five arrangements
    # are stated (an alleged nominee link), three leave only a clue (the holder and the
    # hidden owner share an address or a contact person, nothing else), two are fully secret.
    # (kind, sits above a shell, clue)
    designs = [("stated", False, None), ("stated", False, None), ("stated", False, None),
               ("stated", True, None), ("stated", True, None),
               ("clue-only", False, "address"), ("clue-only", True, "address"),
               ("clue-only", False, "email"),
               ("secret", False, None), ("secret", True, None)]  # fmt: skip
    for i, (kind, above, clue) in enumerate(designs, start=1):
        pid = f"{PREFIX}nominee{i:02d}"
        lic, owner, nom = f"{pid}:licensee", f"{pid}:owner", f"{pid}:nominee"
        p = Plant(pid, "nominee", "", lic, owner, "",
                  dict(every) if kind == "stated" else dict(none_))  # fmt: skip
        p.nominee, p.expected_shared = nom, kind == "clue-only"
        p.entities += [(lic, "company", f"PLANTED Nominee Test {i:02d} Licensee LLC"),
                       (nom, "person", f"PLANTED Registered Holder N{i:02d}"),
                       (owner, rng.choice(["person", "company"]),
                        f"PLANTED Hidden Owner N{i:02d}")]  # fmt: skip
        held = lic
        if above:  # the nominee sits one shell above the licensee
            shell = f"{pid}:shell1"
            p.entities.append((shell, "company", f"PLANTED Nominee {i:02d} Holdings LLC"))
            p.relationships.append(_rel(p, 0, shell, lic, "equity", "shareholding", 1.0, 1.0))
            held = shell
        stake = _share(rng)
        p.relationships.append(_rel(p, 1, nom, held, "equity", "shareholding", stake, stake))
        where = "shell" if above else "licensee"
        p.variant = f"{kind}, {'above a shell' if above else 'on the licensee'}"
        if kind == "stated":
            # How much of the holding the nominee holds for the hidden owner: all, or a range.
            lo, hi = (1.0, 1.0) if i % 2 else (0.5, 1.0)
            p.relationships.append(_rel(p, 2, owner, nom, "nominee", "nominee_for", lo, hi,
                                        status="alleged"))  # fmt: skip
            p.variant += ", nominee for all" if lo == 1.0 else ", nominee for 50-100%"
            p.description = (f"registered holder ({stake:.0%}) of the {where} is alleged to be "
                             f"a nominee for the hidden owner ({lo:.0%}-{hi:.0%} of the "
                             "holding)")  # fmt: skip
        elif kind == "clue-only":
            p.attributes += [_contact(nom, clue, key, i), _contact(owner, clue, key, i)]
            p.variant += f", shared {'address' if clue == 'address' else 'contact person'}"
            what = "an address" if clue == "address" else "a contact person"
            p.description = (
                f"registered holder ({stake:.0%}) of the {where}; no nominee "
                f"statement, but the holder and the hidden owner share {what}"
            )
        else:
            p.description = (
                f"registered holder ({stake:.0%}) of the {where}; no statement "
                "and no shared contact detail link it to the hidden owner"
            )
        plants.append(p)

    # GLEIF: a foreign parent known only from GLEIF-shaped records of a matched LEI entity.
    kinds = ["unverified"] * 6 + ["confirmed"] * 2 + ["below threshold"] * 2
    countries = ["KY", "VG", "LU", "CY", "NL", "HK", "BM", "IE", "SG", "PA"]
    for i, kind in enumerate(kinds, start=1):
        pid = f"{PREFIX}gleif{i:02d}"
        lic, hold = f"{pid}:licensee", f"{pid}:holdco"
        lei_hold, owner = f"{pid}:lei:holdco", f"{pid}:lei:parent"
        expected = {"unverified": dict(documented=False, unverified=True, named_upstream=False),
                    "confirmed": dict(every), "below threshold": dict(none_)}[kind]  # fmt: skip
        p = Plant(pid, "gleif", f"match {kind}", lic, owner, "", expected)
        p.entities += [(lic, "company", f"PLANTED GLEIF Test {i:02d} Licensee LLC"),
                       (hold, "company", f"PLANTED Holdco G{i:02d} Inc."),
                       (lei_hold, "company", f"PLANTED HOLDCO G{i:02d} INC"),
                       (owner, "company",
                        f"PLANTED Offshore Parent G{i:02d} Ltd ({countries[i - 1]})")]  # fmt: skip
        stake = _share(rng)
        p.relationships.append(_rel(p, 1, hold, lic, "equity", "shareholding", stake, stake))
        parent_pct = round(rng.uniform(0.6, 1.0), 2)
        gl = ["gleif_is_directly_consolidated_by", "gleif_consolidation_pct_not_defined_as_equity"]
        p.relationships.append(_rel(p, 2, owner, lei_hold, "control",
                                    "accounting_consolidation", None, None,
                                    labels=gl[:1]))  # fmt: skip
        p.relationships.append(_rel(p, 3, owner, lei_hold, "equity", "shareholding",
                                    parent_pct, parent_pct, labels=gl))  # fmt: skip
        score = {"below threshold": round(rng.uniform(0.7, 0.88), 3)}.get(
            kind, round(rng.uniform(0.91, 0.99), 3)
        )
        mid = f"{pid}/match"
        p.matches.append((mid, hold, lei_hold, score, 1))
        if kind == "confirmed":
            p.confirmed.append(mid)
        p.description = (f"FCC holdco ({stake:.0%} of the licensee) matched to an LEI record "
                         f"(score {score:.3f}, {kind}); GLEIF says a {countries[i - 1]} parent "
                         f"consolidates {parent_pct:.0%} of it")  # fmt: skip
        plants.append(p)
    return plants


# -- the copy and its guard ------------------------------------------------------------


def make_copy(src: Path = MAIN_DB, dst: Path = COPY_DB) -> Path:
    """Copy the database file and mark the copy. The source is only read."""
    src, dst = Path(src), Path(dst)
    if Path(f"{src}.wal").exists():
        raise SystemExit(f"{src}.wal exists: another program may be writing; try again later")
    if dst.resolve() == src.resolve():
        raise SystemExit("the copy can't be the source")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    con = duckdb.connect(str(dst))
    con.execute(MARKER_DDL)
    con.execute("INSERT INTO planted_marker VALUES (?, ?, ?)",
                [str(src), dt.datetime.now(dt.UTC),
                 "TEST COPY: contains planted structures (IDs starting 'planted:')"])  # fmt: skip
    con.close()
    return dst


def check_copy(con: duckdb.DuckDBPyConnection, path: str | Path) -> None:
    """Refuse anything that isn't a marked copy (never the main database)."""
    if str(path) != ":memory:" and Path(path).resolve() == MAIN_DB.resolve():
        raise SystemExit(f"refusing to plant into the main database {MAIN_DB}")
    marked = con.execute("SELECT count(*) FROM information_schema.tables "
                         "WHERE table_name = 'planted_marker'").fetchone()[0]  # fmt: skip
    if not marked or not con.execute("SELECT count(*) FROM planted_marker").fetchone()[0]:
        raise SystemExit(f"{path} has no planted_marker row; run `make-copy` first")


# -- planting --------------------------------------------------------------------------


def remove_plants(con: duckdb.DuckDBPyConnection) -> None:
    like = f"{PREFIX}%"
    con.execute("DELETE FROM reviews WHERE target_id LIKE ?", [like])
    con.execute("DELETE FROM match_links WHERE match_id LIKE ?", [like])
    con.execute("DELETE FROM relationships WHERE rel_id LIKE ?", [like])
    con.execute("DELETE FROM attributes WHERE attribute_id LIKE ?", [like])
    con.execute("DELETE FROM entities WHERE entity_id LIKE ?", [like])
    con.execute("DELETE FROM records WHERE record_id LIKE ?", [like])
    con.execute("DELETE FROM sources WHERE source_id = ?", [SOURCE_ID])


def plant(con: duckdb.DuckDBPyConnection, plants: list[Plant], path: str | Path) -> None:
    """Insert the plants (replacing any earlier ones) into a marked copy."""
    check_copy(con, path)
    for p in plants:
        assert all(x.startswith(PREFIX) for x in [p.plant_id, *(e[0] for e in p.entities)])
    # DuckDB can't delete a row and the rows referencing it in one transaction, so earlier
    # plants are removed statement by statement (child tables first) before the insert.
    remove_plants(con)
    con.execute("BEGIN")
    con.execute(
        "INSERT INTO sources (source_id, source_type, publisher, title, retrieved_at, sha256, "
        "license, snapshot_label) VALUES (?, 'planted_test', 'teleownermap planted-structure "
        "test (synthetic, not a real filing)', 'Planted structures', ?, 'synthetic', "
        "'synthetic test data', ?)",
        [SOURCE_ID, dt.datetime.now(dt.UTC), SNAPSHOT.isoformat()],
    )
    for p in plants:
        rec = f"{p.plant_id}/record"
        con.execute("INSERT INTO records VALUES (?, ?, ?, ?, 'planted/1')",
                    [rec, SOURCE_ID, p.plant_id,
                     json.dumps({"pattern": p.pattern, "variant": p.variant,
                                 "description": p.description,
                                 "expected": p.expected})])  # fmt: skip
        for eid, etype, name in p.entities:
            con.execute("INSERT INTO entities (entity_id, entity_type, labels) VALUES (?, ?, ?)",
                        [eid, etype, ["planted"]])  # fmt: skip
            con.execute("INSERT INTO attributes (attribute_id, entity_id, name, value, record_id) "
                        "VALUES (?, ?, 'name', ?, ?)", [f"{eid}/name", eid, name, rec])  # fmt: skip
        for r in p.relationships:
            con.execute(
                "INSERT INTO relationships (rel_id, interested_party_id, subject_entity_id, "
                "interest_type, graph, share_min, share_max, filing_date, basis, "
                "assertion_status, labels, record_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "'documented', ?, ?, ?)",
                [r["rel_id"], r["interested_party_id"], r["subject_entity_id"],
                 r["interest_type"], r["graph"], r["share_min"], r["share_max"],
                 r["filing_date"], r["assertion_status"], r["labels"], rec],
            )  # fmt: skip
        for a in p.attributes:
            con.execute(
                "INSERT INTO attributes (attribute_id, entity_id, name, value, is_sensitive, "
                "hmac_full, hmac_zip, hmac_city, record_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [a["attribute_id"], a["entity_id"], a["name"], a["value"], a["is_sensitive"],
                 a["hmac_full"], a["hmac_zip"], a["hmac_city"], rec],
            )  # fmt: skip
        for mid, a, b, score, rank in p.matches:
            con.execute("INSERT INTO match_links VALUES (?, ?, ?, 'planted/1', ?, ?)",
                        [mid, a, b, score, rank])  # fmt: skip
        for mid in p.confirmed:
            con.execute("INSERT INTO reviews VALUES (?, 'match', ?, 'confirmed', ?, ?)",
                        [f"{mid}/review", mid, "planted: confirmed by the test setup",
                         dt.datetime.now(dt.UTC)])  # fmt: skip
    con.execute("COMMIT")
    # "Shares contact details" evidence comes from the real builder, run on the copy over
    # FRN entities as usual plus the planted ones.
    shared.build(con, entity_prefixes=("frn:", PREFIX))


# -- scoring ---------------------------------------------------------------------------


@dataclass
class Score:
    plant: Plant
    found: dict[View, bool]
    ranges: dict[View, tuple[float, float]]
    control_hops: dict[View, int | None]
    shared: bool | None = None  # nominee and hidden owner in one shared_contacts row


def _shares_contact(con: duckdb.DuckDBPyConnection, a: str, b: str) -> bool:
    return (
        con.execute(
            "SELECT count(*) FROM shared_contacts "
            "WHERE list_contains(entity_ids, ?) AND list_contains(entity_ids, ?)",
            [a, b],
        ).fetchone()[0]
        > 0
    )


def score(con: duckdb.DuckDBPyConnection, plants: list[Plant], snapshot: dt.date = SNAPSHOT,
          rule: FilingRule | None = None) -> list[Score]:  # fmt: skip
    """A company with no recorded owners passes its share on to its own unknown owner (or
    public shareholders), so the hidden owner's share is the sum over those endpoints."""
    rule = filing_rule(con) if rule is None else rule
    out = []
    for p in plants:
        res = analyze_entity(con, p.licensee, snapshot, rule=rule)
        ends = (p.hidden_owner, unknown_owner(p.hidden_owner), public_shareholders(p.hidden_owner))
        ranges = {}
        for v in VIEWS:
            probs = res[v].ownership.probabilities
            spans = [probs.get(e, (0.0, 0.0)) for e in ends]
            ranges[v] = (min(1.0, sum(a for a, _ in spans)), min(1.0, sum(b for _, b in spans)))
        out.append(Score(
            p,
            found={v: ranges[v][1] > EPS for v in VIEWS},
            ranges=ranges,
            control_hops={v: res[v].control.get(p.hidden_owner) for v in VIEWS},
            shared=_shares_contact(con, p.nominee, p.hidden_owner) if p.nominee else None,
        ))  # fmt: skip
    return out


def _pct(lo: float, hi: float) -> str:
    return f"{lo:.0%}" if abs(hi - lo) < 0.005 else f"{lo:.0%}–{hi:.0%}"


def _count(scores: list[Score], view: View) -> str:
    found = sum(s.found[view] for s in scores)
    return f"{found} (expected {sum(s.plant.expected[view] for s in scores)})"


def _shared_count(scores: list[Score]) -> str:
    checked = [s for s in scores if s.shared is not None]
    if not checked:
        return "—"
    found = sum(bool(s.shared) for s in checked)
    return f"{found} (expected {sum(bool(s.plant.expected_shared) for s in checked)})"


def _unexpected(s: Score) -> bool:
    return any(s.found[v] != s.plant.expected[v] for v in VIEWS) or (
        s.shared is not None and s.shared != s.plant.expected_shared
    )


def report(scores: list[Score], snapshot: dt.date = SNAPSHOT) -> str:
    lines = [
        "# Planted structures",
        "",
        f"Snapshot {snapshot}. Generated by `python -m teleownermap.planted run` on the marked "
        "test copy (`data/planted/teleownermap_planted.duckdb`); every planted ID starts with "
        "`planted:` and each plant has its own synthetic licensee. A plant is **found** in a "
        "view when the hidden owner's probability range is above zero. For nominee plants, "
        "**shares contact details** means the listed holder and the hidden owner appear "
        "together in a `shared_contacts` row (built by `teleownermap.matching.shared` on the "
        "copy). Expected outcomes were fixed when the plants were designed (unverified match "
        f"threshold {UNVERIFIED_THRESHOLD}).",
        "",
        "## Plants found per view (expected count in parentheses)",
        "",
        "| Pattern | Variant | Plants | " + " | ".join(VIEWS) + " | Shares contact details |",
        "|---|---|---|" + "---|" * (len(VIEWS) + 1),
    ]
    groups: dict[tuple[str, str], list[Score]] = {}
    for s in scores:
        variant = s.plant.variant.split(",")[0] if s.plant.pattern == "nominee" else s.plant.variant
        groups.setdefault((s.plant.pattern, variant), []).append(s)
    for (pattern, variant), ss in groups.items():
        cells = [_count(ss, v) for v in VIEWS] + [_shared_count(ss)]
        lines.append(f"| {pattern} | {variant} | {len(ss)} | " + " | ".join(cells) + " |")
    total = [_count(scores, v) for v in VIEWS] + [_shared_count(scores)]
    lines.append(f"| **all** | | {len(scores)} | " + " | ".join(total) + " |")
    mismatches = [s for s in scores if _unexpected(s)]
    lines += ["", f"Plants whose result differs from the expected one: {len(mismatches)}"
              + ("." if not mismatches else ": " + ", ".join(s.plant.plant_id for s in mismatches)),
              "", "## Plants", "",
              "| Plant | Pattern | Variant | Description | "
              + " | ".join(f"{v} (range)" for v in VIEWS)
              + " | Shares contact details | Control reach |",
              "|---|---|---|---|" + "---|" * (len(VIEWS) + 2)]  # fmt: skip
    for s in scores:
        cells = []
        for v in VIEWS:
            mark = "found" if s.found[v] else "not found"
            flag = "" if s.found[v] == s.plant.expected[v] else " **(unexpected)**"
            cells.append(f"{mark} {_pct(*s.ranges[v])}{flag}")
        hops = {v: h for v, h in s.control_hops.items() if h is not None}
        ctrl = ", ".join(f"{v} {h} hops" for v, h in hops.items()) or "—"
        if s.shared is None:
            sh = "—"
        else:
            sh = ("yes" if s.shared else "no") + (
                "" if s.shared == s.plant.expected_shared else " **(unexpected)**"
            )
        head = f"| `{s.plant.plant_id}` | {s.plant.pattern} | {s.plant.variant} | "
        lines.append(head + f"{s.plant.description} | " + " | ".join(cells)
                     + f" | {sh} | {ctrl} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Planted-structure test on a marked copy.")
    parser.add_argument("command", choices=["make-copy", "plant", "run"])
    parser.add_argument("--copy", type=Path, default=COPY_DB)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    if args.command == "make-copy":
        print(f"Copying {MAIN_DB} to {args.copy} ...", flush=True)
        print(f"Marked test copy: {make_copy(MAIN_DB, args.copy)}")
        return
    con = connect(args.copy)
    check_copy(con, args.copy)
    plants = generate(args.seed, load_or_create_key())
    if args.command == "plant":
        plant(con, plants, args.copy)
        print(f"Planted {len(plants)} structures into {args.copy}.")
        return
    scores = score(con, plants)
    OUT.write_text(report(scores))
    wrong = sum(_unexpected(s) for s in scores)
    print(f"Wrote {OUT}: {len(scores)} plants, {wrong} with unexpected results.")


if __name__ == "__main__":
    main()

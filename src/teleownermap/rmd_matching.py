"""Report on the RMD name-matching run in the staging file (all links unverified).

Reads `data/rmd_staging.duckdb` read-only (written by `python -m teleownermap.matching.rmd
run`) and writes results/rmd_matching.md: per target (FCC, GLEIF) how many RMD providers
have any candidate, a rank-1 candidate at score >= the 0.9 unverified threshold, and an
exact-cleaned-name partner (any score, from `rmd_exact_names`, and among the stored
candidates), split by whether the provider's FRN was already in the database before the
RMD import (headline: the providers it was not). Precision comes from the hand labels in
`ground_truth/staging_match_labels.csv` (sample `rmd`) once all are labeled. No
main-database access, no change to any other results file.

With `--db` (a merged database copy, e.g. variant B, decisions 2026-12-05) the same counts
come from that database's own retrained FCC and GLEIF links, read with the provider as the
linked entity (as in the unverified view); provider groups and exact-name pairs still come
from the staging file, and the hand labels are re-placed by the database's ranks and scores.

    python -m teleownermap.rmd_matching [--staging PATH] [--out results/rmd_matching.md]
    python -m teleownermap.rmd_matching --db data/teleownermap.merged_b.duckdb \
        --out results/merged_b/rmd_matching.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from teleownermap.ingest.download import DEFAULT_DATA_DIR
from teleownermap.matching import staging_eval
from teleownermap.matching.run import UNVERIFIED_THRESHOLD

ROOT = Path(__file__).resolve().parents[2]
STAGING_DB = DEFAULT_DATA_DIR / "rmd_staging.duckdb"
OUT = ROOT / "results" / "rmd_matching.md"
TARGETS = (("fcc", "FCC (licensing/ownership FRNs)"), ("gleif", "GLEIF (LEIs)"))
GROUPS = (("new", "FRN not in the database before the RMD import"),
          ("before", "FRN already in the database"),
          ("all", "All RMD providers"))  # fmt: skip


def _pct(n: int, d: int) -> str:
    return f"{n:,} ({100 * n / d:.1f}%)" if d else f"{n:,}"


def _where(group: str) -> str:
    return {"new": "NOT coalesce(p.in_db_before, FALSE)", "before": "p.in_db_before",
            "all": "TRUE"}[group]  # fmt: skip


def counts(con: duckdb.DuckDBPyConnection, threshold: float = UNVERIFIED_THRESHOLD) -> dict:
    """Provider counts per (group, target), with target 'either' = FCC or GLEIF."""
    prov = dict(con.execute(
        "SELECT 'total', count(*) FROM rmd_providers UNION ALL "
        "SELECT 'matched', count(*) FILTER (matched) FROM rmd_providers UNION ALL "
        "SELECT 'left_out', count(*) FILTER (NOT matched) FROM rmd_providers"
    ).fetchall())  # fmt: skip
    out: dict = {"providers": prov, "groups": {}}
    for g, _ in GROUPS:
        size, person, no_name = con.execute(
            "SELECT count(*) FILTER (p.matched), "
            "count(*) FILTER (NOT p.matched AND p.entity_type = 'person'), "
            "count(*) FILTER (NOT p.matched AND p.entity_type IS DISTINCT FROM 'person') "
            f"FROM rmd_providers p WHERE {_where(g)}"
        ).fetchone()
        per = {"size": size, "person": person, "no_name": no_name}
        for t in ("fcc", "gleif", "either"):
            tw = "TRUE" if t == "either" else f"l.target = '{t}'"
            per[t] = dict(zip(("candidates", "rank1", "exact"), con.execute(f"""
                SELECT count(DISTINCT l.entity_a),
                       count(DISTINCT l.entity_a) FILTER (l.rank = 1 AND l.score >= ?),
                       count(DISTINCT l.entity_a) FILTER (l.exact_name)
                FROM rmd_match_links l JOIN rmd_providers p ON p.entity_id = l.entity_a
                WHERE p.matched AND {_where(g)} AND {tw}
            """, [threshold]).fetchone(), strict=True))  # fmt: skip
            tx = "TRUE" if t == "either" else f"e.target = '{t}'"
            per[t]["exact_any"], per[t]["exact_any_pairs"] = con.execute(f"""
                SELECT count(DISTINCT e.entity_a), count(*)
                FROM rmd_exact_names e JOIN rmd_providers p ON p.entity_id = e.entity_a
                WHERE p.matched AND {_where(g)} AND {tx}
            """).fetchone()  # fmt: skip
        out["groups"][g] = per
    return out


MODEL_TARGETS = {"org_fcc": "fcc", "org_gleif": "gleif"}


def merged_view(staging: Path, db: Path) -> duckdb.DuckDBPyConnection:
    """In-memory connection with `rmd_providers` and `rmd_exact_names` from the staging file
    and `rmd_match_links` rebuilt from `db`'s own FCC and GLEIF links (provider as
    entity_a), so `counts` and the label re-placement read a merged database unchanged."""
    con = duckdb.connect()
    con.execute(f"ATTACH '{staging}' AS s (READ_ONLY)")
    con.execute(f"ATTACH '{db}' AS b (READ_ONLY)")
    con.execute("CREATE VIEW rmd_providers AS SELECT * FROM s.rmd_providers")
    con.execute("CREATE VIEW rmd_exact_names AS SELECT * FROM s.rmd_exact_names")
    cases = " ".join(f"WHEN '{m}' THEN '{t}'" for m, t in MODEL_TARGETS.items())
    con.execute(f"""
        CREATE VIEW rmd_match_links AS
        SELECT l.match_id, l.entity_a, l.entity_b, l.target, l.model_version, l.score,
               l.rank, e.entity_a IS NOT NULL AS exact_name
        FROM (SELECT *, CASE regexp_extract(model_version, '-(org_fcc|org_gleif)-', 1)
                        {cases} END AS target
              FROM b.match_links) l
        JOIN s.rmd_providers p ON p.entity_id = l.entity_a
        LEFT JOIN s.rmd_exact_names e ON e.entity_a = l.entity_a AND e.entity_b = l.entity_b
        WHERE l.target IS NOT NULL
    """)  # fmt: skip
    return con


def merged_runs(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Model version per run (org_fcc, org_gleif) of the attached merged database."""
    rows = con.execute(
        "SELECT DISTINCT regexp_extract(model_version, '-(org_fcc|org_gleif)-', 1), "
        "model_version FROM b.match_links WHERE regexp_matches(model_version, "
        "'-(org_fcc|org_gleif)-')"
    ).fetchall()
    return dict(sorted(rows))


def replaced(
    con: duckdb.DuckDBPyConnection,
    rows: list[dict[str, str]],
    threshold: float = UNVERIFIED_THRESHOLD,
) -> tuple[staging_eval.Result, int, int]:
    """The `rmd` labels re-placed by the merged links: a Result over the labeled pairs that
    are still a rank-1 link at the threshold, plus how many are stored but no longer one,
    and how many are no longer stored at all."""
    res = staging_eval.Result("rmd", 0, 0, 0, 0)
    moved = gone = 0
    for r in rows:
        if r["sample"] != "rmd":
            continue
        hit = con.execute("SELECT rank, score FROM rmd_match_links WHERE entity_a = ? AND "
                          "entity_b = ?", [r["left_id"], r["right_id"]]).fetchone()  # fmt: skip
        if hit is None:
            gone += 1
        elif hit[0] == 1 and hit[1] >= threshold:
            res.total += 1
            if r["label"]:
                setattr(res, r["label"], getattr(res, r["label"]) + 1)
        else:
            moved += 1
    return res, moved, gone


def last_run(con: duckdb.DuckDBPyConnection) -> tuple[str, list[str], dict] | None:
    row = con.execute(
        "SELECT run_id, snapshot_labels, parameters FROM runs "
        "WHERE run_id LIKE 'match:rmd:%' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    return (row[0], list(row[1] or []), json.loads(row[2] or "{}")) if row else None


def _left_out(per: dict) -> str:
    why = [f"{per['no_name']:,} with no usable name" if per["no_name"] else "",
           f"{per['person']:,} typed as a person" if per["person"] else ""]  # fmt: skip
    return "".join(f"; {w}" for w in why if w)


def report(
    con: duckdb.DuckDBPyConnection, labels: Path = staging_eval.LABELS, db: Path | None = None
) -> str:
    c = counts(con)
    run = None if db else last_run(con)
    p = c["providers"]
    lines = [
        "# RMD name matching (" + ("unverified)" if db else "staging, unverified)"),
        "",
    ]
    if db:
        lines += [
            "Generated by `python -m teleownermap.rmd_matching --db` from "
            f"`{_rel(db)}`: the database's own FCC and GLEIF links (matching retrained "
            "with the RMD and NANP names), read with the RMD provider as the linked entity, "
            "as in the unverified view. Provider groups and exact-name pairs come from "
            "`data/rmd_staging.duckdb`. Every link here is a *possible* match, not verified.",
            "",
            "- Models: " + ", ".join(f"{k} `{v}`" for k, v in merged_runs(con).items()),
            "- Targets include other RMD providers' FRNs (they are FCC entities in this "
            "database), and a provider is never matched to its own FRN.",
        ]
    else:
        lines += [
            "Generated by `python -m teleownermap.rmd_matching` from "
            "`data/rmd_staging.duckdb` (`python -m teleownermap.matching.rmd run`). Every "
            "link here is a *possible* match, not verified; nothing is loaded into the main "
            "database and no other results file changes.",
            "",
        ]
    if run:
        run_id, sources, params = run
        models = params.get("model_versions", {})
        lines += [
            f"- Run: `{run_id}`; sources: {', '.join(f'`{s}`' for s in sources) or '—'}",
            "- Models: the saved November models, no retraining, saved priors and m/u "
            "values kept as they are: "
            + (", ".join(f"{k} `{v}`" for k, v in models.items()) or "—"),
            f"- Kept: pairs at match weight ≥ {params.get('min_weight', 0)}, top "
            f"{params.get('top_k', '?')} candidates per provider and target; rank-1 "
            f"threshold {params.get('unverified_threshold', UNVERIFIED_THRESHOLD)}.",
        ]
    lines += [
        f"- RMD providers: {p.get('total', 0):,}; matched {p.get('matched', 0):,}; left out "
        f"{p.get('left_out', 0):,} (typed as a person in FCC records, or no usable cleaned "
        "name).",
        "",
    ]
    for g, title in GROUPS:
        per = c["groups"][g]
        n = per["size"]
        lines += [
            f"## {title}: {n + per['person'] + per['no_name']:,} providers "
            f"({n:,} matched{_left_out(per)})",
            "",
            "| Target | Any candidate kept | Rank-1 score ≥ "
            f"{UNVERIFIED_THRESHOLD} | Exact-name partner, any score: providers (pairs) | "
            "Exact name among kept candidates |",
            "|---|---|---|---|---|",
        ]
        for t, label in (*TARGETS, ("either", "FCC or GLEIF")):
            x = per[t]
            lines.append(
                f"| {label} | {_pct(x['candidates'], n)} | {_pct(x['rank1'], n)} | "
                f"{_pct(x['exact_any'], n)} ({x['exact_any_pairs']:,}) | "
                f"{_pct(x['exact'], n)} |"
            )
        lines.append("")
    lines += [
        "## Notes",
        "",
        "- Percentages are of the matched providers in the section's group.",
        '- "Candidates kept": '
        + (
            "the stored links, top 5 per entity."
            if db
            else "pairs at match weight ≥ 0, top 5 per provider and target."
        ),
        '- "Exact-name partner, any score": some cleaned name of the provider equals one '
        "of the entity's, before any scoring or cut (`rmd_exact_names`). "
        + (
            "Most such pairs are not among the kept candidates, so the last column is much smaller."
            if db
            else "Most such pairs fall below match weight 0 (a name alone "
            "doesn't beat the saved low priors), so the last column, exact names among the "
            "kept candidates, is much smaller."
        ),
    ]
    if db:
        to_rmd, fcc = con.execute(f"""
            SELECT count(*) FILTER (t.entity_id IS NOT NULL
                                    AND NOT coalesce(t.in_db_before, FALSE)), count(*)
            FROM rmd_match_links l JOIN rmd_providers p ON p.entity_id = l.entity_a
            LEFT JOIN rmd_providers t ON t.entity_id = l.entity_b
            WHERE l.target = 'fcc' AND l.rank = 1 AND l.score >= {UNVERIFIED_THRESHOLD}
              AND p.matched AND NOT coalesce(p.in_db_before, FALSE)
        """).fetchone()  # fmt: skip
        lines += [
            f"- Of the {fcc:,} rank-1 FCC links at ≥ {UNVERIFIED_THRESHOLD} for providers "
            f"new to the database, {to_rmd:,} go to another provider new to the database "
            "(an RMD-only FRN); the rest go to FRNs that were already loaded.",
            "- Exact-name pairs were found against the FRNs and LEIs loaded before the RMD "
            "import, so they leave out RMD-only FRNs as partners.",
        ]
    else:
        lines.append("- A provider is never matched to its own FRN (blocking rule kept from "
                     "the saved FCC model).")  # fmt: skip
    lines += ["", "## Precision (hand labels)", ""]
    rows = staging_eval.read(labels) if labels.exists() else []
    if db:
        res, moved, gone = replaced(con, rows)
        n = sum(r["sample"] == "rmd" for r in rows)
        lines += [
            f"The {n} hand-labeled RMD links (drawn from the staging run's rank-1 links at "
            f"score ≥ {UNVERIFIED_THRESHOLD}, seed 1204, one labeler; "
            "`ground_truth/staging_match_labels.csv`, sample `rmd`) re-placed by this "
            f"database's own ranks and scores: {res.total} {_are(res.total)} still a "
            f"rank-1 link at ≥ {UNVERIFIED_THRESHOLD}, {moved} {_are(moved)} stored but no "
            f"longer one, {gone} "
            f"{_are(gone)} no longer stored. Links only this database "
            "proposes were never labeled, so the precision is indicative.",
            "",
            f"- Labeled: {res.total} (same {res.same}, different {res.different}, unsure "
            f"{res.unsure})",
            "- Precision (unsure left out): "
            + staging_eval._rate(res.same, res.same + res.different),
            "- Worst case (unsure counted as different): "
            + staging_eval._rate(res.same, res.total),
        ]
        return "\n".join(lines) + "\n"
    lines += [
        f"A random 30 of the rank-1 links at score ≥ {UNVERIFIED_THRESHOLD} (FCC and GLEIF "
        "pooled, seed 1204), labeled by hand in `ground_truth/staging_match_labels.csv` "
        "(sample `rmd`); computed by `teleownermap.matching.staging_eval`.",
        "",
    ]
    rmd = staging_eval.evaluate(rows).get("rmd") if rows else None
    lines += staging_eval.section(rmd) if rmd else ["- Pending: no labeled sample yet."]
    return "\n".join(lines) + "\n"


def _are(n: int) -> str:
    return "is" if n == 1 else "are"


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> None:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--staging", type=Path, default=STAGING_DB)
    a.add_argument("--out", type=Path, default=OUT)
    a.add_argument("--labels", type=Path, default=staging_eval.LABELS)
    a.add_argument("--db", type=Path, help="merged database copy to read the links from")
    args = a.parse_args(argv)
    if not args.staging.exists():
        raise SystemExit(f"{args.staging} not found: run `python -m teleownermap.matching.rmd "
                         "run` first")  # fmt: skip
    if args.db and not args.db.exists():
        raise SystemExit(f"{args.db} not found")
    if args.db and args.out.resolve() == OUT.resolve():
        raise SystemExit("--db needs --out (e.g. results/merged_b/rmd_matching.md)")
    con = (merged_view(args.staging, args.db) if args.db
           else duckdb.connect(str(args.staging), read_only=True))  # fmt: skip
    args.out.write_text(report(con, args.labels, args.db))
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

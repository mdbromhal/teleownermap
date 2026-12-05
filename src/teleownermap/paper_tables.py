"""Results tables for the paper, as Markdown (to read) and LaTeX (to `\\input`).

Built from the generated results so the paper matches them exactly: the development cases
are recomputed from `ground_truth/graphs/` (fast, no database); match accuracy, planted
structures, negative controls and RMD coverage are read from their reports in `results/`;
data-scale counts and owner types for the negative-control alarms come from a read-only
look at the database. Rerun the underlying reports first if their inputs changed.

    python -m teleownermap.paper_tables [--db PATH] [--results DIR] [--out DIR]

Writes results/paper_tables.md and results/paper_tables.tex (booktabs; wide tables use
`table*`). For a merged variant, `--results` reads the reports from another folder (e.g.
results/merged_a/); a report missing there is read from results/ and listed in both outputs'
headers. `--out` sets the output folder (default results/).
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from teleownermap import ground_truth as gt
from teleownermap.known_parties import (
    FALSE_CAUSES,
    PARTIES,
    THRESHOLD,
    candidates,
    read_parties,
    score,
)
from teleownermap.negative_controls import CONTROLS, DEFAULT_DB, ROOT, frn_parents

RESULTS = ROOT / "results"
OUT_MD = RESULTS / "paper_tables.md"
OUT_TEX = RESULTS / "paper_tables.tex"
REPORTS = ("negative_controls.md", "nanp_coverage.md", "match_eval.md", "planted.md",
           "rmd_coverage.md", "rmd_matching.md")  # fmt: skip


def report_path(name: str, results: Path = RESULTS) -> Path:
    """`results/<name>` if the folder has it, else the main `results/` copy."""
    path = results / name
    return path if path.exists() else RESULTS / name


def fallbacks(results: Path = RESULTS) -> list[str]:
    """Reports read from the main `results/` because `results` lacks them."""
    return [n for n in REPORTS if report_path(n, results) != results / n]


@dataclass
class Table:
    label: str
    caption: str
    header: list[str]
    rows: list[list[str]]
    notes: list[str] = field(default_factory=list)
    wide: bool = False


# --- Markdown input -------------------------------------------------------------------


def md_table(text: str, after: str = "") -> tuple[list[str], list[list[str]]]:
    """The first Markdown table in `text` after the line starting with `after`."""
    lines = text.splitlines()
    i = next((n for n, line in enumerate(lines) if line.startswith(after)), 0) if after else 0
    while i < len(lines) and not lines[i].startswith("|"):
        i += 1
    block = []
    while i < len(lines) and lines[i].startswith("|"):
        block.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
        i += 1
    if len(block) < 2:
        raise ValueError(f"no table found after {after!r}")
    return block[0], block[2:]


def _plain(cell: str) -> str:
    return cell.replace("**", "").replace("`", "")


# --- Tables ---------------------------------------------------------------------------


def nanp_blocks(nanp_text: str) -> int:
    """Central office codes in the NANP staging file, from `results/nanp_coverage.md`."""
    _, rows = md_table(nanp_text, "## What the file holds")
    return int(next(r for r in rows if r[0].startswith("Central office codes"))[1]
               .replace(",", ""))  # fmt: skip


def data_scale(con: duckdb.DuckDBPyConnection, nanp_text: str | None = None) -> Table:
    names = {"fcc_uls_bulk": "FCC ULS bulk files (licenses, Form 602/175 ownership, "
                             "transfers)",
             "gleif_golden_copy": "GLEIF golden copy (promoted LEIs and parent chains)",
             "fcc_rmd": "FCC Robocall Mitigation Database (CSV export)",
             "fcc_exhibit": "Form 602 exhibits (user-downloaded PDFs, pages)",
             "nanpa_co_codes": "NANPA Central Office Code assignments (OCNs, number "
                               "blocks)"}  # fmt: skip
    rows = []
    types = set()
    for st, snaps, n in con.execute(
        "SELECT s.source_type, "
        "string_agg(DISTINCT s.snapshot_label, ', ' ORDER BY s.snapshot_label), count(*) "
        "FROM records r JOIN sources s USING (source_id) GROUP BY 1 ORDER BY 3 DESC"
    ).fetchall():
        rows.append([names.get(st, st), snaps or "", f"{n:,}"])
        types.add(st)
    in_db = "nanpa_co_codes" in types  # a merge variant (docs/decisions.md, 2026-12-04)
    if not in_db:
        nanp = (f"{nanp_blocks(nanp_text):,} code blocks (staging file)" if nanp_text
                else "staging file")  # fmt: skip
        rows.append(["NANPA Central Office Code assignments (OCNs, number blocks)",
                     "2026-11-23", nanp])  # fmt: skip
    ents = dict(con.execute("SELECT entity_type, count(*) FROM entities GROUP BY 1").fetchall())
    rels = dict(con.execute("SELECT graph, count(*) FROM relationships GROUP BY 1").fetchall())
    gleif = con.execute("SELECT count(*) FROM gleif_entities").fetchone()[0]
    links = con.execute("SELECT count(*) FROM match_links").fetchone()[0]
    lic = con.execute("SELECT count(*) FROM licenses").fetchone()[0]
    return Table(
        "tab:data", "Data loaded into the local database (source records per source).",
        ["Source", "Snapshot", "Records"], rows,
        [f"Entities: {ents.get('company', 0):,} companies, {ents.get('person', 0):,} "
         f"people, {ents.get('government', 0):,} governments, "
         f"{ents.get('unclassified', 0):,} unclassified; {lic:,} licenses. Statements: "
         f"{rels.get('equity', 0):,} equity links, {rels.get('control', 0):,} control "
         f"links, {rels.get('none', 0):,} other relationships (contacts, filers, named "
         f"indirect holders and holdings, transfers). {gleif:,} GLEIF entities staged; "
         f"{links:,} stored \"possibly same\" match candidates. "
         + ("NANP data is loaded, and the RMD and NANP names take part in entity matching."
            if in_db
            else "NANP data and the NANP and RMD name matching are kept in separate staging "
                 "files, not the main database.")],
    )  # fmt: skip


_RESCORED = re.compile(r"Labels re-placed by this database's own scores: (\d+) labeled pairs "
                       r"still stored(?: \((\d+) in a different stratum[^)]*\))?, (\d+) no "
                       r"longer stored")  # fmt: skip


def match_accuracy(text: str) -> Table:
    header, rows = md_table(text)
    m = _RESCORED.search(text)
    caption = "Entity-matching accuracy on 206 hand-labeled pairs (one labeler)."
    extra = []
    if m:  # a rerun evaluated with the November labels (merge variant B)
        caption = (
            f"Entity-matching accuracy after retraining, on {m.group(1)} of the 206 "
            "November hand-labeled pairs still proposed (one labeler; indicative)."
        )
        extra = [f"Labels re-placed by this version's own scores: {m.group(1)} pairs still "
                 f"stored ({m.group(2) or 0} in a different stratum), {m.group(3)} no longer "
                 "stored and left out; pairs only this version proposes were never labeled, "
                 "so these estimates are indicative."]  # fmt: skip
    return Table(
        "tab:match", caption,
        ["Run", "Precision, rank-1 at $\\geq$0.9", "Links at threshold",
         "Same entity among links below", "Est. same pairs below"],
        [[_plain(c) for c in r] for r in rows],
        ["Intervals are 95% Wilson intervals; estimates weight each stratum by its share of "
         "stored links. Recall is relative to the candidates the blocking rules proposed."]
        + extra,
    )  # fmt: skip


def _case_rows(graphs_dir: Path, closer: bool = False) -> list[list[str]]:
    """Disclosed vs full rows per case and start. With `closer`, the last column also lists
    controllers the full view reaches in fewer hops (e.g. alleged direct control)."""
    rows = []
    for case in gt.load_cases(graphs_dir):
        links = gt.load_links(graphs_dir / f"{case.case}.csv")
        results = gt.analyze_case(case, links)
        disclosed = {r.start: r for r in results if r.view == "disclosed"}
        for r in results:
            o = r.ownership
            if r.view == "full":
                before = disclosed[r.start].control
                added = sorted(set(r.control) - set(before))
                if closer:
                    added += [f"{p} ({before[p]}→{h} hops)" for p, h in sorted(r.control.items())
                              if p in before and h < before[p]]  # fmt: skip
                hidden = "; ".join(added) or "—"
            else:
                hidden = ""
            rows.append([
                case.case if r.view == "disclosed" else "", r.start if r.view == "disclosed"
                else "", r.view, gt._pct(o.unknown_share), gt._pct(o.public_share),
                gt._num(o.entropy_bits), gt._num(o.anonymity_set_size, "d"),
                gt._num(o.expected_hops), str(len(r.control)), hidden,
            ])  # fmt: skip
    return rows


def dev_cases(graphs_dir: Path = gt.DEFAULT_DIR) -> Table:
    rows = _case_rows(graphs_dir)
    return Table(
        "tab:dev", "Development cases P3–P9: what the filings alone show (disclosed) "
        "against the verified ground truth (full), at each case's snapshot date.",
        ["Case", "Licensee", "View", "Unknown", "Public", "Entropy (bits)", "Anon. set",
         "Exp. hops", "Controllers", "Controllers only in full view"],
        rows,
        ["Ranges are lower–upper bounds over all share ranges. Disclosed = links the "
         "licensee's own filings state; full = all verified links, including alleged and "
         "found ones. Controllers = parties the control graph reaches."],
        wide=True,
    )  # fmt: skip


def held_out_cases(graphs_dir: Path | None = None) -> Table:
    from teleownermap.case_study import HELD_OUT

    return Table(
        "tab:heldout", "Held-out cases P1, P2, P10–P12 (hand-built graphs): disclosed against "
        "full view at each case's snapshot date.",
        ["Case", "Licensee", "View", "Unknown", "Public", "Entropy (bits)", "Anon. set",
         "Exp. hops", "Controllers", "Controllers new or closer in full view"],
        _case_rows(graphs_dir or HELD_OUT, closer=True),
        ["As for the development cases. P10 and P11 use only user-verified hops; links that "
         "rest on unopened DOJ/SEC documents are left out, so their gaps stay unknown. "
         "Full-view links are alleged (P1, P2), admitted (P10, via a shareholder's summary "
         "of the resolutions; P12 DOJ) or settled findings (P12 SEC)."],
        wide=True,
    )  # fmt: skip


def held_out_tool(con: duckdb.DuckDBPyConnection) -> Table:
    from teleownermap.case_study import tool_run

    snapshot, checks = tool_run(con)
    rows = [[c.licensee.case, c.licensee.label, c.view.replace("_", "-"), str(c.links),
             f"{c.us_cellular:.0%}",
             "—" if c.controller_control is None else f"{c.controller_control} hop",
             f"{c.controller_share:.0%}",
             "yes" if c.a else "no", "yes" if c.b else "no", "yes" if c.d else "no"]
            for c in checks if c.view != "unverified"]  # fmt: skip
    return Table(
        "tab:heldout-tool", f"Held-out cases P1 and P2 run on the FCC bulk data alone "
        f"(snapshot {snapshot}; no court documents loaded).",
        ["Case", "Licensee record", "View", "Links", "Through U.S. Cellular",
         "Disclosed controller's control", "Controller's share", "(a)", "(b)", "(d)"],
        rows,
        ["(a) U.S. Cellular reached as owner; (b) the disclosed controller (Vail for P1, "
         "DiNardo for P2) shown; (d) mismatch: that controller has control while U.S. "
         "Cellular carries more of the equity. Shares are upper bounds of the licensee's "
         "ownership flowing through the party. Present-day filings (the bulk file keeps "
         "each filer's newest filing); Carroll and Barat were transferred to U.S. Cellular "
         "in 2012, so their present filings name U.S. Cellular as controller. The unverified "
         "view is in results/case_study.md."],
        wide=True,
    )  # fmt: skip


def planted(text: str) -> Table:
    header, rows = md_table(text, "## Plants found per view")
    return Table(
        "tab:planted", "Planted structures: plants found per view (expected count in "
        "parentheses).",
        [_plain(h).replace("_", "-") for h in header],
        [[_plain(c) for c in r] for r in rows],
        ["30 synthetic structures in a marked copy of the database, each on its own "
         "synthetic licensee. Found = the hidden owner's probability range is above zero. "
         "Shares contact details = the listed holder and hidden owner share an address or "
         "contact hash."],
        wide=True,
    )  # fmt: skip


def negative_controls(text: str, controls: Path = CONTROLS) -> Table:
    header, rows = md_table(text, "| Control | FRN")
    col = {h: i for i, h in enumerate(header)}
    with controls.open(newline="") as f:
        parents = {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(f)}
    agg: dict[str, Counter] = defaultdict(Counter)
    overrides: dict[str, Counter] = defaultdict(Counter)
    by_frn = frn_parents()
    for r in rows:
        a = agg[r[col["Control"]]]
        a["frns"] += 1
        if r[col["FRN"]] in by_frn:
            overrides[r[col["Control"]]][by_frn[r[col["FRN"]]]] += 1
        a["active"] += r[col["Activity"]] == "active"
        a["walk"] += r[col["Parent reached"]] == "yes"
        a["named"] += r[col["Parent named upstream"]] == "yes"
        a["nu"] += r[col["Reached (named-upstream view)"]] == "yes"
        a["od"] += r[col["Over-allocated (documented)"]] == "yes"
        a["on"] += r[col["Over-allocated (named-upstream)"]] == "yes"
    out, total = [], Counter()
    for cid in sorted(agg, key=int):
        a = agg[cid]
        total += a
        label = parents.get(cid, "?")
        if overrides[cid]:
            now = "; ".join(f"{p} ×{n}" for p, n in overrides[cid].most_common())
            label = f"{label} (as of snapshot: {now})"
        out.append([cid, label, f"{a['frns']} ({a['active']})", str(a["walk"]),
                    str(a["named"]), str(a["nu"]), f"{a['od']} / {a['on']}"])  # fmt: skip
    t = total
    out.append(["", "All", f"{t['frns']} ({t['active']})", str(t["walk"]),
                str(t["named"]), str(t["nu"]), f"{t['od']} / {t['on']}"])  # fmt: skip
    return Table(
        "tab:negctl", "Negative controls (legitimate carriers): is the known parent "
        "recovered? Counts of FRNs.",
        ["Control", "Expected parent", "FRNs (active)", "Reached, documented walk",
         "Named upstream", "Reached, named-upstream view", "Over-allocated (doc. / named)"],
        out,
        [f"Snapshot 2026-10-25; {t['frns']} user-verified FRNs. Controls 9 (Altice), "
         "14 (Cogent) and "
         "17 (Leap/Cingular) have no FRNs run. Where a unit changed hands after the answer key "
         "was written, the FRN is scored against its owner at the snapshot (sources in "
         "ground_truth/negative_control_frns.csv). Reached = the walk ends at the parent; named "
         "upstream = a Form 602 names the parent as an indirect holder (not counted as "
         "ownership in the documented view)."],
        wide=True,
    )  # fmt: skip


def alarms(text: str, con: duckdb.DuckDBPyConnection | None, controls: Path = CONTROLS,
           parties: Path = PARTIES) -> Table:  # fmt: skip
    """The two negative-control rates with the known-parties labels applied."""
    with controls.open(newline="") as f:
        parents = {r["control_id"]: r["expected_top_parent"] for r in csv.DictReader(f)}
    labels = read_parties(parties)
    scores = score(text, parents, labels, frn_parents())
    rows = []
    for view, s in scores.items():
        n = len(s)
        rows.append([
            view, _rate(sum(x.recovered for x in s), n), str(sum(bool(x.alarms) for x in s)),
            str(sum(bool(x.alarms) and not x.false_alarm for x in s)),
            _rate(sum(x.false_alarm for x in s), n),
            *(str(sum(c in x.causes for x in s)) for c in FALSE_CAUSES if c != "unlabeled"),
            _rate(sum(x.false_without_stale for x in s), n),
        ])  # fmt: skip
    nu = scores["named-upstream"]
    mixed = sum(x.false_alarm and x.has_correct for x in nu)
    unlabeled = sum("unlabeled" in x.causes for v in scores.values() for x in v)
    unverified = [r for r in labels if r["role"] and not r["verified"]]
    current = {(x.control_id, o) for v in scores.values() for x in v for o, _, _ in x.alarms}
    pairs = Counter(r for (_, _), r in {(x.control_id, o): r for v in scores.values()
                                        for x in v for o, r, _ in x.alarms}.items())  # fmt: skip
    types = ""
    if con is not None:
        ids = sorted({c.owner_id for c in candidates(text, parents, frn_parents())})
        kinds = Counter(t for (t,) in con.execute(
            "SELECT entity_type FROM entities WHERE list_contains(?::VARCHAR[], entity_id)",
            [ids]).fetchall())  # fmt: skip
        kinds_text = ", ".join(f"{v} {k}" for k, v in kinds.most_common())
        types = f" Owner types as recorded, {len(ids)} distinct owners: {kinds_text}."
    return Table(
        "tab:alarms", "Negative controls scored with the reviewed alarm labels: parent "
        "recovery and false alarms, counts of FRNs.",
        ["View", "Parent recovered", "FRNs with an alarm", "Only correct alarms",
         "False-alarm FRNs", "Stale filing", "Tool data error", "Unexplained outsider",
         "Unresolved", "False alarms without stale filings"],
        rows,
        [f"An alarm is an owner outside the expected parent with more than {THRESHOLD:.0f}% "
         "of an FRN (FCC's Form 602 disclosure threshold). Every alarming owner was labeled "
         "under six rules set by the author (labels drafted with AI assistance, each with a "
         "cited source, and all checked by the author). Correct alarms are actual owners the "
         "answer key missed (answer-key corrections), the parent's own subsidiaries, and its "
         "disclosed major holders. An FRN is a false alarm when any alarming owner is a stale "
         "filing (ownership from before the parent's purchase), a tool data error, an "
         "unexplained outsider or unresolved (counted as an upper bound); "
         f"{mixed} named-upstream false-alarm FRNs also carry a correct alarm. Cause columns "
         "overlap. Parent recovered: documented view = reached by the walk or named as an "
         "upstream holder; named-upstream view = reached in that view. "
         f"{len(current)} (control, owner) pairs alarm (" + ", ".join(
             f"{v} {k.replace('_', ' ')}" for k, v in sorted(pairs.items())) + "). "
         "Two FRNs found to belong to a different company were removed before scoring; "
         "control 7's answer key was updated per FRN for sales completed before the snapshot."
         + types
         + (f" {unlabeled} FRN-view(s) include unlabeled owners." if unlabeled else "")
         + (f" {len(unverified)} label(s) not yet checked by the author." if unverified
            else "")],
        wide=True,
    )  # fmt: skip


def _rate(n: int, d: int) -> str:
    return f"{n} ({100 * n / d:.0f}%)" if d else "0"


def rmd(text: str) -> Table:
    header, rows = md_table(text, "## Who we can see owning")
    return Table(
        "tab:rmd", "How much ownership the FCC data records for voice providers in the "
        "Robocall Mitigation Database (snapshot 2026-11-23).",
        [_plain(h) for h in header], [[_plain(c) for c in r] for r in rows],
        ["Any recorded owner = an equity or nominee link, or a Form 602 named indirect "
         "holder or holding; the RMD itself names no owners. Provider types overlap."],
        wide=True,
    )  # fmt: skip


_PREC = re.compile(r"Precision \(unsure left out\): (\d+)/(\d+) = (\d+)% \(95% CI (\d+)%–(\d+)%\)")
_GROUP = re.compile(r"^## (.+?): ([\d,]+) providers \(([\d,]+) matched")
_COUNT = re.compile(r"^([\d,]+) \((\d+(?:\.\d+)?)%\)")


def _int(s: str) -> int:
    return int(s.replace(",", ""))


def _precision(text: str, heading: str) -> dict:
    """{k, n, p, lo, hi} (fractions) from a staging_eval section after `heading`."""
    m = _PREC.search(text[text.index(heading) :])
    if not m:
        raise ValueError(f"no precision line after {heading!r}")
    k, n, p, lo, hi = (int(g) for g in m.groups())
    return {"k": k, "n": n, "p": p / 100, "lo": lo / 100, "hi": hi / 100}


def _count(cell: str) -> tuple[int, float]:
    m = _COUNT.match(_plain(cell))
    if not m:
        raise ValueError(f"not a count with a share: {cell!r}")
    return _int(m.group(1)), float(m.group(2)) / 100


_REPLACED = re.compile(
    r"The (?P<n>\d+) hand-labeled RMD links .*?: (?P<k>\d+) (?:is|are) "
    r"still a rank-1"
)


def staging_link_facts(nanp_text: str, rmd_text: str) -> dict:
    """The NANP and RMD linking numbers the paper reports, read from their reports."""
    _, rows = md_table(nanp_text, "### Exact cleaned name")
    any_row = next(r for r in rows if r[0].startswith("Any FCC"))
    _, held = md_table(nanp_text, "## What the file holds")
    ocns = _int(next(r for r in held if "OCN companies" in r[0])[1])
    linked, share = _count(any_row[1])
    _, blocks = _count(any_row[2])
    facts = {"nanp": {"linked": linked, "total": ocns, "share": share, "blocks": blocks,
                      "precision": _precision(nanp_text, "## Precision")}}  # fmt: skip
    groups = {}
    for line in rmd_text.splitlines():
        m = _GROUP.match(line)
        if m:
            header, rows = md_table(rmd_text, line)
            row = next(r for r in rows if r[0] == "FCC or GLEIF")
            col = {h: i for i, h in enumerate(header)}
            groups[m.group(1)] = {
                "total": _int(m.group(2)), "matched": _int(m.group(3)),
                "rank1": _count(row[col["Rank-1 score ≥ 0.9"]]),
                "exact": _count(row[next(i for h, i in col.items()
                                         if h.startswith("Exact-name partner"))]),
            }  # fmt: skip
    new = next(v for k, v in groups.items() if k.startswith("FRN not in the database"))
    every = next(v for k, v in groups.items() if k.startswith("All RMD providers"))
    facts["rmd"] = {"new": new, "all": every, "precision": _precision(rmd_text, "## Precision")}
    return facts


def staging_links(nanp_text: str, rmd_text: str) -> Table:
    f = staging_link_facts(nanp_text, rmd_text)
    n, r = f["nanp"], f["rmd"]
    # results/merged_b/rmd_matching.md (variant B, decisions 2026-12-05) vs the staging run
    merged = not rmd_text.startswith("# RMD name matching (staging")
    m = _REPLACED.search(rmd_text) if merged else None
    how = ("RMD links come from the matching models retrained with the RMD and NANP names; "
           "their precision re-places the hand labels drawn from an earlier run by these "
           f"models' scores ({m['k']} of {m['n']} still a rank-1 link at ≥ 0.9), so "
           "it is indicative." if m else "RMD links use the saved November matching models "
           "without retraining.")  # fmt: skip

    def prec(d: dict) -> str:
        return f"{d['k']}/{d['n']} = {d['p']:.0%} ({d['lo']:.0%}–{d['hi']:.0%})"

    def of(c: tuple[int, float], d: int, label: str) -> str:
        return f"{c[0]:,} of {d:,} {label} ({c[1]:.1%})"

    new, every = r["new"], r["all"]
    return Table(
        "tab:staging-links", "Linking NANP code holders and RMD voice providers to FCC and "
        "GLEIF companies by name (" + ("" if merged else "staging files; ")
        + "unverified except where a precision is given).",
        ["Source", "Link rule", "Linked", "Precision (95% CI)"],
        [["NANP (OCN companies)", "Exact cleaned name",
          f"{n['linked']:,} of {n['total']:,} ({n['share']:.1%}); {n['blocks']:.1%} of "
          "assigned number blocks", prec(n["precision"]) + ", per OCN"],
         ["RMD providers", "Rank-1 score ≥ 0.9",
          of(new["rank1"], new["matched"], "new") + "; "
          + of(every["rank1"], every["matched"], "all"),
          prec(r["precision"]) + ", all providers pooled"],
         ["RMD providers", "Exact cleaned name, any score",
          of(new["exact"], new["matched"], "new"), "not measured"]],
        [f"Hand labels by one labeler; 95% Wilson intervals. \"New\" = FRN not in the "
         f"database before the RMD import ({new['total']:,} providers, {new['matched']:,} "
         "with a usable name); \"all\" = every RMD provider with a usable name, not typed "
         f"as a person. {how} Exact-name counts are same-name pairs, not verified to be the same "
         "company. NANP's exact-name sample draws one partner per OCN."],
        wide=True,
    )  # fmt: skip


def merge_table(f: dict) -> Table:
    """tab:merge: current vs merge variants A and B, only the numbers that differ."""
    vs = f["versions"]
    order = ["current", "A", "B"]
    runs = {"org_fcc": "FCC company ↔ FCC company", "org_gleif": "FCC company ↔ GLEIF",
            "person_fcc": "FCC person ↔ FCC person"}  # fmt: skip
    rows = [["NANP data in the database"] + ["yes" if vs[v]["nanp_in_db"] else
                                             "no (staging file)" for v in order],
            ["GLEIF records promoted"] + [vs[v]["gleif"] for v in order],
            ["Stored \"possibly same\" candidates"]
            + [vs[v]["candidates"] for v in order]]  # fmt: skip
    for run, label in runs.items():
        if all(run in vs[v]["runs"] for v in order):
            rows.append([f"{label}: links at ≥ 0.9"] + [vs[v]["runs"][run]["links"] for v in order])
            rows.append([f"{label}: precision"] + [vs[v]["runs"][run]["precision"]
                                                   for v in order])  # fmt: skip
    same = ", ".join(t for t in f["identical"] if t not in ("tab:data", "tab:match"))
    return Table(
        "tab:merge", "Connecting the NANP and RMD data: current version, variant A (staging "
        "links loaded, no retraining) and variant B (all matching retrained with the RMD and "
        "NANP names).",
        ["", "Current", "A: links loaded", "B: retrained"], rows,
        [f"Identical in all three versions: {same}. Only rank-1 links at score ≥ 0.9 enter "
         "the unverified-matches view in every version. B's precision re-places the November "
         "hand labels (one labeler) by B's own scores, so it is indicative; pairs only B "
         "proposes were never labeled. Source: results/merged_vs_current.md."],
        wide=True,
    )  # fmt: skip


# --- Output ---------------------------------------------------------------------------

_TEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_",
        "$": r"\$", "{": r"\{", "}": r"\}", "~": r"$\sim$", "^": r"\^{}"}  # fmt: skip


_NUMERIC = re.compile(r"^[~\d.,%–\s/()]+$|^—$|^\d+ of \d+$|^\d.*\(expected \d+\)$")


def tex_escape(s: str) -> str:
    """Escape LaTeX specials, leaving `$...$` math (as in header cells) alone."""
    parts = re.split(r"(\$[^$]+\$)", s)
    out = []
    for p in parts:
        if p.startswith("$") and p.endswith("$") and len(p) > 1:
            out.append(p)
        else:
            out.append("".join(_TEX.get(ch, ch) for ch in p).replace("–", "--")
                       .replace("≥", r"$\geq$").replace("≤", r"$\leq$")
                       .replace("—", "---"))  # fmt: skip
    return "".join(out)


def to_md(t: Table) -> str:
    head = [h.replace("$\\geq$", "≥") for h in t.header]
    lines = [f"## {t.caption}", "", f"`{t.label}`", "", "| " + " | ".join(head) + " |",
             "|" + "---|" * len(head)]  # fmt: skip
    lines += ["| " + " | ".join(r) + " |" for r in t.rows]
    lines += [""] + [f"*{n}*" for n in t.notes] + [""]
    return "\n".join(lines)


def to_tex(t: Table) -> str:
    env = "table*" if t.wide else "table"
    cols = "".join("r" if all(_NUMERIC.match(r[i]) for r in t.rows if r[i]) else "l"
                   for i in range(len(t.header)))  # fmt: skip
    body = [" & ".join(tex_escape(c) for c in r) + r" \\" for r in t.rows]
    notes = " ".join(tex_escape(n) for n in t.notes)
    return "\n".join([
        f"\\begin{{{env}}}[t]", r"\centering", r"\small",
        f"\\caption{{{tex_escape(t.caption)}}}", f"\\label{{{t.label}}}",
        r"\resizebox{\linewidth}{!}{%", f"\\begin{{tabular}}{{{cols}}}", r"\toprule",
        " & ".join(tex_escape(h) for h in t.header) + r" \\", r"\midrule", *body,
        r"\bottomrule", r"\end{tabular}}",
        *([r"\par\smallskip", f"\\parbox{{\\linewidth}}{{\\footnotesize {notes}}}"]
          if notes else []),
        f"\\end{{{env}}}", "",
    ])  # fmt: skip


def build(db: Path | None = DEFAULT_DB, results: Path = RESULTS) -> list[Table]:
    con = duckdb.connect(str(db), read_only=True) if db and db.exists() else None

    def read(name: str) -> str:
        return report_path(name, results).read_text()

    neg = read("negative_controls.md")
    tables = []
    nanp_text = read("nanp_coverage.md")
    if con is not None:
        tables.append(data_scale(con, nanp_text))
    tables += [
        match_accuracy(read("match_eval.md")),
        dev_cases(),
        held_out_cases(),
        planted(read("planted.md")),
        negative_controls(neg),
        alarms(neg, con),
        rmd(read("rmd_coverage.md")),
        staging_links(nanp_text, read("rmd_matching.md")),
    ]  # fmt: skip
    if con is not None:
        tables.append(held_out_tool(con))
        con.close()
    from teleownermap.merged_compare import merge_facts

    # The merge comparison belongs to the main results only; the paper uses variant B's
    # tables without it (decisions 2026-12-05).
    facts = merge_facts(RESULTS) if results.resolve() == RESULTS.resolve() else None
    if facts:
        tables.append(merge_table(facts))
    return tables


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, default=DEFAULT_DB)
    p.add_argument(
        "--results",
        type=Path,
        default=RESULTS,
        help="folder to read the reports from; missing ones come from results/",
    )
    p.add_argument("--out", type=Path, default=RESULTS, help="output folder (default results/)")
    args = p.parse_args(argv)
    tables = build(args.db, args.results)
    src, out = _rel(args.results), _rel(args.out)
    missing = fallbacks(args.results)
    note = (f"Not in `{src}`, read from `results/`: " + ", ".join(f"`{n}`" for n in missing)
            if missing else "")  # fmt: skip
    if args.results.resolve() != RESULTS.resolve() or args.db.resolve() != DEFAULT_DB.resolve():
        note = f"Database: `{_rel(args.db)}`. " + note
    out_md, out_tex = args.out / OUT_MD.name, args.out / OUT_TEX.name
    args.out.mkdir(parents=True, exist_ok=True)
    out_md.write_text("# Paper tables\n\nGenerated by `python -m teleownermap.paper_tables` "
                      f"from the reports in `{src}` and the database. LaTeX versions: "
                      f"`{out}paper_tables.tex` (needs `booktabs` and `graphicx`).\n\n"
                      + (note.strip() + "\n\n" if note else "")
                      + "\n".join(to_md(t) for t in tables))  # fmt: skip
    out_tex.write_text("% Generated by python -m teleownermap.paper_tables; needs booktabs, "
                       "graphicx.\n" + (f"% {note.strip()}\n" if note else "") + "\n"
                       + "\n".join(to_tex(t) for t in tables))  # fmt: skip
    print(f"Wrote {out_md} and {out_tex} ({len(tables)} tables)")
    if missing:
        print("Read from results/ (not in the --results folder): " + ", ".join(missing))


def _rel(path: Path) -> str:
    """Repo-relative folder or file for the output headers (`results/` by default)."""
    try:
        text = str(path.resolve().relative_to(ROOT))
    except ValueError:
        text = str(path)
    return text + "/" if path.is_dir() or not path.suffix else text


if __name__ == "__main__":
    main()

# Coordination: four parallel Claude sessions (from 2026-12-03)

The final paper is due **Mon Dec 7, 17:00**. Four Claude sessions work at the same time. **Every session reads this whole file before starting and again before editing any file outside its lane.**

## How to join

1. Read this file, `docs/plan.md` (the "Paused — resume here" line and weeks 6–8), the last ~15 bullets of `docs/decisions.md` and `docs/methodology.md`.
2. Claim the first lane whose **Owner** is `open`: change it to `session N (started <time>)`. Use a small Edit; if it fails because the file changed, re-read and pick again.
3. Work only in your lane's files. Need a change in another lane's file? Add it under **Requests** below and keep going with something else.

## Ground rules (all sessions)

- **The user decides.** Working style is unchanged (see memory: collaborative planning). Any modeling or wording choice goes to the user in your own session, with a recommendation, before you build it. Log each decision the user makes in `docs/decisions.md` and finished work in `docs/methodology.md`.
- **Git: the user does it.** Never run commands that change git state. When something is ready, list the files under your lane's **Ready to commit** and give the user the command.
- **Shared files** (`docs/plan.md`, `docs/decisions.md`, `docs/methodology.md`, `ASSUMPTIONS.md`): re-read right before editing, use small Edits (tick your own items, append bullets), and never rewrite or reorder the whole file.
- **Database `data/teleownermap.duckdb` is read-only for everyone until Dec 7.** Several read-only connections at once are fine; one read-write connection locks out everyone else. Anything that must write goes to a separate file (Lane D).
- **Heavy jobs** (negative-control rerun ~6–12 min, NANP import, matching): add a line under **Running now** before starting and remove it after. Only one heavy job at a time.
- **Tests:** run `.venv/bin/pytest -q` and `.venv/bin/ruff check .` before calling work done. A failure in another lane's area goes under **Requests**; don't fix it yourself.
- **Numbers in the paper come from `results/` files only.** If your work changes a number another lane relies on, say so under **Handoffs**.

## Lanes

### Lane A — Negative-control scoring and alarm table
**Owner:** session 1 (started 2026-12-03, this session)
**Owns:** `src/teleownermap/negative_controls.py`, `src/teleownermap/known_parties.py`, `src/teleownermap/paper_tables.py`, `src/teleownermap/metrics/from_db.py`, their tests, `results/negative_controls.md`, `results/paper_tables.*`, `ground_truth/negative_control_*.csv`.
1. Two-rate scoring with the known-parties labels (plan.md week 6, "NOT DONE: apply the known-parties labels…"): parent-recovery rate; false-alarm rate as a user sees it, broken down by cause (stale filing / tool data error / unexplained outsider / unresolved), plus a rate without stale filings; actual owners and family/known holders reported as answer-key corrections; report the 2 wrong-FRN removals and control 7's per-FRN key update.
2. Refresh `tab:alarms` in `results/paper_tables.*` with the labeled breakdown.
3. User: run `python -m teleownermap.known_parties check` for the two Malone rows (ctl 1 actual owner; ctl 4 unresolved, needs a rule decision on parent-bought-the-intermediary-before-snapshot).
4. Self-owner tool error (CenturyTel of Postville, Frontier Communications of Indiana shown 100% owning themselves): measure read-only, bring options to the user, fix only if decided and time allows before Dec 6; otherwise it stays a data-error false alarm and a limitation.
**Status:** items 1, 2, 4 done 2026-12-03 (self-owner fixed in `metrics/ownership.py`, reports rerun); item 3 done (ctl 4 stale filing by user decision; ctl 1 confirmed by the user 2026-12-03). Lane A complete.
**Ready to commit:** `src/teleownermap/known_parties.py`, `src/teleownermap/paper_tables.py`, `src/teleownermap/metrics/ownership.py`, `tests/test_known_parties.py`, `tests/test_paper_tables.py`, `tests/test_ownership.py`, `results/negative_control_scores.md`, `results/negative_controls.md`, `results/rmd_coverage.md`, `results/paper_tables.*`, `ground_truth/negative_control_known_parties.csv` (+ Lane A's bullets in `docs/decisions.md`, `docs/methodology.md`, `docs/plan.md`)

### Lane B — Results figures and library API
**Owner:** session 2 (started 2026-12-03)
**Owns:** `scripts/make_figures.py` (or a new `scripts/make_result_figures.py`), `results/figures/`, `src/teleownermap/api.py`, `tests/test_api.py`, `README.md`.
1. Results figures for the paper (plan.md "NOT DONE: results figures"). Ask the user which figures first; candidates: dev-case metrics (`results/dev_cases.md`), planted-structure recovery (`results/planted.md`), match precision (`results/match_eval.md`), RMD coverage (`results/rmd_coverage.md`), negative-control outcomes. Read numbers from `results/` files, not the DB. The negative-control/alarm figure waits for Lane A's handoff.
2. Library API: `ownership(entity_id, snapshot)` wrapping `from_db.analyze_entity` (call it; don't edit `from_db.py` — that's Lane A).
3. README: remove the stray `test` line under the title.
**Status:** all three items done 2026-12-03. Follow-ups done: figures regenerated after Lane A's 19:22 rerun; results figures on the dashboard with stale flags; caption notes in `docs/paper_figures_notes.md`. Rerun `python scripts/make_result_figures.py` whenever a results file changes.
**Ready to commit:** `results/figures/` (regenerated), `dashboard/index.html`, `dashboard/serve.py`, `docs/paper_figures_notes.md` (+ Lane B's bullets in `docs/decisions.md`, `docs/methodology.md`, this file)

### Lane C — Paper text
**Owner:** session 3 (started 2026-12-03)
**Owns:** `docs/paper_limitations_ai_draft.md`, `docs/paper_ethics_draft.md`, `docs/paper_results_pointers.md`, `docs/related_work_stir_shaken.md`, any new `docs/paper_*.md`, `ground_truth/cases.md` (ask the user before editing).
1. Finish the Limitations/AI-use and Ethics drafts: walk the user through each `[USER: …]` placeholder, delete `[src: …]` tags, recheck numbers against current `results/`. — **done 2026-12-03** (now bullet notes, per user; final lane A and lane D numbers in; 1 `[OPEN]` left: P6–P8, item 5).
2. ~~Methods draft~~ → per user: `docs/methodology_current.md` (topic-organized reference of the current method; `methodology.md` stays the dated log) — **done 2026-12-03**. Other lanes: append finished work to `methodology.md` as before; lane C keeps `methodology_current.md` in sync.
3. Related Work: adapt the STIR/SHAKEN paragraph; check whether that paper is from the advisor's group.
4. List the slide/paper inconsistencies for the user ($113M vs $133M, "Afron", "O'Conner", "et. al.", Feamster attribution) with page refs.
5. P6–P8 publicly-traded flags: once the user has run `scripts/check_listing_quotes.py`, note sources in `cases.md` (ask first) and update ASSUMPTIONS.md's "(open)".
6. Last: Results text from `docs/paper_results_pointers.md`, after Lane A's handoff (alarm numbers change).
**Ready to commit:** `docs/paper_limitations_ai_draft.md`, `docs/paper_ethics_draft.md`, `docs/methodology_current.md` (+ lane C bullets in `docs/decisions.md`)

### Lane D — NANP / OCN import (separate database)
**Owner:** session 4 (started 2026-12-03)
**Owns:** new `src/teleownermap/ingest/nanp.py` (+ CLI hook in `ingest/__main__.py`), new `tests/test_nanp*.py`, a new `results/nanp_coverage.md`, NANP sections of `docs/data_model.md` / `schema.py` / `docs/architecture.md` (append only; tell Lane A if `schema.py` changes).
1. Resume the paused NANP import (plan.md "IN PROGRESS … NANP"; design decided 2026-11-23: one entity per OCN, number-block table, name matching to FCC/RMD/GLEIF, coverage report). Files: `data/snapshots/nanpa/2026-11-23/`.
2. **Write to a separate file, e.g. `data/nanp_staging.duckdb`, never the main DB.** Name matching against FCC/RMD/GLEIF reads the main DB read-only.
3. Do **not** rerun full matching or change any number the paper reports before Dec 7 unless the user says so; the paper reports NANP as in progress, so a coverage report is the realistic deliverable.
**Ready to commit:** `src/teleownermap/ingest/nanp.py`, `src/teleownermap/ingest/__main__.py`, `src/teleownermap/matching/nanp.py`, `src/teleownermap/nanp_coverage.py`, `src/teleownermap/schema.py` (appended `NANP_DDL`/`connect_nanp` only; `DDL` and `connect()` unchanged), `tests/test_nanp.py`, `tests/test_nanp_match.py`, `results/nanp_coverage.md`, NANP sections of `docs/data_model.md` and `docs/architecture.md`, NANP bullets in `docs/decisions.md` and `docs/methodology.md`. Still open: label sample (being discussed with the user).

## Running now
(heavy jobs: `session N — what — started HH:MM`)

## Requests (to another lane)
(`from lane X to lane Y: …`)
- from lane B to lane C (2026-12-03): FYI, Lane B is writing `docs/paper_figures_notes.md` (caption notes for the five results figures; the user approved). It's in your `docs/paper_*.md` area but Lane B owns this one file; read it for figure refs in Results.

## Handoffs
(`lane X: what changed, which results file, which numbers`)
- **lane A → B, C (2026-12-03, final after the self-owner fix; supersedes the earlier lane A handoff):** `results/negative_controls.md`, `results/rmd_coverage.md`, `results/negative_control_scores.md` and `results/paper_tables.*` regenerated. **Lane B: rerun `python scripts/make_result_figures.py`.** Headline (88 FRNs): parent recovered documented 54 (61.4%), named-upstream 55 (62.5%; was 54, Frontier of Indiana now reaches Verizon). False-alarm FRNs: documented **1 (1.1%)**, one stale filing, **0** without stale; named-upstream **22 (25.0%)**: 14 stale, 5 data error (all Japan's Ministry of Finance), 4 unresolved, overlapping; 12 also carry a correct alarm; **9 (10.2%)** without stale. FRNs with an alarm: 18 documented (17 only correct), 46 named-upstream (24 only correct). Alarming (control, owner) pairs: 40 (19 actual owner, 13 stale, 4 known holder, 2 family, 1 data error, 1 unresolved); CenturyTel of Postville and Frontier of Indiana no longer alarm. Over-allocated named-upstream 70 → 72 (`tab:negctl` "All" row 14 / 72). RMD completeness sample: fully accounted 41 → 38 (19%), nothing accounted 93 → 96 (48%); `tab:rmd` unchanged. Double-counting fix on 88 FRNs: **9,741 named links dropped, 112 kept on 49 FRNs** (replaces 10,388 / 114 / 51, which were on 90 FRNs). Ctl 1 Malone confirmed by the user: these numbers are final.

- **lane D → A, B, C (2026-12-03):** the `test_nanp_match.py::test_run` failure lane B saw was a test-fixture bug, fixed; full suite 245 passed (2026-12-04). `schema.py` gained `NANP_DDL` and `connect_nanp()` at the end; `DDL` and `connect()` are unchanged, so opening the main DB creates nothing new. NANP results are in `results/nanp_coverage.md` (staging file only; no other results file changed). If the paper mentions NANP: exact cleaned-name links for 2,567 of 2,946 OCN companies (87.1%), holding 91.3% of assigned number blocks, all unverified; precision not yet measured.

## Waiting on the user
- Commit the current uncommitted changes (Malone labels, `paper_tables` note fix, regenerated tables) so all four sessions start from a clean baseline.
- Lane C item 5: run `scripts/check_listing_quotes.py` (17 P6–P8 quotes).
- Review `SETUP.md`, `ASSUMPTIONS.md`, `results/rmd_coverage.md`, dashboard pitch in `docs/overview.md` (when there's time; no lane owns these).

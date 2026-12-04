# Plan

Deadlines: full paper draft due **Dec 1, 2026**; final paper (plus current tool state) due **Dec 7, 2026 at 17:00**. Quality over speed. Decisions live in `decisions.md`; work done lives in `methodology.md`.

**Current priority (2026-11-30):** the paper draft (Methods, Results, Limitations, AI-use disclosure). ~~NANP import paused and reported as in progress; resumes after the draft.~~ NANP done 2026-12-04 (staging file, coverage and label precision in `results/nanp_coverage.md`).

**Paused 2026-11-30 — resume here:** (1) ~~user checks the Frontier of Indiana label~~ done; (2) ~~two-rate scoring~~ done 2026-12-03; (3) ~~refresh the alarm table~~ done 2026-12-03; (4) ~~results figures (Lane B)~~ done 2026-12-03; self-owner tool error fixed 2026-12-03. Week 6 "Evaluation" below has the details.

## Week 1 — Oct 12–18: Ground truth + data model
- [x] Ground-truth research draft (AI-assisted) → `ground_truth/cases.md`
- [x] User verifies every hop against primary documents (P1–P12 done 2026-10-22; UNSUPPORTED rows relabeled as gaps)
- [x] Choose held-out cases vs development cases (held out: P1, P2, P10–P12; development: P3–P9; Azercell excluded)
- [x] Confirm negative-control carriers (large + small) and their sources (TDS dropped; answer key in `ground_truth/negative_controls.csv`)
- [x] Draft schema: entities, ownership/control edges (ranges, control types, dates, per-statement sources), evidence, "possibly same" links, user review log → `docs/data_model.md`
- [x] Discuss schema; log decisions
- [x] User reviews `docs/data_model.md` (approved 2026-10-25)
- [x] Repo setup: Python package layout, DuckDB, tests, linting

## Week 2 — Oct 19–25: Metrics
- [x] Hand-build development-case graphs from verified ground truth (`ground_truth/graphs/`; awaiting user review of judgment calls)
- [x] Absorbing Markov chain with "unknown owner" endpoint; documented-only equity view as special case
- [x] Shannon entropy, anonymity set size, path length distribution
- [x] Range handling: true lower/upper bounds over ranges (numerical search for entropy); optional labeled midpoint mode
- [x] Separate equity and control graphs; 0%-equity control annotations
- [x] Unit tests on hand-computed examples
- [x] User confirms the 8 metric modeling choices; logged in `decisions.md`
- [x] Nominee ("nominee for") links pass ownership/control through proxies; "admitted" and "settled finding" statement labels added
- [x] Revisit tentative timing-correlation decisions (settled 2026-10-25)

## Open items (as of 2026-10-25)
- [x] Held-out vs development split confirmed
- [x] P5 assigned to development; Azercell left out of the evaluation for now
- [x] Hand-build development-case graphs and run metrics on them → `results/dev_cases.md`
- [x] Graph judgment calls accepted; control reach searches the whole ownership chain
- [x] User OK on the "backed by its owners' equity" rule for control without equity
- [x] Verify DISH, CITIC Telecom International and CITIC Limited were publicly traded at the snapshot dates (all three yes; 12 quotes verified by user 2026-11-30 with `scripts/check_listing_quotes.py`; sources in `ground_truth/cases.md` P4/P9)
- [x] (done 2026-12-04: user checked all 17 quotes; sources noted in `cases.md` by Lane G) Later (quotes gathered 2026-11-30; user: run `scripts/check_listing_quotes.py`, 17 P6–P8 quotes): source the other publicly-traded flags in `ground_truth/graphs/cases.csv`, China Mobile Limited (P6), China Telecom Corporation Limited (P7) and China Unicom (Hong Kong) Limited (P8), at their snapshot dates: Claude gathers filing quotes, extends `scripts/check_listing_quotes.py` (or a sibling script) so the user checks them one at a time, then notes the sources in `cases.md` and drops the "(open)" in ASSUMPTIONS.md if all flags are sourced
- [x] P3 status labels confirmed (rows 1–4, 7–9 stated; 5, 6, 10 alleged)
- [x] P2 rows 9–11 confirmed "alleged"
- [x] P7 row 2 reworded: fn. 423 cites the Executive Branch Recommendation re CTA at 33
- [x] Azercell rows 1–5 verified; row 6 is a gap
- [x] Negative controls marked verified (row notes' open issues remain)
- [x] TDS negative control dropped
- [x] Negative-control answer key stored as CSV
- [x] User reviewed `docs/data_model.md`
- [x] Week 6: case reconstruction scored as a hybrid (numbers where bulk data plus `a_aatc` can rebuild a case, walk-throughs otherwise; 2026-11-19); state it in Limitations
- [x] Retry FCC bulk download through the tool: still refused 2026-10-30; switched FCC downloads to curl (works)
- [x] Optional: add a test job to the GitHub Actions workflow

## Weeks 3–4 — Oct 26–Nov 2: FCC + GLEIF ingestion (finished a week early)
- [x] FCC ULS download + parser (licensees, FRNs, dates; plus a_aatc transfers, sites, history)
- [x] Form 602 ownership disclosures parser (plus Form 175)
- [x] GLEIF bulk data + parent-relationship records (staging + promote built; full staging verified 2026-11-02)
- [x] Rerun full GLEIF staging; record time, memory, disk; add `gleif` to the ingest command
- [x] Guided exhibit import: list exhibits read/unread with download steps, "add" a user-downloaded file, extract text with PyMuPDF
- [x] Source/evidence recorded for every ingested value; filing vs effective dates
- [x] Timing events extracted (ULS application/grant, transfer of control and consent/consummation, Form 602 filings, LEI registration/creation)
- [x] Check whether FRN registration dates are public in bulk (not published; excluded)
- [x] Timing percentile scoring as a library function (pair timing and lead time vs user-chosen comparison groups, with group size); display waits for week 5 links
- [x] Update `docs/architecture.md` for ULS and GLEIF ingestion
- [x] Optional: run tests in GitHub Actions

## Week 5 — Nov 2–12: Entity matching (extended from Nov 8; leftovers moved to week 6)
- [x] Confirm or change unlogged judgment calls from Nov 2: timing uses the closest pair of events, ties count as "as close", groups over 200k pairs are sampled; exhibits count as ownership-related by FCC code I/N or title words (owner, interest, disclosable, chart, shareholder, partner, member, control) (all confirmed 2026-11-06)
- [x] Timing evidence for linked pairs (`python -m teleownermap.matching timing MATCH_ID --auction ID`)
- [x] Promote GLEIF companies matched to FCC entities (`gleif.promote`, top 5 candidates + parent chains)
- [x] Link each company's multiple FRNs with evidence ("possibly same"); records sharing one FRN are one entity (moved from weeks 3–4)
- [x] Splink model across FCC, Form 602, GLEIF records (three models; name weights set by hand after EM failed)
- [x] Transliteration-aware name comparison; name-frequency weighting
- [x] "Possibly same" links with evidence for and against; ranked candidates; never auto-chained
- [x] Fix cross-source address hashing and rebuild the database
- [x] "Shares contact details" evidence kept apart from "possibly same"; flag FRNs carrying unrelated names
- [x] User: hand-label ~200 match pairs (`python -m teleownermap.matching sample`, then `label`); `evaluate` measures match accuracy (done 2026-11-19: companies 97–100% precision at 0.9, people 84%)
- [x] If labeled precision is poor: learn the name weights from a separate set of training labels (not needed for companies; people's weakness is mostly the FRN-sharing problem, deferred, see Stretch)
- [x] Metrics with and without unverified top matches (`metrics/from_db.py`)
- [x] Update `docs/architecture.md` and the schema figure (all 21 tables placed; figures regenerated 2026-11-19)

## Week 6 — Nov 13–24: Evaluation (stretched from Nov 19; Nov 21–24 are full project days, ~8 h each)
Carried over from week 5:
- [x] User: download the P3/P4 exhibits by hand and import them (done 2026-11-23 with `exhibits walk` + `import-dir`; two replaced originals marked with `exhibits skip`)

New:
- [x] Advisor meeting 2026-11-23: goal pivots slightly to tracing public records to identify ownership structures (telecom space → company space); add the RMD and NANP OCN data first
- [x] FIRST: Robocall Mitigation Database. User uploaded the CSV export (now `data/snapshots/rmd/2026-11-23/Robocall_Mitigation_Database.csv`, 11,612 filings, 11,592 FRNs; FRN, other FRNs, DBA and previous DBA names, contact person; no parent/affiliate columns, those are only on each filing's page). Ingest as a dated snapshot with provenance, hash contact people's details, link by FRN (built and loaded 2026-11-23: `python -m teleownermap.ingest rmd`; coverage in `results/rmd_coverage.md`; pre-import copy kept as `data/teleownermap.pre-rmd.duckdb`)
- [x] NANP Operating Company Numbers (files in `data/snapshots/nanpa/2026-11-23/`; 205,414 number blocks, 2,948 OCNs, 2,760 names). One entity per OCN, number-block table, name matching to FCC/RMD/GLEIF, coverage report (design decided 2026-11-23); the draft reports it as in progress — done 2026-12-04 in the staging file `data/nanp_staging.duckdb` (`results/nanp_coverage.md`: exact cleaned-name links for 2,567 of 2,946 OCN companies, 91.3% of assigned blocks, unverified); label sample for precision moved to 2026-12-04 (weeks 7–8, Round 3); still to do after Dec 7: load into the main database, full matching rerun
- [x] (RMD, NANP and the STIR/SHAKEN paper done; FTC/FCC enforcement and confirming the advisor's OCN source moved to Stretch 2026-12-04) Look into the additional datasets the advisor suggested (may change the remaining work):
  - [x] FCC Robocall Mitigation Database (RMD)
  - [x] Paper: Hamid, Adei & Reaves, "Characterizing the Deployment of the STIR/SHAKEN Telephone Network PKI", IMC '26 (`docs/3777912.3839819.pdf`); read 2026-11-30, notes and draft Related Work paragraph in `docs/related_work_stir_shaken.md`

Evaluation:
- [x] (done 2026-12-04, Lane E: `results/case_study.md`, `tab:heldout`, `tab:heldout-tool`) Case-study reconstruction (owner-revealing documents hidden), held-out cases last
- [x] Planted structures in a separate, clearly marked data copy (`data/planted/`, built and reviewed 2026-11-23; nominee planting still under discussion)
- [x] (scored 2026-12-03, `results/negative_control_scores.md`) Negative controls (large + small legitimate carriers): FRN table verified by user 2026-11-23 (90 included; 88 after the 2026-11-30 wrong-FRN removals) and report built and rerun 2026-11-30 (`python -m teleownermap.negative_controls --include yes`); remaining: scoring below
- [x] User: verify `ground_truth/negative_control_frns.csv` (65 rows marked "check"; done 2026-11-23 with `python -m teleownermap.frn_check`: 64 yes, 1 no)
- [x] Decided: count Form 602 named upstream parties in a third view (2026-11-19)
- [x] Build the "with named upstream parties" view (built 2026-11-23: `metrics/from_db.py` view "named_upstream", reported in `results/negative_controls.md`; judgment calls waiting on the user)
- [x] Decided 2026-11-23 (option B): how to treat Form 602 "P" filings next to "C" filings. 805 P vs 15,122 C filings; 178 licensees have both (P is the newer one in 64), 627 have only P; Cellco's P filing has a "Proposed ownership" exhibit, and P filings fall near transfer/assignment applications 2.5× as often (16% vs 6.5%). Options: (A) user checks FCC's ULS ownership-file data definitions or Form 602 instructions for the codes first; (B) interim: where a licensee has both, use C and set P aside, labeled an assumption; (C) keep both and flag the 178 licensees and any over-allocation. A and C can run together.
- [x] User: look up what Form 602 filing_type C and P mean in FCC documentation (C = Current Filing, P = Proposed Filing; FCC Form 602 Main Form, May 2014, p. 1; 2026-11-23)
- [x] Decided: negative-control false alarm = parent neither reached nor named upstream, or an outsider above X%
- [x] Decided 2026-11-23 (two rates, known-parties list, X = 10%, documented view, alarms reviewed): negative-control false-alarm details. (1) Subsidiaries count as outsiders under the current wording (Cellco ends at GTE Corporation 18%, a Verizon subsidiary): (a) judge only the "with named upstream parties" view, if intermediate companies have named links; or (b) list each control's known corporate family in the answer key and count only owners outside it. (2) Which view is judged (suggested: named-upstream view, others reported alongside). (3) X%: suggested 10%, the threshold above which FCC requires Form 602 disclosure
- [x] Decided: planted-structure design (3 patterns × ~10, "planted:" prefix, found = range above 0)
- [x] ~~User: label the owner names that trigger negative-control alarms (`python -m teleownermap.known_parties`)~~ Stopped 2026-11-30 after 3 of 46: each owner needed research the walk didn't give, so the labels wouldn't be the user's decisions. Replaced (after the draft) by: Claude drafts 4–6 plain-language rule questions with examples, user decides the rules, Claude labels each owner by the rules with a checkable citation (unfitting ones left unresolved), user checks the citations; the draft reports alarms unreviewed as an upper bound
- [x] Rules decided 2026-11-30 (six rules, see decisions.md). Claude drafted 43 labels with citations and quotes (2026-11-30); user: check every label (`python -m teleownermap.known_parties check`)
- [x] User checked all labels (2026-11-30: 42 confirmed, none rejected; Goodwin confirmed unresolved; Rachesky set to stale after widening rule 1)
- [x] Control 7 (Frontier): both deals closed before the snapshot; answer key updated per FRN (Verizon ×10, BCE ×1) and report rerun (2026-11-30)
- [x] User: check the one new drafted label (Frontier Communications of Indiana, data error) with `known_parties check` (confirmed 2026-11-30)
- [x] Wrong-FRN rows (CommNet Cellular 0001621663, 0017329715) removed from the negative-control list and report rerun (2026-11-30)
- [x] (done 2026-12-03: `python -m teleownermap.known_parties score` → `results/negative_control_scores.md`) Apply the known-parties labels and two-rate scoring to the negative-control report (decided 2026-11-23 and 2026-11-30): parent-recovery rate; false-alarm rate as a user would see it (stale filings and tool data errors included), broken down by cause (stale filing / tool data error / unexplained outsider / unresolved), plus a second rate without stale filings; actual owners and family/known holders reported as answer-key corrections, not false alarms; report the 2 FRNs removed as wrong FRNs and control 7's per-FRN answer-key update
- [x] (done 2026-12-03) Refresh `tab:alarms` in `results/paper_tables.*` with the labeled breakdown once scoring is built (it still reports alarms unreviewed, as an upper bound)
- [x] (fixed 2026-12-03: an unclassified starting licensee is walked like a company) Tool error found by the labels: a licensee treated as a terminal party shows as 100% owner of itself (CenturyTel of Postville, Frontier Communications of Indiana); investigate and fix after scoring (counted as data-error false alarms until then)
- [x] Build the planted structures (2026-11-23: `python -m teleownermap.planted`; 30 plants, all as designed; see `results/planted.md`)
- [x] Results tables for the paper (2026-11-30: `python -m teleownermap.paper_tables` → `results/paper_tables.md` / `.tex`; regenerated after the control 7 rerun)
- [x] Results figures for the paper: dev cases, RMD coverage, planted, match precision, negative controls built 2026-12-03 (`python scripts/make_result_figures.py` → `results/figures/`; rerun after any results/ change)
- [x] Build: Form 602 C/P rule (C where present, P-only licensees labeled "proposed" and reported separately) (built 2026-11-23 in `metrics/from_db.py`; negative-control report shows where P filings are used)
- [x] ~~If time this week: date-aware C/P rule. Count only Form 602 filings made on or before the snapshot; use the filer's newest C by then, flagged "ownership change proposed after the last current filing" when a later P (by the snapshot) exists (65 filers have a P newer than their newest C); use the newest P (labeled proposed) only when there's no C by then. Keep the rule per filer, plus a conflict flag when a newer C anywhere in the chain names owners that disagree with an older P ("possibly superseded by [filer]'s current filing on [date]") (decided 2026-11-23)~~ Dropped 2026-11-30: measured read-only, the bulk file holds about one (the newest) filing per filer, so the rule changed nothing today and erased past cases' evidence; stated as a limitation.
- [x] Stop double counting in the named-upstream view (rule A with an undercount check, branch `metric-fixes`, 2026-11-30; merge after the alarm labeling, then rerun `paper_tables`). A Form 602 lists one stake at every level (e.g. NTT DoCoMo and NTT, each ≤16%, for one ~16% stake in AT&T Wireless), and the model counts each level, so Japan's Ministry of Finance shows up to 32% where at most ~6% is possible; count one stake once (decided 2026-11-23)
- [x] Re-plant the nominee pattern as 5 stated / 3 clue-only / 2 fully secret and rerun `planted run` (decided 2026-11-23; done 2026-11-23, all as designed)

## Weeks 7–8 — Nov 25 (overflow Nov 27–28 if needed): Deliverables + paper (Nov 26 off, Thanksgiving; Nov 27–28 off too if everything is done)
User-friendly deliverables (web app may slip past the deadline):
- [x] Tidy Python library API: search by licensee/FRN and by person (search and `describe` built 2026-11-30 in `src/teleownermap/api.py`; `ownership()` built 2026-12-03)
- [x] Step-by-step `SETUP.md` for non-technical users (8 GB RAM, ~20 GB disk) (draft 2026-11-19; updated with RMD, NANP, lookups and reports and reviewed by the user 2026-12-04; Docker section added as step 10 by Lane I)
- [x] Draft `ASSUMPTIONS.md` from `decisions.md` (2026-11-19; user to review)
- [x] (Lane F, 2026-12-04) Web app (Cytoscape.js graph view): search, owner probabilities, evidence trail, "possible match, unverified" labels, toggle for unverified matches (first version: `python webapp/app.py`; in Docker: `docker compose up`)
- [x] (Lane I, 2026-12-04) Docker setup: `docker compose run --rm setup` once, then `docker compose up` (SETUP.md step 10)
- [x] Local project dashboard (`dashboard/`, built 2026-11-19; removed 2026-12-04, unused)
- [x] ~~User: check and edit the dashboard pitch in `docs/overview.md`~~ dropped 2026-12-04 with the dashboard

Paper:
- [x] (bullets done 2026-12-04, Lane G: `docs/methodology_current.md`, `docs/paper_results_pointers.md`) Update Methods (from `methodology.md`) and write Results (user has been writing throughout)
- [x] (bullets done 2026-12-04, Lane G: `docs/paper_limitations_ai_draft.md`, `docs/paper_ethics_draft.md`) Limitations and AI-use disclosure (include: stale FCC ownership filings after acquisitions and the possible `a_aatc` flag; answer-key corrections caught by the tool, e.g. Apollo/Brightspeed, Searchlight/Consolidated, Verizon–Frontier; alarm labels drafted by Claude under user-set rules and checked in full by the user; one labeler)
  - [x] (done 2026-12-03/04, Lanes C and G, as bullets) Drafts to finish (Claude, 2026-11-30): `docs/paper_limitations_ai_draft.md`, `docs/paper_ethics_draft.md`; fill each `[USER: …]` placeholder (double-counting wording, AI tools used, IRB/ethics need, dual-use judgment, alarm wording draft vs final, P6–P8 flags), delete `[src: …]` tags, recheck numbers after `metric-fixes` merges
  - [x] (pointers updated with final numbers 2026-12-04, Lane G) Results: write from `docs/paper_results_pointers.md` (regenerate `paper_tables` first; alarm and over-allocation numbers change after the labeling and the `metric-fixes` merge)
  - [x] (bullets done 2026-12-04, Lane G; advisor-group check dropped by the user) Related Work: adapt the STIR/SHAKEN paragraph in `docs/related_work_stir_shaken.md`; check whether the paper is from the advisor's group
- [x] Merge `metric-fixes` after the alarm labeling (merged and pushed 2026-11-30; negative-control report and `paper_tables` regenerated: named-upstream alarm owners 43 → 40, still 48 of 88 FRNs)
- [x] (drafted 2026-12-01: ctl 1 "Malone, John C" = actual owner, rule 2, same person; ctl 4 John C Malone = stale filing after the user widened rule 1, 2026-12-03; ctl 1 confirmed by the user 2026-12-03) Claude: draft labels under the six rules for the 2 owners `known_parties build` added after the merge: "Malone, John C" (control 1, `frn:0037409745`; likely the same person as the already-labeled John C Malone record, actual owner) and John C Malone (control 4, `frn:0019713957`); then user runs `python -m teleownermap.known_parties check`
- [x] (done 2026-12-01: note now counts the 42 alarming pairs and says 7 older rows no longer alarm) Claude: fix the alarm table's label note in `paper_tables.py` to count only owners that currently alarm (it says "Of 49 pairs, 47 labeled", but 7 rows no longer alarm after fix A and the labeling changes: Malone's other record in ctl 1, Dondero, Zinterhofer, Washington State Investment Board, Jason Block, GTE Corporation and GTE Mobilnet of Alabama in ctl 13); keep those rows in the CSV for the record; then rerun `paper_tables`
- [x] (committed 2026-12-03) User: commit the regenerated `results/negative_controls.md`, `results/paper_tables.*` and the 2 new rows in `ground_truth/negative_control_known_parties.csv` (after the two items above)
- [x] Library API: add `ownership(entity_id, snapshot)` wrapping `from_db.analyze_entity` (built 2026-12-03)
- [x] (done 2026-12-04: user checked all 17 quotes; Lane G noted sources in `cases.md` and closed ASSUMPTIONS.md's "(open)") User: P6–P8 publicly-traded quotes (17 in `scripts/check_listing_quotes.py`; research notes with 9 more quotes in gitignored `ground_truth/sources/listing_quotes_p6_p8/`); then Claude notes the sources in `cases.md` and updates ASSUMPTIONS.md's "(open)" on publicly-traded flags
- [x] (done 2026-12-03, Lane B) README: remove the stray `test` line under the title

Round 3 (2026-12-04, today only; decided 2026-12-04, details in `docs/coordination.md`). If the user's labeling doesn't happen today, both items go back to Stretch; Dec 5 is writing only. No existing results file or paper number changes.
- [x] (done 2026-12-04: 30/30 same, 100%, 95% CI 89–100%, per OCN; `results/nanp_coverage.md`) NANP label sample: user labels a seeded random 30 exact cleaned-name OCN links (`ground_truth/staging_match_labels.csv`); precision with Wilson 95% interval into `results/nanp_coverage.md` (moved from Stretch 2026-12-04)
- [x] (done 2026-12-04: run 56 s; 125 of the 9,563 new providers with a rank-1 link ≥ 0.9; precision 26/30 = 87%, 95% CI 70–95%; `results/rmd_matching.md`) RMD name matching in a staging file (`data/rmd_staging.duckdb`): all 11,593 RMD providers against FCC and GLEIF with the saved models, 0.9 rank-1 threshold plus exact cleaned-name count, headline the 9,563 without FCC records, all unverified (`results/rmd_matching.md`); user labels a seeded random 30 rank-1 links at score ≥ 0.9 in the same sitting
- [x] (decided 2026-12-04: both go in, as bullets plus a table and a figure; threshold stays 0.9; slots filled) User: decide whether and where NANP precision and RMD matching go into the paper (slots marked `[PENDING LABELS: …]` in the paper bullet files)

## Stretch / after deadline
Deferred from weeks 6–8 on 2026-12-04 (each would change numbers the paper reports, or needs data or user time not available before Dec 7):
- [x] ~~NANP label sample: the user labels ~30–50 exact-name OCN links to measure name-only precision~~ moved to weeks 7–8 (Round 3) on 2026-12-04; returns here if the labeling doesn't happen today
- [ ] Rerun full matching with RMD and NANP names (not before Dec 7, decided 2026-12-03) — run side by side on 2026-12-04 as merge variant B in a database copy (`data/teleownermap.merged_b.duckdb`, `results/merged_b/`); still to do: the same rerun in the main database
- [ ] Load the NANP staging file and the RMD staging links into the main database (staging files `data/nanp_staging.duckdb`, `data/rmd_staging.duckdb`; left out of Round 3, 2026-12-04) — done on 2026-12-04 in copies only (variant A `data/teleownermap.merged_a.duckdb`, `python -m teleownermap.merge_staging`); still to do in the main database
- [ ] RMD threshold experiment: label samples at 0.7–0.9, 0.5–0.7 and exact-name-only pairs, rerun keeping all pairs (as the NANP run does), then compare precision and coverage per threshold (decided 2026-12-04: threshold stays 0.9 for the paper)
- [ ] NANP: measure precision of the Splink name-only candidates (only exact-name links were labeled, 2026-12-04)
- [ ] Revisit cross-source entity-type conflicts and which GLEIF columns staging keeps
- [ ] RMD: parents/affiliates from each filing's page (user-guided step)
- [ ] Advisor's extra datasets: FTC and FCC enforcement actions and press releases
- [ ] Docker: one full real setup run to test it (built 2026-12-04, never run end to end; hours, ~20 GB)
- [ ] Optional: open FCC 15-104 ¶¶ 14–17 to fill P4 row 7 (and get an FCC "found" de facto control label)
- [ ] User: review `results/rmd_coverage.md`
- [ ] Matching: stop or flag rank-1 links that merge a company with its own owner or subsidiary (found on variant B, 2026-12-04: Shenandoah Cable Television merged with its parent Shenandoah Telecommunications Company via a shared DBA name and address, closing an ownership loop in the unverified view; reported, not fixed, `docs/methodology.md`)
- [ ] Evaluate variant B's matching with a label sample drawn from B's own candidates (its `match_eval.md` re-places the November labels by B's scores, so it is indicative only; decided 2026-12-04)
- [ ] After Dec 7: delete the merge database copies `data/teleownermap.merged_a.duckdb` (8.5 GB), `data/teleownermap.merged_b.duckdb` (9.1 GB) and `data/nanp_staging.merged_b.duckdb` (kept until then so results can be rechecked; decided 2026-12-04)
- [ ] Confirm which NANP/OCN source the advisor meant (NANP was built from the NANPA files in `data/snapshots/nanpa/2026-11-23/`)

Earlier stretch items:
- [ ] Revisit: build the named-upstream view on the unverified-matches view instead of the documented view (decision 2026-11-23)
- [ ] Revisit: FRN sharing. Filings that list directors and subsidiaries under the filer's own FRN fold them into one entity (Doyon, Limited's FRN, pair 148). Treat such parties as separate entities with "listed under FRN X" as evidence, rebuild, rerun matching and re-label the affected person pairs
- [ ] Audit-trail export of user match confirmations
- [ ] Full C/P date fix: check each Form 602 "P" (proposed) filing against completed transfers in `a_aatc` (treat it as current once the deal closed, drop it if it never did), and apply filing-date filtering to the documented walk too, so every view uses only filings made by the snapshot (option C of the 2026-11-23 C/P decision; then rerun and re-check all results)
- [ ] Real ownership history: load archived weekly FCC bulk snapshots (or per-filing pages), since the current bulk file keeps only each filer's newest Form 602; needed for the date-aware C/P rule and past-date case results
- [ ] Change-over-time analysis: metrics across a case's history (e.g. P7 before/after 2007, P9's 2008 CITIC transfer) instead of one snapshot date
- [ ] OpenCorporates, state registries, ICIJ, national registries
- [ ] Red-flag overlay, "most suspicious" ranking, BODS export, possible GitHub Pages site
- [ ] Options from the STIR/SHAKEN paper (see `docs/related_work_stir_shaken.md`): show RMD STIR/SHAKEN implementation status next to ownership (column already ingested); add Service Provider Codes from the authors' public certificate set as "possibly same" links; ~~note in the NANP coverage report that an OCN names the number holder, not necessarily the calling provider~~ (done: `results/nanp_coverage.md` Limits, 2026-12-04)
- [ ] Flag ownership statements filed before a completed transfer of control (using `a_aatc`), so stale filings show as possibly out of date (from alarm rule 1, 2026-11-30)

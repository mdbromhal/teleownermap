# Coordination: four parallel Claude sessions

The final paper is due **Mon Dec 7, 17:00**. **Goal for Fri Dec 4: close out weeks 6, 7 and 8 of `docs/plan.md`.** Four Claude sessions work at the same time. **Every session reads this whole file before starting and again before editing any file outside its lane.**

## How to join

1. Read this file, `docs/plan.md` (weeks 6–8), the last ~20 bullets of `docs/decisions.md` and `docs/methodology.md`.
2. Round 2 lanes are pre-assigned to the session that did related work in round 1 (session N keeps its number). A fresh session with no memory of round 1: ask the user which session number you are.
3. Work only in your lane's files. Need a change in another lane's file? Add it under **Requests** below and keep going with something else.

## Ground rules (all sessions)

- **The user decides.** Working style is unchanged (see memory: collaborative planning). Any modeling or wording choice goes to the user in your own session, with a recommendation, before you build it. Log each decision the user makes in `docs/decisions.md` and finished work in `docs/methodology.md`.
- **Paper text is bullets, not prose** (memory: paper drafts as bullets). The user writes their own sentences; AI is used on the paper only for figures and proofreading.
- **Git: the user does it.** Never run commands that change git state. When something is ready, list the files under your lane's **Ready to commit** and give the user the command.
- **Shared files** (`docs/plan.md`, `docs/decisions.md`, `docs/methodology.md`, `ASSUMPTIONS.md`): re-read right before editing, use small Edits (tick your own items, append bullets), and never rewrite or reorder the whole file.
- **Database `data/teleownermap.duckdb` is read-only for everyone until Dec 7.** Several read-only connections at once are fine; one read-write connection locks out everyone else. Anything that must write goes to a separate file (as NANP does: `data/nanp_staging.duckdb`).
- **Heavy jobs** (negative-control rerun ~6 min, NANP import, matching): add a line under **Running now** before starting and remove it after. Only one heavy job at a time.
- **Tests:** run `.venv/bin/pytest -q` and `.venv/bin/ruff check .` before calling work done. A failure in another lane's area goes under **Requests**; don't fix it yourself.
- **Numbers in the paper come from `results/` files only.** If your work changes a number another lane relies on, say so under **Handoffs**; Lane F then reruns `python scripts/make_result_figures.py`.

## Round 1 (2026-12-03) — done

- **A (session 1):** negative-control scoring (`results/negative_control_scores.md`, `tab:alarms`), self-owner fix, Malone labels. Committed (c42cb77).
- **B (session 2):** five results figures (`scripts/make_result_figures.py`), `api.ownership()`, README fix (committed 7b3362e); then figures on the dashboard and `docs/paper_figures_notes.md` (not yet committed).
- **C (session 3):** Limitations/AI-use and Ethics drafts as bullets, `docs/methodology_current.md` (not yet committed).
- **D (session 4):** NANP import into the staging DB, name matching, `results/nanp_coverage.md` (not yet committed; label sample still open). Full suite 245 passed on 2026-12-04.
- **Numbers to use** (full handoff text in this file's git history, commit c42cb77):
  - Negative controls (88 FRNs): false-alarm FRNs documented 1 (1.1%), 0 without stale filings; named-upstream 22 (25.0%: 14 stale, 5 data error, 4 unresolved, overlapping), 9 (10.2%) without stale; parent recovered 54 (61.4%) documented / 55 (62.5%) named-upstream; 40 alarming (control, owner) pairs; over-allocated 14 / 72. RMD completeness sample: fully accounted 38 (19%), nothing accounted 96 (48%).
  - Double-counting fix on 88 FRNs: 9,741 named links dropped, 112 kept on 49 FRNs.
  - NANP (staging file only): exact cleaned-name links for 2,567 of 2,946 OCN companies (87.1%), holding 91.3% of assigned number blocks, all unverified, precision not yet measured. `schema.py` gained `NANP_DDL` and `connect_nanp()` only; main-DB `DDL`/`connect()` unchanged.

## Round 2 lanes (2026-12-04)

### Lane E — Held-out case-study reconstruction (week 6, last evaluation item)
**Owner:** session 1
**Owns:** new folder `ground_truth/graphs/held_out/` (P1, P2, P10–P12 graphs + its own `cases.csv`, so the development-case results stay untouched); `src/teleownermap/ground_truth.py` (extend only); new `src/teleownermap/case_study.py` + tests; new `results/case_study.md`; `src/teleownermap/paper_tables.py` (adds a held-out table) and `results/paper_tables.*`; `ground_truth/cases.md` (ask the user first; Lane G also adds to it).
1. Scope with the user first (decision 2026-11-23: score as a hybrid, with numbers where bulk data + `a_aatc` can rebuild a case, walk-throughs from hand-built graphs for the rest). P1/P2 (U.S. Cellular designated entities) have FCC licensees; P10–P12 (Uzbek cases) have no FCC data.
2. Build the held-out graphs from `cases.md` (the user verifies each hop against the primary document), then run disclosed vs full view (as for P3–P9) and, for P1/P2, what the tool finds from the bulk data alone with owner-revealing documents hidden.
3. Write `results/case_study.md`, add a held-out table to `results/paper_tables.*`, hand off the numbers to Lanes F and G.
**Status (2026-12-04):** done; encoding confirmed by the user. Lane E complete.
**Ready to commit:** — (all Lane E work committed in e775a4b, 2026-12-04)

### Lane F — Web app (week 7) and figures
**Owner:** session 2 (claimed 2026-12-04)
**Owns:** `src/teleownermap/api.py`, `tests/test_api.py`, `dashboard/` and/or a new `webapp/` folder, `scripts/make_result_figures.py`, `results/figures/`, `docs/paper_figures_notes.md`.
1. Agree the minimum scope with the user first (decided: the web app may slip past the deadline; decided features: search, owner probabilities, evidence trail, "possible match, unverified" labels, toggle for unverified matches, Cytoscape.js graph view). Local, self-hosted, database read-only, built on `api.py`.
2. Build it, with tests for the server side. Post the start command under **Handoffs** for Lane H (`SETUP.md`, Docker).
3. Keep figures current: rerun `python scripts/make_result_figures.py` after any handoff that changes a results file (Lane E's held-out numbers may need a figure; ask the user).
**Status:** item 1 scoped with the user; item 2 first version built 2026-12-04 (search, entity card, three-view owner probabilities, Cytoscape graph, evidence trail, token); item 3 figures current.
**Ready to commit (round 2):** `webapp/` (app.py, static/index.html, app.js, app.css, vendor/cytoscape.min.js + LICENSE + README.txt), `src/teleownermap/api.py`, `tests/test_api.py`, `tests/test_webapp.py`, `pyproject.toml` (new `web` extra) (+ Lane F bullets in `docs/decisions.md`, `docs/methodology.md`, `docs/plan.md`)
**Ready to commit (round 1 leftovers):** `results/figures/` (regenerated), `dashboard/index.html`, `dashboard/serve.py`, `docs/paper_figures_notes.md`

### Lane G — Paper bullets and docs in sync (week 8)
**Owner:** session 3 (claimed 2026-12-04)
**Status (2026-12-04):** all six items done. Lane G complete.
**Owns:** `docs/paper_*.md` (except `paper_figures_notes.md`), `docs/related_work_stir_shaken.md`, `docs/methodology_current.md`, `ASSUMPTIONS.md`.
1. Close the 3 `[OPEN]` items in the Limitations draft with the final numbers above (Malone and self-owner are settled). — **done 2026-12-04** (double-count recount, alarm numbers and NANP coverage in; only P6–P8 left = item 6).
2. Results bullets from `results/` (all tables and figures, final numbers), one fact per bullet with its source file. Held-out case results last, after Lane E's handoff. — **done 2026-12-04** (`docs/paper_results_pointers.md`, incl. §8 held-out from lane E).
3. Related Work bullets: STIR/SHAKEN paper (and check whether it is from the advisor's group). — **done 2026-12-04** (`docs/related_work_stir_shaken.md` as bullets; advisor-group check dropped by the user).
4. List slide/paper inconsistencies for the user with page refs ($113M vs $133M, "Afron", "O'Conner", "et. al.", Feamster attribution). — **done 2026-12-04** (`docs/paper_inconsistencies.md`).
5. Bring `ASSUMPTIONS.md` and `methodology_current.md` up to date with the 2026-12-03/04 decisions (two-rate scoring, rule 1 widened twice, unclassified licensee walked like a company, NANP staging). — **done 2026-12-04** (lane F's four stale spots fixed, plus RMD/NANP sources and the stale C/P lines; new §5c negative controls).
6. P6–P8 publicly-traded flags, once the user has run `scripts/check_listing_quotes.py`: note sources in `cases.md` (ask first; coordinate with Lane E, which is also adding to it) and update ASSUMPTIONS.md's "(open)". — **done 2026-12-04** (user checked all 17 quotes; notes under P6–P8 in `cases.md`; ASSUMPTIONS "(open)" closed; P7 62.70% kept as conflicting figure).
**Ready to commit (round 1 leftovers):** `docs/paper_limitations_ai_draft.md`, `docs/paper_ethics_draft.md`, `docs/methodology_current.md`
**Ready to commit (round 2):** `docs/paper_results_pointers.md`, `docs/paper_limitations_ai_draft.md`, `docs/methodology_current.md`, `docs/related_work_stir_shaken.md`, `docs/paper_inconsistencies.md`, `ASSUMPTIONS.md`, `ground_truth/cases.md`

### Lane H — NANP finish, Docker and setup guide (weeks 6–7)
**Owner:** session 4 (claimed 2026-12-04)
**Owns:** NANP files (`src/teleownermap/ingest/nanp.py`, `src/teleownermap/matching/nanp.py`, `src/teleownermap/nanp_coverage.py`, `tests/test_nanp*.py`, `results/nanp_coverage.md`, NANP parts of `schema.py`, `docs/data_model.md`, `docs/architecture.md`); `SETUP.md`; `README.md`. (Docker files moved to Lane I, open for another session.)
1. ~~Finish NANP~~ done 2026-12-04: label sample moved to further work (user decision); NANP plan item ticked. No full matching rerun and no change to main-DB numbers before Dec 7.
2. ~~Docker~~ moved to **Lane I** below (user, 2026-12-04), so it runs in parallel with item 4. Original text: Docker one-command setup (decided: self-hosted only): builds the package, downloads and ingests data into a mounted volume, runs the web app (start command from Lane F). Agree with the user what the one command does, given ~20 GB of data and the download time. — decided 2026-12-04: two commands (one-time `docker compose run --rm setup`, then `docker compose up`), key in `./secrets/hmac.key`; compose file held until Lane F posts the web app start command.
3. Update `SETUP.md` (draft from 2026-11-19, user still to review) and the README quick start: install, ingest (FCC, GLEIF, RMD, NANP), library search, web app, Docker. — **done 2026-12-04** (RMD and NANP loading, NANP matching, library lookups, all report commands, Lane F's stale spots fixed); Docker section waits for item 2.
4. **Done 2026-12-04:** phone-number lookup over the NANP staging file (`python -m teleownermap.matching.nanp lookup NPA-NXX…`: code holder plus unverified FCC/RMD/GLEIF candidates). NANP stays in the staging file until after Dec 7; the paper reports it from `results/nanp_coverage.md`.
**Ready to commit:** `SETUP.md`, `README.md` (web app and Docker pointers, stale "not built yet" lines removed); earlier Lane H work committed in e775a4b.

### Lane I — Docker setup (open: any free session may claim it)
**Owner:** session 2 (claimed 2026-12-04, alongside Lane F)
**Owns:** new `Dockerfile`, `.dockerignore`, `docker-compose.yml`, any new `docker/` folder; one line `secrets/` in `.gitignore`; the Docker section of `SETUP.md` (append a new step; Lane H, session 4, owns the rest of `SETUP.md` and `README.md`: put README changes under **Requests** to Lane H).
Decided by the user (docs/decisions.md, 2026-12-04; don't reopen, ask the user only about anything not covered here):
- Self-hosted only. **Two commands:** a one-time `docker compose run --rm setup` that downloads and loads FCC and GLEIF, then RMD and NANP *if* their hand-downloaded files are already in `data/snapshots/rmd/<date>/` and `data/snapshots/nanpa/<date>/` (skip with a clear message otherwise), then runs `python -m teleownermap.matching run` and `python -m teleownermap.matching.nanp run`; afterwards `docker compose up` starts the app. The same steps and order as `SETUP.md` steps 5–6.
- **Secret key** in a separate, gitignored `./secrets/hmac.key`, mounted into the container and pointed to with `TELEOWNERMAP_HMAC_KEY_FILE`, outside `data/`. The tool creates it on first load if missing.
- **`docker compose up` (the app service) waits for Lane F's web app start command** (posted under Handoffs). Build the image and the `setup` service now; add the app service when the command exists.
Facts to build on: the tool finds `data/` relative to the installed code (`ingest/download.py` `DEFAULT_DATA_DIR`), so install with `pip install -e .` in the image and mount `./data` at the project's `data/` path; FCC downloads need `curl` in the image; Python ≥ 3.11; ~8 GB RAM (`--low-memory` for 4 GB) and ~20 GB disk; downloads stop on HTTP 403/429 by design.
**Careful when testing:** never point a test run at the real `data/` folder: a setup run would open `data/teleownermap.duckdb` read-write (locking out every session) and start multi-GB downloads. Test the build, and the setup service against a throwaway data folder (e.g. under your scratchpad) with small fake snapshot files or by stopping after the first step.
Deliverables: the files above, a "Docker" step in `SETUP.md`, a decision/methodology bullet for anything new the user decides, tests if any Python is added; list files under Ready to commit.
**Status:** done 2026-12-04 (session 2). Not tested: a full real setup run (hours, ~20 GB; would lock the main DB if pointed at `data/`).
**Ready to commit:** `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `docker/setup.sh`, `.gitignore` (`secrets/`, `docker-results/`), `SETUP.md` (new step 10 only), `webapp/app.py` (missing-database message), `tests/test_webapp.py` (+ Lane I bullets in `docs/decisions.md`, `docs/methodology.md`, `docs/plan.md`)

### Lane J — RMD name matching (staging) + NANP/RMD label sample (2026-12-04, today only)
**Owner:** session 1 — **PAUSED 2026-12-04** by the user; pick up later today. **If the user's labeling doesn't happen today, drop it** (back to Stretch); Dec 5 is writing only.
**Owns:** new `src/teleownermap/matching/rmd.py` (+ tests), new `data/rmd_staging.duckdb` (gitignored), new `results/rmd_matching.md`, a label sample for NANP + RMD links (new `ground_truth/staging_match_labels.csv`); reads the main DB read-only. No existing results file or paper number changes.
**Decided (docs/decisions.md, 2026-12-04):** match all 11,593 RMD providers, headline the 9,563 whose FRN has no FCC records; reuse the saved models (`results/match_model_org_fcc.json` for RMD→FCC, `match_model_org_gleif.json` for RMD→GLEIF), no retraining, 0.9 rank-1 threshold, plus an exact-cleaned-name count; label sample = random 30 NANP exact-name links + random 30 RMD links at score ≥ 0.9.
**Found so far (nothing built yet):**
- RMD names and contacts live on the same `frn:` entities as FCC data; select them by `records.source_id = 'fcc_rmd/2026-11-23/Robocall_Mitigation_Database'`. Provider entities: 11,326 company, 192 unclassified, 19 government; the 11,097 `person` entities are contact people (leave out).
- RMD attributes: names 29,529 (incl. DBA/previous); company address (not sensitive) 11,572, 9,404 with full/ZIP/city hashes; sensitive addresses 11,087 (contact people's, likely); phones 22,192 (sensitive, `hmac_full` only, no email). Check which entity each phone hangs on before using it.
- FCC and GLEIF sides: reuse the November inputs still in the main DB, `match_input_fcc_org` (96,288 rows, built before the RMD import, so no RMD names) and `match_input_gleif`; same columns as `matching/prepare.py COLUMNS`.
- Saved org_fcc model is `dedupe_only` with `l.entity_id <> r.entity_id` in its blocking rules (keep: skips a provider's own FRN) and a `contact` comparison; switch `link_type` to `link_only` for RMD→FCC. org_gleif is already `link_only` with an `address` comparison. Saved priors kept as-is (note it in the report).
**To do:**
1. `matching/rmd.py` mirroring `matching/nanp.py` (attach main read-only as `m`; build `rmd_input` from RMD records with `normalize_company` names + hashes in `COLUMNS` layout; load each saved model JSON into a Linker over (`rmd_input`, `m.match_input_fcc_org` / `m.match_input_gleif`); predict at match weight ≥ 0; keep top 5 per provider; store `rmd_match_links` / `rmd_match_evidence` in `data/rmd_staging.duckdb`; record a `runs` row).
2. Report `results/rmd_matching.md`: providers with candidates and with a rank-1 link ≥ 0.9, exact-name links, split by FCC vs GLEIF and by "FRN already in FCC data" (rmd_coverage's flag) vs not; all unverified.
3. Label sample: draw 30 + 30 (seeded) into `ground_truth/staging_match_labels.csv` (entity IDs only); reuse `matching/label.py` (`LabelSession`, `describe`, `render_record`, `shared_hashes`; add a render hook to `label_cli`), with an OCN describe from the NANP staging file; precision with Wilson intervals; add the NANP precision to `results/nanp_coverage.md`.
4. Tests, `.gitignore` for the staging file, decisions/methodology bullets, hand-off numbers to the user (paper use only if the user asks).
**Ready to commit:** —

## After the deadline (in `docs/plan.md` Stretch since 2026-12-04)
Not planned for Dec 4–7, because each would change numbers the paper reports or needs data or user time we don't have:
- Revisit cross-source entity-type conflicts and which GLEIF columns staging keeps (week 6).
- Rerun full matching with RMD and NANP names (already decided 2026-12-03: not before Dec 7).
- NANP label sample (~30–50 exact-name links labeled by the user) to measure name-only precision (decided 2026-12-04: further work; the paper reports NANP links as unverified, precision not measured).
- Parents/affiliates from each RMD filing's page (user-guided).
- Advisor's extra datasets: FTC and FCC enforcement actions and press releases.

## Running now
(heavy jobs: `session N — what — started HH:MM`)
- session 2 — verification rerun of negative controls + RMD coverage, DB read-only, output to scratchpad (no results/ change) — started 09:03

## Requests (to another lane)
(`from lane X to lane Y: …`)
- from session 2 to lanes A and E (2026-12-04, cosmetic, numbers unaffected): reruns aren't byte-reproducible. (1) `negative_controls.entity_names` uses `mode(value)`, which picks arbitrarily among tied names, so e.g. frn:0026351536 prints as "Redwood Cable Holdings, LLC" or "R. Alan Butler" and capitalization flips ("ROBERT E HAVER"); `api.NAME_ORDER` is a deterministic order you could reuse. (2) Controllers at equal hops are listed in varying order in `negative_controls.md` (and its first-5 truncation) and `case_study.md`; sorting by (hops, name) would fix it. Verified 2026-12-04: rerunning negative controls, scores, RMD coverage, planted, case study and paper tables into a scratch folder changes no count, rate or share, only these names and orders.
- ~~from lane I to lane H~~ **done by lane H 2026-12-04** (README Docker line; step 10 kept where it is): Docker is done; please add a short Docker line to the README quick start pointing to `SETUP.md` step 10 (`mkdir -p data secrets docker-results`, `docker compose run --rm setup` once, then `docker compose up` and open the printed link). Step 10 is appended after your Troubleshooting step so your numbering is unchanged; renumber or move it if you prefer.
- ~~from lane F to lane G (2026-12-04)~~ **done by lane G 2026-12-04**: stale spots session 2 found in `ASSUMPTIONS.md` on 2026-12-03, for your item 5: (a) "Parties a source doesn't classify … are treated as final owners" needs the exception that the licensee being analyzed is walked like a company; (b) the Form 602 named-upstream bullet lacks rule A (drop repeated named links) and "a repeated stake is counted once"; (c) Known limitations lacks "results at past dates use present-day filings" (C/P date-aware rule dropped); (d) no negative-control evaluation section (>10% alarm threshold, labeling rules 1–6, FRN counting, control 7 answer-key update), parallel to §5b planted.

## Handoffs
(`lane X: what changed, which results file, which numbers`)
- **lane E → F, G (2026-12-04):** held-out case study done: `results/case_study.md`; new paper tables `tab:heldout` (hand graphs, disclosed vs full) and `tab:heldout-tool` (P1/P2 on FCC data) in `results/paper_tables.*`; no existing table changed. Key facts: P1/P2 hidden part is control, not equity (U.S. Cellular 2 → 1 hops, alleged); P10 hidden controller with no equity only in full view; P11 unchanged (anonymous 6% holder); P12 nominee link reaches Government Official A only in full view. Tool run (2026-10-25, no court docs): Advantage and King Street pass all checks (~90% through U.S. Cellular, Vail/DiNardo 1-hop control with ~0% equity); Carroll/Barat reach U.S. Cellular 100%, no DiNardo control (transferred 2012); DiNardo on 3 of 4 P2 records in named-upstream view. Unverified view wrongly merges TDS into U.S. Cellular (match score 0.997): a limitation example for Lane G. Lane F: a figure only if the user asks.
- **lane F → H (2026-12-04): web app start command.** *(Lane H: README and SETUP.md step 7 web-app sections added 2026-12-04.)* Install `pip install -e ".[web]"` (new optional extra in `pyproject.toml`: `flask>=3.0`). Run `python webapp/app.py [--db PATH] [--host 127.0.0.1] [--port 8770]`; it prints `Open http://localhost:PORT/?token=…` to stderr, and every request needs that token. In Docker use `--host 0.0.0.0` and publish the port; surface the printed link to the user (e.g. `docker compose logs`). The database is opened read-only, so it can't run while something holds a read-write connection. The README and `SETUP.md` need a short "web app" section (Lane H's files).
- **lane F → all (2026-12-04): display names.** `api` now shows an entity's newest dated name, else the name on the most records (was: alphabetical). This changes names in search hits, `describe` and `ownership` output (e.g. frn:0003290673 "Cellco Partnership", frn:0023917453 "Northstar Wireless, LLC"). No `results/` file uses `api`, so no paper number changes.

## Waiting on the user
- Commit the round 1 leftovers listed under Lanes F and G (Lane H committed in e775a4b) (plus their bullets in `docs/decisions.md`, `docs/methodology.md`, and this file), so round 2 starts clean.
- Review `ASSUMPTIONS.md` (after Lane G's update). (`results/rmd_coverage.md` review moved to after the deadline, `docs/plan.md` Stretch.)
- Submit the final (Dec 7, 17:00).

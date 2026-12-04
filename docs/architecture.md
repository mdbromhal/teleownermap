# Architecture and Software Engineering

**Status as of 2026-11-30.** Each item is marked **[built]** (in the repo, tested) or **[planned]** (decided in `docs/decisions.md`, not yet written). Data model details are in `docs/data_model.md`; the work log is `docs/methodology.md`.

## Overview
- `teleownermap` is an open-source Python package that traces public records to map the telecom space (FCC licensees, voice providers, numbering) to the company space (corporate families and owners): it walks ownership upward from each licensee or provider to the companies and people behind it.
- It walks ownership upward from a licensee and measures how well the real owner is hidden, using anonymity metrics (owner probabilities, Shannon entropy, anonymity set size, hop distribution).
- Two delivery targets: a Python library for developers **[built, partial]** and a self-hosted web app for non-technical journalists **[planned for week 7, Nov 20–22; may slip past the deadline]**.
- Design rule throughout: present evidence, don't conclude. The system never merges records, never invents precision, and every value traces back to a source.

## Pipeline (layers)
1. **Sources** **[built]**: download bulk files (FCC ULS license/application files, the Form 602/175 ownership file, the transfers file `a_aatc`, GLEIF's golden copy) as dated snapshots, keep unaltered local copies, and record URL, retrieval time, SHA-256 fingerprint and license for each. Form 602 exhibits are downloaded by the user in a browser and imported (FCC's firewall blocks automated download). The Robocall Mitigation Database CSV export is downloaded by the user and loaded as a dated snapshot **[built]**; NANPA Central Office Code assignments (OCNs, number blocks) **[built into a staging file; merged after Dec 7]**.
2. **Raw records** **[built]**: rows or passages pulled from each source, with an exact locator (file and line, or page) and parser version. Never edited after extraction; sensitive personal values and demographic fields are removed before storage.
3. **Statements** **[built]**: entities, identifiers, attributes, licenses, transmitter sites, relationships and events, one row per source statement. Disagreeing sources produce multiple rows rather than overwriting each other. GLEIF is held in staging tables and promoted for companies connected to FCC entities.
4. **Computed layer** **[partly built]**: entity matching with Splink ("possibly same" links, ranked, with per-comparison score breakdowns) **[built]**; "shares contact details" evidence (FRN entities sharing an address, phone or email hash) **[built]**; flags on FRNs whose records carry unrelated names **[built]**; timing percentiles for a match link against an auction or radio-service group **[built, command line only]**; inferred ownership links with evidence **[planned]**. All of it can be rebuilt from layers 1–3.
5. **Metrics** **[built]**: absorbing Markov chain over equity and nominee links, plus a separate control-reachability analysis; on the database, run side by side as a "documented" view, an "including unverified top matches" view and a "with named upstream parties" view (Form 602 named indirect holders and holdings counted as modeled links of 0 up to their stated share).
6. **Outputs** **[built: Markdown reports, library search API; planned: `ownership()` in the API, web UI]**: `results/*.md` reports; `src/teleownermap/api.py` (read-only): `find_entity` (name, FRN, LEI or RMD number), `find_person`, `describe` (names, IDs, state/country, licenses, statements with sources, "possibly same" candidates; never contact details or hashes); later a graph view.
7. **User review** **[planned]**: append-only, locally encrypted log of the user's match confirmations and rejections, exportable as an audit trail. (The hand-labeled match sample is for evaluation, not this log.)

## Repository layout
- `src/teleownermap/`: the package (src layout).
  - `schema.py` **[built]**: DuckDB DDL mirroring `docs/data_model.md`; `connect()` opens a database and creates the tables.
  - `metrics/ownership.py` **[built]**: ownership probabilities and anonymity metrics.
  - `metrics/timing.py` **[built]**: pair-timing and lead-time percentiles against a user-chosen comparison group, with group size, small-group flag (< 30 entities) and the "group may contain shells" caveat.
  - `metrics/from_db.py` **[built]**: loads a licensee's ownership graph from the database at a snapshot date and runs the metrics in three views: "documented" (documented links plus matches the user confirmed), "unverified" (also each entity's rank-1 candidate with match probability ≥ 0.9 that the user hasn't rejected, labeled "Possible match, unverified") and "named_upstream" (the documented view plus each walked company's Form 602 named indirect holders and named holdings as equity links of 0 up to the stated share, walked further and labeled as modeled; a party with a documented equity link into the same company isn't added again; at the high end owners can sum over 100% and are scaled down together, flagged as over-allocated). In every view it applies the Form 602 C/P rule: a filer with a current (C) filing is described by its C filings only, and links from a filer's proposed (P) filings are kept only when it has no C filing, labeled "proposed". A match pools the matched record's owner statements into one node for that view only; nothing is merged in the database and matches are never chained. Also builds timing comparison groups (licensees of one auction or radio service) and timing for a match link.
  - `negative_controls.py` **[built]**: runs every view on the negative-control FRNs (`ground_truth/negative_control_frns.csv`) and writes `results/negative_controls.md`: whether the expected parent is reached, named upstream or reachable in the named-upstream view, over-allocation per view, whether Form 602 proposed (P) filings were used, and counts split by FRNs with and without active licenses; controls with no FRNs are listed. No pass/fail is applied.
  - `planted.py` **[built]**: planted-structure test. `make-copy` copies the database to a marked test copy (`data/planted/teleownermap_planted.duckdb`, with a `planted_marker` row), `plant` inserts 30 seeded synthetic structures (every ID starts `planted:`, each on its own synthetic licensee: 10 shell chains of 2–5 hops, half with a named-only gap; 10 nominee arrangements (5 stated, 3 leaving only a shared address or contact person, 2 fully secret); 10 foreign parents reachable only through a GLEIF-shaped LEI record and a match link: 6 unverified, 2 confirmed, 2 below threshold), and `run` scores each plant in every view against its expected outcome, plus, for nominees, whether the listed holder and hidden owner share a contact detail (from `matching.shared.build`, run on the copy with `planted:` entities included) and writes `results/planted.md`. It refuses to plant into the main database or an unmarked copy.
  - `matching/` **[built]**: entity matching on Splink 5.0 (DuckDB backend, on the tool's capped connection).
    - `names.py`: company names split into a romanized, uppercased core (anyascii, after native-script legal forms such as 株式会社 or ПАО are replaced by Latin equivalents) and a legal-form suffix compared separately; person names keep FCC's "Last, First Middle" order.
    - `prepare.py`: Splink input tables (`match_input_*`), one row per entity and distinct normalized name, with lists of the stored address, phone and email hashes (no plain personal values); fills `frn_name_conflicts` (an FRN with names below Jaro-Winkler 0.88 of each other).
    - `model.py`: three runs (FRN companies with each other, FRN companies with GLEIF, FRN people with each other); name m-probabilities set by hand (0.85 / 0.07 / 0.05 / 0.03), everything else learned without labels (u from 5M seeded random pairs, m by EM); blocking rules on name, first word and shared ZIP, phone or email hashes.
    - `run.py`: trains, scores and stores up to 5 ranked candidates per entity (match weight > 0, names Jaro-Winkler ≥ 0.88) in `match_links`, with `match_evidence` rows (prior plus one per comparison) that sum to the match weight; promotes the GLEIF candidates and their parent chains (`gleif.promote`); writes each model to `results/match_model_*.json` and a `runs` row; drops Splink's working tables afterwards.
    - `shared.py`: rebuilds `shared_contacts` (one row per shared address, phone or email hash with every FRN entity that has it and how many do).
    - `label.py`: the seeded, stratified hand-labeling sample (`ground_truth/match_labels.csv`, entity IDs only), the terminal labeler (scores hidden; shows every name, address and owner, the years each FCC name appears, and each record's first and last filing dates) and the accuracy estimate (precision per run with Wilson intervals, weighted by stratum).
    - `__main__.py`: `python -m teleownermap.matching run [--only ...] | sample [--n 200] | label [--review] | evaluate | timing MATCH_ID (--auction ID | --service CODE)`; `evaluate` writes `results/match_eval.md`.
  - `ground_truth.py` **[built]**: loads hand-built case graphs, runs the metrics on them, writes the report.
  - `exhibits.py` **[built]**: lists a filing's exhibits (ownership-related first, read/unread, stable numbering) with download steps and the live-lookup warning; imports a user-downloaded PDF for one chosen exhibit and extracts page text with PyMuPDF.
  - `ingest/__main__.py` **[built]**: `python -m teleownermap.ingest fcc|gleif|rmd [--low-memory] [--no-download]`.
  - `ingest/rmd.py` **[built]**: Robocall Mitigation Database CSV export. Each filing attaches to the entity with its FRN (new entity otherwise); business, other DBA and previous DBA names as names (previous ones ended); each self-reported "other FRN" as a `self_reported_same_company` evidence link, never a merge; the contact person's name and title as a contact role, their phone and address only as keyed hashes (the phone hash also on the provider, for "shares contact details"); foreign status, country, STIR/SHAKEN implementation, provider types and dates as `rmd:` attributes. Parents and affiliates appear only on each filing's web page and aren't loaded.
  - `ingest/nanp.py` **[built, staging only]**: NANPA Central Office Code assignments (`python -m teleownermap.ingest nanp`, default `--db data/nanp_staging.duckdb` until the main database is writable after Dec 7). One entity per OCN with legal/DBA names split and state/parenthetical tags moved to a note; OCNs sharing a name linked as evidence; every code in a new `number_blocks` table; OCN MULT labeled as a placeholder.
  - `matching/nanp.py` **[built, staging only]**: NANP-only Splink run (name and legal form; NANPA has no addresses), main database attached read-only, links in the staging file's `nanp_match_links`; a small abbreviation table applies on both sides in this run only. `nanp_coverage.py` writes `results/nanp_coverage.md`. `nanp_lookup.py` **[built, staging only]**: `python -m teleownermap.matching.nanp lookup <phone number>` gives the number block's holder (OCN), same-name OCNs and its unverified candidates, reading both databases read-only.
  - `rmd_coverage.py` **[built]**: writes `results/rmd_coverage.md`: per provider group (domestic/foreign, provider type), how many RMD providers are already in the database, hold licenses, have any recorded owner, a documented owner, or a documented chain of 2+ hops; completeness of the documented view on a seeded sample of 200; shared contact details as counts only (never names or phones).
  - `paper_tables.py` **[built]**: writes the paper's results tables as `results/paper_tables.md` and `results/paper_tables.tex` (booktabs, wide tables as `table*`): data per source, match accuracy, development cases (disclosed vs full, recomputed from the case graphs), planted structures, negative controls per control, negative-control alarms (unreviewed upper bound, owner types from the database) and RMD coverage; the others are read from the reports in `results/`.
  - `known_parties.py` **[built; labeling paused 2026-11-30]**: `build` lists owners above 10% in negative-control results whose names don't contain the control's parent into `ground_truth/negative_control_known_parties.csv`; the walk-through labels them one at a time (stopped after 3 of 46, see `docs/decisions.md`).
  - `ingest/download.py` **[built]**: downloads bulk files as dated snapshots with the honest User-Agent "teleownermap", at least 1 s apart, stopping on HTTP 403/429; FCC through `curl` (FCC refuses Python's client), GLEIF through Python.
  - `ingest/fcc_owner.py` **[built]**: Form 602/175 ownership file (direct holders as equity, officers/directors as control, indirect holders and holdings as upper-bound "named" links outside the metrics).
  - `ingest/fcc_uls.py` and generated `ingest/uls_columns.py` **[built]**: ULS license and application files (licenses, licensees, contacts, sites, history, applications, transfers and assignments with FCC consent/consummation dates).
  - `ingest/gleif.py` **[built]**: GLEIF staging (whole golden copy) and `promote()` of chosen LEIs plus their parent chains (called by matching for each FCC entity's GLEIF candidates).
  - `ingest/hashing.py` **[built]**: local address/phone/email standardization and HMAC hashes; per-installation key in `~/.config/teleownermap/hmac.key`.
  - `ingest/_bulk.py` **[built]**: fast, memory-bounded inserts through temporary JSON-lines files in 50k-row batches (row-by-row inserts ran at ~2k rows/s).
- `tests/` **[built]**: 192 pytest tests for the schema, metrics, database metric views (three views), ground-truth loader, downloads, hashing, all three parsers, exhibits, timing, name normalization, matching runs, labeling, the negative-control and planted-structure tests, the user walk-throughs and the dashboard server.
- `ground_truth/` **[built, public]**: verified cases (`cases.md`), hand-built case graphs (`graphs/*.csv`), the negative-control answer key (`negative_controls.csv`) and the hand-labeled match sample (`match_labels.csv`, entity IDs and notes only). Source documents go in `ground_truth/sources/` (gitignored).
- `scripts/make_figures.py` **[built]**: paper figures (schema, architecture, pipeline) written as PDF, PNG and SVG to `results/figures/`. The schema figure reads tables and keys from the live DuckDB schema and fails if a table has no position assigned; the architecture and pipeline figures' built/planned labels are set by hand and need updating as stages are built.
- `dashboard/` **[built, local only]**: a project dashboard for the user and advisors (progress, deadlines, checklist, recent decisions and work, figures, ground-truth split, a Present mode). `serve.py` serves it on localhost (reached through an SSH tunnel) and answers only an allowlist of files, because other users on the shared server can reach localhost ports; it reads the repo's .md files and figures live. See `dashboard/README.md`.
- `results/`: generated outputs (`dev_cases.md`, `figures/`, `match_model_*.json`, and `match_eval.md` once evaluation runs).
- `data/` (gitignored): bulk downloads (`snapshots/`), imported exhibits (`fcc_exhibits/`) and the local database `teleownermap.duckdb`.
- `docs/`: plan, decisions, work log, data model, the dashboard pitch (`overview.md`), this file.
- `.github/workflows/lint.yml`: CI.

## Data storage
- **DuckDB** **[built]** for local use: embedded, single file, no server, so journalists can run it without database setup. Postgres is planned for a hosted deployment **[planned]**.
- Relational tables were chosen over a graph database (Neo4j) because the metrics are custom Python anyway, entity resolution is tabular, and it's simpler to deploy.
- Tables: provenance (`sources`, `records`), statements (`entities`, `entity_records`, `identifiers`, `attributes`, `licenses`, `license_sites`, `relationships`, `events`), exhibits (`exhibit_files`, `exhibit_skips`), GLEIF staging (`gleif_entities`, `gleif_relationships`, `gleif_exceptions`), computed (`evidence`, `match_links`, `match_evidence`, `shared_contacts`, `frn_name_conflicts`), user (`reviews`) and reproducibility (`runs`).
- Size and resources (measured 2026-10-30 to 11-09 on the full data): the FCC load takes ~13 min with a 2.64 GB memory peak; GLEIF staging ~7 min with 1.53 GB; matching 1.7 min with 1.7 GB; the database is 7.98 GB after matching (Splink's working tables are dropped after each run; they had grown it to 14 GB) and the downloads 0.9 GB. DuckDB is capped at 1 GB and 4 threads (`--low-memory`: 500 MB and 10k-row batches), so it fits an 8 GB laptop; ~20 GB of free disk leaves room for updates.
- Integrity rules are enforced by the database as `CHECK` constraints, not just application code, for example:
  - sensitive attributes, sites and sole-proprietor GLEIF rows must have null plain values (only HMAC hashes are stored);
  - documented relationships must cite a source record;
  - shares must be in [0, 1] with `share_min <= share_max`;
  - a relationship points to exactly one of an entity or a license;
  - an `unknown_owner` entity must name the company it belongs to;
  - enumerations (entity types, link graphs, legal status labels, date precisions) are fixed lists defined once in `schema.py`.
- The `runs` table (code version, snapshot labels, parameters) is written by each matching run (model version, prior, seed, thresholds, counts) **[built]**; ingestion and metric runs don't write to it yet **[planned]**.

## Metrics engine (`metrics/ownership.py`)
- Input is a list of `Stake` dataclasses (owner, owned, share range, confidence, graph type, source IDs). `combine_statements` merges statements about the same link into one range covering every reported value, keeps the highest confidence, and records any disagreement.
- **Owner probabilities**: builds the transient-to-transient matrix Q and transient-to-absorbing matrix R and solves (I − Q)B = R with `numpy.linalg.solve` to get absorption probabilities. Handles cross-holding loops; a loop that nothing ever leaves raises `ClosedOwnershipLoopError`.
- Unaccounted shares go to a per-company "unknown owner" endpoint ("public shareholders" for publicly traded companies). The unconfident part of an inferred link (share × (1 − confidence)) also goes there.
- Nominee links pass ownership through a proxy to the party it acts for; any remainder stays with the nominee.
- **Outputs per run** (`OwnershipResult`): owner probabilities, unknown and public share, entropy over all endpoints and over known owners only, anonymity set size, hop distribution, expected hops, over-allocated companies, and source discrepancies.
- **Ranges** (`analyze_range`): probabilities, unknown share and hop counts change monotonically with each share, so all range-end combinations are evaluated (up to 4096; beyond that, a seeded random sample, flagged `exact=False`). Entropy can peak mid-range, so its bounds are refined with `scipy.optimize.minimize` (L-BFGS-B, bounded). An optional, labeled midpoint mode is available.
- **Control**: analyzed separately as unweighted reachability (`control_reach`, breadth-first search over the whole ownership chain) and `control_without_equity`, with no probabilities or entropy.
- Graph traversal is implemented directly with the standard library (`collections.deque`, `heapq`) rather than a graph library.

## Ground-truth harness (`ground_truth.py`)
- Each case graph is a CSV with one row per source statement (owner, owned, link type, share range, legal status label, disclosed yes/no, dates, citation, note), so the user can check it in a spreadsheet.
- The loader validates rows, loads them into DuckDB through the real schema (fingerprinting each CSV with SHA-256 as its `sources` row, so the schema is exercised end to end), filters to links valid on the case's snapshot date, and runs the metrics for two views: "disclosed" (companies' own filings) and "full" (plus links from court/FCC documents).
- `python -m teleownermap.ground_truth` writes `results/dev_cases.md`.
- Evaluation design **[planned]**: held-out case reconstruction (P1, P2, P10–P12 kept untouched until final evaluation), planted structures in a separate marked data copy, and negative controls.
- Entity-matching evaluation **[in progress]**: a 206-pair seeded sample (11 run/score strata plus development-case pairs) labeled by the user with scores hidden; first round done (151 same, 5 different, 50 unsure), second round over the unsure pairs under way; `python -m teleownermap.matching evaluate` turns the labels into precision estimates. Labels are never used to train or tune the model.

## Packages
- **Runtime dependencies** (declared in `pyproject.toml`):
  - `duckdb>=1.3`: embedded database and schema enforcement. 1.3 is the minimum because the SQL uses the `lambda x: ...` syntax, which DuckDB 2.0 requires (it rejects the old `x -> ...`); tested on 1.5.6 and 2.0.0. Under 2.0, Splink gets its own cursor, since 2.0 refuses new work on a connection whose last result wasn't fully fetched.
  - `splink>=5,<6`: entity resolution (MIT), run on the DuckDB backend; explainable per-comparison match weights. Brings in `pyarrow` and `sqlglot`.
  - `anyascii>=0.3`: romanizes non-Latin names for matching.
  - `numpy>=1.26`: Markov chain matrices and linear solve; seeded random sampling.
  - `scipy>=1.11`: bounded numerical optimization for entropy bounds.
  - `pymupdf>=1.24`: exhibit PDF text extraction (pip-only install; AGPL-3.0 like this project).
- **System tool**: `curl` for FCC downloads (ships with macOS, Windows 10+ and most Linux).
  - `networkx>=3.3`: declared but **not currently imported anywhere**; traversal is hand-written (see open questions).
- **Standard library** used heavily: `dataclasses`, `csv`, `zipfile`, `hashlib`/`hmac` (fingerprints and keyed hashes), `urllib`, `subprocess`, `itertools`, `collections`, `pathlib`, `datetime`, `calendar`, `unicodedata`; the dashboard server uses only `http.server`.
- **Development tools** (`[dev]` extra): `pytest>=8` for tests, `ruff>=0.6` for linting and formatting.
- **Figures** (`[figures]` extra): `matplotlib>=3.8`, used only by `scripts/make_figures.py`, not by the library.
- **Build**: `hatchling` backend, wheel built from `src/teleownermap`.
- **Planned**: Cytoscape.js (web graph view), Docker (one-command self-hosted setup), Postgres (hosted storage). No other AI/ML is planned beyond Splink for now.
- Versions in the local environment as of this writing: Python 3.13, DuckDB 1.5.6, Splink 5.0.0, anyascii 0.3.3, NumPy 2.5.4, SciPy 1.18.1.

## Code standards, testing and CI
- Python ≥ 3.11; ruff with a 100-character line length and rule sets E, F, I (import order), B (bugbear) and UP (pyupgrade).
- Tests verify metrics and timing percentiles against hand-computed examples (including cross-holding loops, nominees, ranges and over-allocation), schema constraints (that bad rows are rejected), the ground-truth loader, downloads against a local test server (both clients, refusal handling), and each parser on small hand-made files, including privacy checks that no plain personal address, phone, email or demographic field reaches the database. Matching tests cover name normalization, small end-to-end Splink runs (evidence rows summing to the match weight, contact-only pairs kept out of "possibly same"), the labeling sample and evaluation, and both metric views. Dashboard tests check the allowlist, including path traversal and symlinks.
- Local commands: `.venv/bin/pytest -q`, `.venv/bin/ruff check .`, `.venv/bin/ruff format`.
- GitHub Actions runs `ruff check` and `ruff format --check` (Python 3.11) and the test suite (Python 3.11 and 3.13) on every push and pull request. A fresh CI install picks up the newest DuckDB (2.0.0 since 2026-11-09), which is how the 2.0 incompatibilities were found.

## Reproducibility and provenance
- Every downloaded file gets a local copy, URL, retrieval time and SHA-256 fingerprint; downloads are kept as dated snapshots, and snapshots used in the paper are pinned.
- Raw records are never edited; every computed result can be rebuilt from them.
- Every relationship row carries its legal status label (stated, alleged, admitted, settled finding, found) as a filter, never as a confidence number.
- Source documents and bulk data are gitignored so they can't be committed by accident; ground-truth notes and citations are public in the repo so others can reproduce the evaluation.

## Privacy and security engineering
- Sensitive personal fields (people's addresses, phone, fax and email; individual licensees' transmitter sites; sole proprietors' GLEIF addresses) are standardized, hashed with HMAC (addresses at full, ZIP and city level), and kept out of the database as plain values **[built]**. The unaltered downloads stay in gitignored `data/` so snapshots can be rebuilt.
- Race, ethnicity and sex fields in ULS records are never stored, not even hashed **[built]**.
- The HMAC key is random per installation, stored outside the database with user-only permissions **[built]**.
- No search history, click tracking or web-server access logs; only deliberate user decisions are stored, locally and encrypted **[planned]**.
- Matching reads only keyed hashes of addresses, phones and emails, never plain values **[built]**; the hand-labeling file holds entity IDs and notes, never names or personal details, because it is public **[built]**.
- The project dashboard binds to localhost and serves an allowlist of files, never the database or `ground_truth/sources/` **[built]**.
- Bulk downloads are preferred over per-entity live lookups; the exhibit guide shows the live-lookup warning before its link to the FCC filing **[built]**. Downloads identify the tool honestly and stop on refusal **[built]**.
- A short threat model will be written, including that adversaries can use the open method too **[planned]**.

## Licensing
- AGPL-3.0-only, no CLA or DCO, so anyone who modifies it, even to run it as a website, must publish their changes.

## Open questions and known gaps
- `networkx` is a declared dependency that nothing uses. Either drop it or use it (e.g. for subgraph extraction or export) — your call.
- Entity types across sources: the first source loaded still sets an FRN's type (FCC license files first); cross-source conflicts were scheduled for week 5 and are still open, as is which of GLEIF's 338 LEI columns staging keeps.
- Non-Latin names: matching compares every listed name (legal, other, transliterated) and romanizes the rest, but anyascii reads Japanese kanji as Chinese pinyin, so Japanese companies mostly match through their English or transliterated names (e.g. NTT DoCoMo's FRN → 株式会社NTTドコモ, 0.998).
- Match accuracy isn't measured yet: labeling round two is under way, then `evaluate`. If precision is poor, the hand-set name weights would be learned from a separate set of training labels.
- Matching only scores pairs its blocking rules propose, so renamed companies with a different first word and address are missed; recall is measured only against stored candidates.
- Timing evidence is available from the command line only; display waits for the library API and web app.
- The FCC bulk ownership file keeps only each filer's current filing; history before our first snapshot comes from the application files, `a_aatc` and documents.
- Exhibit text extraction doesn't OCR scanned pages; it counts them.
- `scripts/make_figures.py`'s architecture and pipeline statuses are set by hand (updated 2026-11-19), so they go stale as stages are built.
- `README.md` is still a placeholder.

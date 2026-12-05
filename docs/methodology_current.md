# Methodology: current state

A reference to the method as it stands (2026-12-05), organized by topic. For the dated history, including dead ends, see `docs/methodology.md`; for the reasons behind each choice, see `docs/decisions.md`. Numbers come from `results/`.

## 1. Ground truth

**Cases** (`ground_truth/cases.md`)
- 12 cases with concealed or contested ownership (P1–P12), plus Azercell (excluded).
- Development: P3–P9 (7). Held out: P1, P2, P10–P12 (5); not used to shape design choices.
- AI found candidate cases, documents and quotes; the author checked every hop against its primary document.
- Hops with no primary quote are labeled gaps, not dropped.
- Each hop has a legal status: stated / alleged / found / admitted / settled finding.

**Development-case graphs** (`ground_truth/graphs/P3–P9.csv`)
- Hand-built: 69 links, one per source statement, each tied to a `cases.md` row.
- One snapshot date per case (from FCC order adoption dates where available).
- Two views: *disclosed* (what the licensee's own filings state) vs *full* (all verified links, alleged and found included).
- Publicly-traded flags sourced and checked by the author for every listed company: DISH (P4), China Mobile Ltd (P6), China Telecom Corp Ltd (P7), China Unicom HK (P8), CITIC Telecom Int'l / CITIC Ltd (P9) (`ground_truth/publicly_traded_check.csv`).

**Negative controls** (`ground_truth/negative_control*.csv`)
- 17 legitimate carriers; TDS dropped (overlaps P1/P2).
- FRNs drafted from current-license licensee names; the author checked each one.
- 88 FRNs across 13 controls. Controls 9 (Altice), 14 (Cogent), 17 (Leap/Cingular) have no FRNs.
- Inactive FRNs included; Cingular/Cricket FRNs moved to control 1 (AT&T).
- Answer key = each carrier's top parent. Control 7 (Frontier) updated per FRN for sales closed before the snapshot (Verizon ×10, BCE ×1).
- 2 FRNs removed as belonging to another company (CommNet Cellular ≠ ATN's Commnet Wireless).

## 2. Data sources

| Source | Snapshot | What |
|---|---|---|
| FCC ULS bulk | 2026-10-24/25 | Licenses (market-based, cellular, paging, coast), Form 602/175 ownership, transfers (`a_aatc`) |
| FCC RMD | 2026-11-23 | Robocall Mitigation Database CSV export (user-downloaded) |
| GLEIF golden copy | 2026-10-30 | LEIs, parent relationships, reporting exceptions |
| Form 602 exhibits | — | PDFs downloaded by hand (45 pages) |
| NANPA OCN | 2026-11-23 | Central office code assignments; in a staging file (main-database schema) for the current version, loaded into the merge variants' database copies (A, B) |

**FCC ownership (Form 602)**
- Bulk file holds almost only each filer's newest filing (15,927 filings / 15,749 filers).
- Record types: direct holders, control (officers, directors, management), named indirect holders (F) and named holdings (H).
- FCC reports any link >50% or controlling as 100%, and repeats one stake at every level.
- C (current) vs P (proposed): a filer with any C filing → only its C filings; P-only filers kept, labeled "proposed".
- `type_entity` code "b" = government (checked on a ULS filing).

**FCC transfers (`a_aatc`)**
- Assignor → assignee, transferor → transferee links, with consent and consummation dates (1987–2026).

**GLEIF**
- Whole golden copy staged; entities promoted only along parent chains from matched LEIs.
- GLEIF's percentage is accounting consolidation, not equity, so it's labeled as such.
- "Ultimately consolidated by" kept as a cross-check, outside the graphs.

**RMD**
- 11,612 filings / 11,593 providers, attached by FRN.
- Names no owners; parent/affiliate fields only on web pages (not loaded).
- Self-listed other FRNs → "self-reported same company" evidence, not merges.

**NANP (OCN)** (`results/nanp_coverage.md`)
- 205,414 central office codes; 2,946 OCN companies, one entity each.
- Same names across OCNs linked as evidence, not merged.
- Exact cleaned-name links to FCC/RMD/GLEIF for 2,567 OCN companies (87.1%; 91.3% of assigned blocks); unverified apart from the labeled sample.
- Hand-labeled sample: 30 linked OCNs drawn at random, one exact-name partner each (seed 1204); one labeler, scores hidden.
- Exact-name precision 30/30 = 100% (95% CI 89–100%, Wilson).

**Exhibits**
- FCC blocks automated download → guided manual import.
- Text extracted (PyMuPDF, no AI, no OCR); evidence only, never turned into links.

## 3. Collection and storage

- Honest client label; ≥1 s between requests; stop on any HTTP 403/429.
- FCC bulk via curl (FCC refused Python's client); GLEIF via Python.
- Every downloaded file kept unchanged with URL + SHA-256.
- DuckDB, statement-based: raw records never edited; every fact traces to a source record.
- Matches, modeled links and metrics are computed on top, never written into raw data.
- DuckDB capped at 1 GB / 4 threads; full FCC load ~13 min, ~2.6 GB peak.

## 4. Privacy

- A person's street, city, ZIP, phone, fax, email and an individual licensee's transmitter sites are stored only as HMAC-SHA256 hashes.
- Random per-installation key, kept outside the DB.
- Race, ethnicity, sex never stored.
- Addresses normalized across FCC/GLEIF before hashing (region codes, street lines, country spellings).
- Search shows people with state, country and roles only.

## 5. Entity matching

- Splink (DuckDB backend); links stored with per-comparison evidence, never merges.
- Three models: FCC company↔company, FCC company↔GLEIF, FCC person↔person.
- Names romanized (anyascii); legal form split out and canonicalized.
- Comparisons: name (exact + frequency, Jaro-Winkler ≥0.95 / ≥0.88), legal form, one combined "contact" comparison (address / phone / email hashes), entity type.
- Name m-probabilities set by hand; the rest by EM (unsupervised EM learned "shares an office" instead of "same entity").
- Candidates need name JW ≥ 0.88. Shared contacts go in a separate table (`shared_contacts`) as relationship evidence, not identity.
- Threshold 0.9, fixed before labeling.
- FRNs with unrelated names flagged (`frn_name_conflicts`); 20,813 of 90,180 FRNs have >1 name.
- Variant B (the paper's version; database copy): all three models retrained with the RMD names on the FRN entities and NANP loaded; NANP name run repeated against B and its links loaded; models in `results/merged_b/`.
- Variant A (database copy): the stored NANP and RMD staging links loaded as they are, no retraining.
- Main database and the current version: RMD names not in the main matching run; matched separately in a staging file:
  - Saved November FCC and GLEIF models reused, no retraining; main DB read-only (`data/rmd_staging.duckdb`).
  - Pairs kept at match weight ≥ 0, top 5 per provider and target; never the provider's own FRN; threshold 0.9.
  - Exact-name pairs counted separately before scoring ("same name, not verified").
  - Precision: 30 random rank-1 links ≥ 0.9, FCC and GLEIF pooled (seed 1204), one labeler: 26/30 = 87% (95% CI 70–95%). (`results/rmd_matching.md`)

**Match evaluation** (`results/match_eval.md`)
- 206 seeded pairs across 11 strata; one labeler; scores hidden; two rounds (unsure pairs revisited with filing dates and name years).
- Rank-1 precision at ≥0.9: org_fcc 100% (92–100), org_gleif 97% (85–99), person_fcc 84% (62–94; n=19).
- Below 0.9, still the same entity: companies 87–92%, people 41% → threshold is conservative.
- Recall only over pairs the blocking rules proposed.
- Variant B (`results/merged_b/match_eval.md`): each labeled pair placed by B's own rank and score (202 of 206 still stored, 4 left out); org_fcc 100% (92–100; n=43), org_gleif 97% (86–99), person_fcc 84% (62–94); below 0.9 still the same entity: 94% / 85% / 41%; indicative, since pairs only B proposes were never labeled.

## 6. Ownership model and metrics

**Walk**
- Absorbing Markov chain over equity stakes × link confidence.
- Each company's unaccounted share → its own "unknown owner" endpoint.
- Listed companies' unaccounted share → "public shareholders".
- Share ranges kept as ranges; unstated share = 0–100%. Results are lower/upper bounds over all range ends (numerical search for entropy).
- Nominee links pass ownership/control through to the principal.
- An unclassified starting licensee is walked like a company (fixes the "licensee owns itself" error).
- Owners summing >100% at the high end are scaled down together and flagged "over-allocated".

**Metrics**
- Owner probabilities; unknown share; public share.
- Shannon entropy (all endpoints and known-only).
- Anonymity set size; expected hops / hop distribution.
- Control reach: unweighted, over the whole equity chain (control on any owner counts at its hop + 1).
- "Control without equity" flag, unless the controller's own owners hold equity in the chain.

**Views**
- *Documented*: stated equity/nominee links only.
- *Unverified*: + match links ≥0.9 (labeled "possible match, unverified").
- *Named-upstream*: documented + Form 602 named indirect holders/holdings as modeled links (0 to the stated share), walked further.
  - Skips named links filed after the snapshot and parties with a documented link into the same company.
  - Double-count fix: drop named Y → C when Y already reaches C via other owners that can carry ≥ Y's stated share; else keep with a note. On the 88 FRNs: 9,741 dropped, 112 kept (49 FRNs).

**Timing evidence**
- Percentile of pair timing / lead time within a user-chosen comparison group.
- Flagged when the group has <30 entities; groups may contain shells.
- Shown as evidence only; never feeds scores or metrics.

## 7. Evaluation

**Development cases P3–P9** (`results/dev_cases.md`, `tab:dev`)
- Question: when the hidden part of a real case is added, do the metrics change?
- Input: the hand-built graphs (one row per verified source statement), not the FCC bulk data. The bulk ownership file holds only recent filings, so it can't show these cases as they were in 2005–2022.
- Each case is run at its own date (e.g. P3 on 2005-06-09) in two views:
  - *Disclosed*: only what the licensee's own filings said, i.e. what the FCC saw.
  - *Full*: also the links that later came out in FCC orders or court documents (alleged, found or admitted).
- Result: the equity metrics (who ends up owning what share, unknown share, entropy, anonymity set, hops) are the same in both views for all 14 licensees.
- The hidden part was control, not shares: the full view only adds controllers. P3: Donald R. DePriest (Sandra M. DePriest holds 100% of the equity in both views); P4: DISH Network over Northstar and SNR; P5: Gabelli entities over all five licensees.
- So a share-based metric alone would have missed every development case; this is why control is traced separately.
- Running the tool itself on FCC bulk data and scoring it was only possible for held-out P1/P2 (`tab:heldout-tool`, below); for the development cases the hand-built graphs stand in (the "hybrid" scoring decided 2026-11-19).

**Planted structures** (`results/planted.md`, `tab:planted`)
- Question: does the tool find hiding patterns it is designed to find, and miss the ones it can't see?
- 30 made-up structures planted in a marked copy of the database (`data/planted/`; every ID starts `planted:`), each on its own made-up licensee, so the real data is untouched.
- A plant counts as *found* in a view if the hidden owner gets an ownership share above zero. Every plant's expected outcome was written down before running.
- Three patterns, 10 plants each:
  - *Shell chains*: the hidden owner sits 2–5 companies above the licensee. 5 have a filing at every level ("documented chain"); 5 have a gap where the top shell files nothing and only the licensee's Form 602 names the owner as an indirect holder ("named-only gap").
  - *Nominees*: a registered holder fronts for the hidden owner. 5 have a filing saying so ("stated"); 3 leave only a shared address or contact person ("clue-only"); 2 leave no trace ("secret").
  - *Foreign parents*: reachable only through a GLEIF record and a "possibly same" match. 6 matches unverified (score ≥ 0.9), 2 confirmed by a user, 2 below the 0.9 threshold.
- Result: all 30 came out as expected (0 differences).
  - Found in the documented view: 12 of 12 expected (documented chains, stated nominees, confirmed matches).
  - Found with unverified matches: 18 of 18 (those 12 plus the 6 unverified matches).
  - Found with named upstream parties: 17 of 17 (the 12 plus the 5 named-only gaps).
  - Clue-only nominees: never found as owners, but all 3 are flagged as "shares contact details" with the holder, a lead for a human.
  - Secret nominees (2) and below-threshold matches (2): missed in every view, as designed; nothing in the data points to them.
- Limit: this checks that the walk, the views, the nominee rule and match handling work as designed. It says nothing about how often real owners hide this way.

**Negative controls** (`results/negative_controls.md`, `results/negative_control_scores.md`)
- Question: on legitimate carriers with nothing hidden, does the tool find the known parent, and how often does it wrongly point to an outsider?
- Input: the real database (snapshot 2026-10-25), 88 FRNs belonging to 13 carriers (§1). Answer key: each carrier's top parent.
- Two views are scored: *documented* and *named upstream*.

*Two measures*
- **Parent recovered**: in the documented view, the walk reaches the parent or the parent is named as an upstream holder in a filing; in the named-upstream view, the walk reaches it in that view.
- **Alarm**: an owner other than the expected parent (its own subsidiaries included) that could hold more than 10% of an FRN (the upper end of its range). 10% is the level at which FCC requires Form 602 disclosure.

*Labeling the alarms*
- Every alarming owner got one label, under rules set by the author:
  - Correct alarms: *actual owner* (the answer key was outdated and the tool was right), *family* (the parent's own subsidiary or former name), *known holder* (a publicly disclosed major shareholder).
  - False alarms: *stale filing* (ownership from before the parent bought the carrier: a filing made before the purchase, a later filing still describing the old stake, or a stake held through a company the parent later bought), *data error* (the tool misread the data), *unresolved* (no explanation found).
  - An FRN that turned out to belong to another company was removed from the answer key instead of labeled.
- AI drafted each label with a cited source and quote; the author checked every one.
- An FRN counts as a false alarm if any of its alarming owners is a false alarm, even if it also has a correct one.
- Two false-alarm rates: as a user would see it, and without stale filings (out-of-date FCC filings rather than a tool error).

*Results*
- Parent recovered: documented 54 of 88 (61.4%), named upstream 59 of 88 (67.0%).
  - In the documented view this is almost all naming: the walk itself reaches the parent for only 1 FRN, and the parent is named upstream for 53.
  - The walk stops because intermediate companies file no Form 602 of their own (e.g. Cellco → GTE Wireless).
- Documented view: 18 FRNs have an alarm, 17 of them only correct ones. False alarms: 1 of 88 (1.1%), 0 without stale filings.
- Named-upstream view: 46 FRNs have an alarm, 24 only correct ones. False alarms: 22 of 88 (25.0%), 9 of 88 (10.2%) without stale filings.
  - Causes (an FRN can have several): 14 stale filing, 5 data error (all Japan's Ministry of Finance), 4 unresolved.
  - 12 of the 22 also carry a correct alarm.
- 40 alarming (carrier, owner) pairs across both views, each counted once: 19 actual owner, 13 stale filing, 4 known holder, 2 family, 1 data error, 1 unresolved. No unexplained outsider.
  - The 19 "actual owner" pairs are answer-key errors the tool caught: real sales the key didn't reflect (e.g. Apollo/Brightspeed, Searchlight/Consolidated, Liberty Latin America).
- Trade-off: the named-upstream view finds more parents but raises more false alarms, mostly from stale filings.

**Held-out cases** (`results/case_study.md`, `tab:heldout`, `tab:heldout-tool`)
- P1, P2, P10–P12; not used to shape any design choice; scored as a hybrid.
- Hand-built graphs, disclosed vs full at each case's own date: unknown and public shares identical in both views for every licensee; the hidden part shows in control (P1/P2: U.S. Cellular 2 → 1 hops; P10 and P12: government official as controller only in the full view; P11: no controller found).
- Tool run on FCC bulk data alone (snapshot 2026-10-25, no court documents) for P1/P2, scored as a checklist over 6 licensee records: U.S. Cellular reached 4/6 documented, 5/6 named-upstream; disclosed controller shown 2/6 documented, 4/6 named-upstream; equity/control mismatch 2/6 in every view.
- Present-day filings: Carroll and Barat were transferred to U.S. Cellular in 2012.

**Merge versions** (`results/merged_vs_current.md`, `tab:merge`)
- Current, A (links loaded) and B (retrained), each in its own database copy; reports rerun per version into `results/merged_*`.
- 8 of 10 paper tables identical; A changes only `tab:data`, B `tab:data` and `tab:match`.
- Negative-control scores identical in all three.
- On B a closed ownership loop (company merged with its parent) is reported for that view instead of stopping the run.

**RMD coverage** (`results/rmd_coverage.md`)
- Of 11,593 providers: 17.5% already in DB, 5.4% hold FCC licenses, 13.9% any recorded owner, 6.2% documented owner, 2.5% chain ≥2 hops.
- Foreign providers: 13 of 2,194 in DB.

## 8. Outputs

- Paper tables: `python -m teleownermap.paper_tables` → `results/paper_tables.{md,tex}`; per version `--db --results DIR --out DIR` (reports missing from DIR come from `results/` and are listed in the header).
- Merge comparison: `python -m teleownermap.merged_compare` → `results/merged_vs_current.md`.
- Figures: `scripts/make_figures.py` (schema/architecture/pipeline), `scripts/make_result_figures.py` (results; numbers parsed from `results/`).
- Library API (`teleownermap.api`): `find_entity`, `find_person`, `describe`, `ownership(entity_id, snapshot)`; read-only.
- Phone-number lookup: `python -m teleownermap.matching.nanp lookup <number>` → the number block's OCN, same-name OCNs and unverified candidates.
- Local web app (`webapp/`, Flask): search, entity card, owner probabilities in the three views at a chosen date, graph whose edges open their source records; read-only, per-start token; Docker setup in `SETUP.md`.
- User review (`teleownermap.review`; web app `--reviews`): confirm / reject / unsure a match; append-only, newest wins, CSV audit trail; confirmed → documented view, rejected → out of the unverified view; not encrypted. No reviews were recorded for any paper result.

## 9. Tried and dropped (one line each; see `methodology.md`)

- Automated exhibit crawler: FCC refuses self-identified requests.
- Fully unsupervised Splink EM: learned shared offices, not identity.
- Date-aware C/P rule: no effect in 2026; erased past-date evidence.
- Per-party share cap (rule B) for double counting: changed no alarm.
- Tor analogy in title and framing: removed.

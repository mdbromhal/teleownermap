# Notes: Future work

Bullet notes to write the paper's Future Work from (D10, 2026-12-04). One item per bullet: **what** — *why deferred* — `source`. No new claims; each item is already in the cited file. `docs/proposed_future_methodology.md` (the user's Oct 25 plan) was read with the user's OK; most of it is done, and only its still-open items are used here.

## More data sources

- **State corporate registries, OpenCorporates, ICIJ, foreign national registries.** — *Not reached before the deadline; FCC + GLEIF came first as the investigation's starting point and the cleanest free parent data.* — `plan.md` Stretch (earlier items); `decisions.md` l. 8; limitations draft "Data coverage".
- **FTC and FCC enforcement actions and press releases** (advisor's suggestion). — *Needs data and user time not available before Dec 7.* — `plan.md` Stretch; `decisions.md` l. 290.
- **RMD parents/affiliates from each filing's web page** (the CSV export has no such fields). — *User-guided step; needs time not available before Dec 7.* — `plan.md` Stretch; limitations draft "Data coverage".
- **Other FCC license services** (microwave, amateur, GMRS, ship, aircraft, private land mobile are not loaded). — *Scope limit, stated as a limitation.* — limitations draft "Data coverage".
- **OCR for scanned exhibit PDFs** (scanned exhibits aren't read today). — *Stated as a limitation.* — limitations draft "Ownership filings".
- **Service Provider Codes from the STIR/SHAKEN authors' public certificate set** as "possibly same" links; RMD STIR/SHAKEN status shown next to ownership (column already ingested). — *Emailing the authors left until after Dec 7.* — `plan.md` Stretch (earlier items); `decisions.md` l. 286.

## NANP and RMD (staging data)

- **Load NANP into the main database** (staging file written in the main schema so the same command can do it). — *Main DB read-only for the parallel sessions until Dec 7; loading could shift numbers treated as final.* — `decisions.md` l. 258, 278; `plan.md` week 6 NANP item.
- **Rerun full matching with RMD and NANP names in the main database.** — *Would change numbers the paper reports; decided not before Dec 7. Run side by side on 2026-12-04 as merge variant B in a database copy; the main database is unchanged.* — `plan.md` Stretch; `decisions.md` l. 290 and 2026-12-04 merge entries; `results/merged_b/`.
- **Load the RMD staging links into the main database** (with NANP). — *Main DB read-only until Dec 7; links stay in `data/rmd_staging.duckdb`. Loaded on 2026-12-04 in a copy only (merge variant A).* — `plan.md` Stretch; `decisions.md` (2026-12-04, merge variants).
- **RMD threshold experiment:** label samples at 0.7–0.9, 0.5–0.7 and exact-name-only pairs (rerun keeping all pairs), then compare precision and coverage per threshold. — *User won't label more before the deadline; 0.9 kept for the paper.* — `decisions.md` (2026-12-04, RMD threshold).
- **Verify RMD "same name" pairs** (1,168 new / 2,136 all providers with an exact-name partner at any score). — *Labels cover only the ≥ 0.9 tier.* — `results/rmd_matching.md`; `decisions.md` (2026-12-04).
- **Measure NANP Splink name-only precision** (only exact-name links were labeled). — *Out of Round 3's scope.* — `results/nanp_coverage.md`.
- **Second labeler** for the NANP and RMD samples (one labeler, 30 each). — *Time.* — `results/nanp_coverage.md`, `results/rmd_matching.md`.

## Ownership over time

- **Real ownership history from archived weekly FCC bulk snapshots (or per-filing pages).** — *The bulk file keeps only each filer's newest Form 602, so past ownership can't be rebuilt from it.* — `plan.md` Stretch (earlier items); limitations draft "Current vs. proposed filings".
- **Full C/P date fix:** check each proposed (P) filing against completed transfers in `a_aatc`; filter every view to filings made by the snapshot. — *The date-aware rule was measured and dropped: no change today, and it erased past evidence without history data.* — `plan.md` Stretch (earlier items); `decisions.md` l. 213, 247.
- **Change-over-time analysis** (metrics across a case's history, e.g. P7 before/after 2007, P9's 2008 CITIC transfer). — *Each case is analyzed at one snapshot date.* — `decisions.md` l. 91; limitations draft "Modeling choices".
- **Flag stale ownership filings** (filed before a completed transfer of control, via `a_aatc`). — *Came out of the alarm labeling (rule 1); stale filings are themselves a finding.* — `plan.md` Stretch (earlier items); limitations draft "Evaluation".

## Matching and data model

- **Fix FRN sharing** (directors/subsidiaries filed under the filer's own FRN fold into one entity, e.g. Doyon, Limited): separate entities with "listed under FRN X" as evidence, then rebuild, rerun matching and re-label person pairs. — *Needs a rebuild and re-labeling; company results hold up.* — `plan.md` Stretch (earlier items); `decisions.md` l. 189; limitations draft "Shared FRNs".
- **Cross-source entity-type conflicts and which GLEIF columns staging keeps.** — *Would change reported numbers.* — `plan.md` Stretch; `decisions.md` l. 290.
- **Recall beyond the blocking rules** (a renamed company with a different first word and address is never scored); transliteration-aware name comparison was planned. — *Stated as a limitation.* — limitations draft "Entity matching"; `proposed_future_methodology.md` l. 13.
- **Guard against matches that merge a company with its own owner or subsidiary.** On variant B a new link (score 0.991, shared DBA name and address) merged Shenandoah Cable Television with its parent, closing an ownership loop in the unverified view; the report now says so instead of stopping. — *Found on 2026-12-04; only reported.* — `methodology.md` (2026-12-04, closed loops); `decisions.md` (2026-12-04).
- **Named-upstream view built on the unverified-matches view** instead of the documented view. — *Changed one thing at a time; to revisit.* — `plan.md` Stretch (earlier items); `decisions.md` l. 208.

## Tool features

- **Red-flag overlay** (PEPs, secrecy jurisdictions, GLEIF reporting exceptions) kept outside the probabilities. — *Planned as a later, separate layer so subjective weights stay visible.* — `decisions.md` l. 16, 111; `plan.md` Stretch (earlier items).
- **"Most suspicious licensees" ranking.** — *Deferred as a later feature.* — `decisions.md` l. 9.
- **BODS export.** — `decisions.md` l. 17; `plan.md` Stretch (earlier items).
- **Public site (e.g. GitHub Pages)**; self-hosted only for now. — *Hosting cost and publisher liability.* — `decisions.md` l. 10.
- **User review log: confirm or reject matches from the web app or library**, stored append-only and encrypted locally, exportable as an audit trail (the metrics already read the `reviews` table; nothing writes to it except the planted test). — *Not built before the deadline.* — `plan.md` Stretch (earlier items); `decisions.md`; formerly `architecture.md` layer 7.
- **Show timing evidence in the library and web app** (command line only today). — *Not built before the deadline.* — `architecture.md` open questions.
- **Inferred ownership links with evidence and a confidence below 1** (the metrics support them; nothing creates them). — *Not built before the deadline.* — formerly `architecture.md` layer 4.
- **Postgres for a hosted deployment** (DuckDB only today). — *Self-hosted only for now.* — formerly `architecture.md` Data storage.
- **Record ingestion and metric runs in the `runs` table** (only matching runs are recorded). — *Not built before the deadline.* — formerly `architecture.md` Data storage.
- **Timing evidence from more event types** (incorporation dates, officer changes, FRN registration dates are not available from the loaded sources). — *Needs other registries.* — `ASSUMPTIONS.md` l. 13, 252; `proposed_future_methodology.md` l. 11.
- **Short threat model** (incl. adversaries using the open method; admin can brute-force hashes). — *Not written yet.* — `decisions.md` l. 54; `proposed_future_methodology.md` l. 21.
- **LLM extraction / graph ML.** — *Time limit, explainability, no labeled data.* — `decisions.md` l. 44.

## Evaluation

- **Evaluate a full matching rerun with its own label sample.** Variant B's precision re-places the November labels by B's scores (202 of 206 still stored), so it is indicative, not a fresh random sample. — *Labels drawn before the rerun; no time to label again.* — `decisions.md` (2026-12-04, evaluate B); `results/merged_b/match_eval.md`.
- **Bigger ground truth** (7 dev + 5 held-out cases) and **more than one labeler** (all match labels by one person). — *Stated as limitations.* — limitations draft "Evaluation", "Entity matching".
- **Negative controls' open notes:** ATN's missing Exhibit 21 URL, #17's unopened FCC orders, Deutsche Telekom's stake from a primary source (10-K/proxy) instead of a secondary summary. — *Optional, not reached.* — `proposed_future_methodology.md` l. 23; `methodology.md` l. 13; `ground_truth/negative_controls.csv` row 3.
- **P4 row 7 from FCC 15-104 ¶¶ 14–17** (an FCC "found" de facto control label). — *Optional; not opened before the deadline.* — `plan.md` Stretch.
- **Confirm the 8 GB RAM / ~20 GB disk target** with one full real setup run (Docker never run end to end). — *Takes hours.* — `plan.md` Stretch; limitations draft "Hardware".

## Not for the paper (project chores)

- After Dec 7: delete the merge database copies (`data/teleownermap.merged_{a,b}.duckdb`, `data/nanp_staging.merged_b.duckdb`). — `decisions.md` (2026-12-04).

- User: review `results/rmd_coverage.md`. — `plan.md` Stretch.
- Confirm which NANP/OCN source the advisor meant. — `plan.md` Stretch.

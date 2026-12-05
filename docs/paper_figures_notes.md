# Figure caption notes (Lane B)

Notes for writing the captions of the seven results figures and the three system figures. Each figure is in `results/figures/<name>.pdf`. Results figures are made by `python scripts/make_result_figures.py` from the results file named below; system figures by `python scripts/make_figures.py`. Numbers as of 2026-12-05 (all results figures regenerate identically from `results/`). If a results file changes, rerun the script and recheck the numbers here.

## `dev_cases`: development cases P3–P9

- Source: `results/dev_cases.md` (`tab:dev`).
- Shows one bar per licensee: where ultimate ownership ends (named owners / public shareholders / unknown owner). Hatched = depends on where a reported share range falls. Right column = controllers found only in the full view.
- Each case is shown at its own snapshot date (P3 2005-06-09 … P9 2022-03-16), not the 2026-10-25 database snapshot.
- Main point: disclosed and full views give **identical equity results for all 14 licensees**. The difference is only in control: Donald R. DePriest (P3), DISH Network Corp. (P4), Gabelli and Gabelli-related entities (P5).
- Rows merged: P4 Northstar and SNR (same result); P5's five licensees (Fortunet, High Country, New England, Southeast, Theta), all 100% unknown.
- P6 hatched 30% = PRC government or China Mobile Limited's public shareholders, depending on the 70–100% range for CMCC → China Mobile Limited (sources disagree).
- Bars use lower bounds; for exact ranges see `tab:dev`.

## `negative_controls`: legitimate carriers

- Source: `results/negative_control_scores.md` (`tab:alarms`).
- Left panel: the 88 FRNs per view, split into no alarm / correct alarms only / false and correct alarms / false only. Right panel: the alarming (control, owner) pairs by reviewed label.
- Caption numbers: parent recovered **54 of 88 (61.4%) documented, 59 of 88 (67.0%) named-upstream**. False-alarm FRNs **1 of 88 (1.1%) documented, 22 of 88 (25.0%) named-upstream**; without stale filings **0 and 9 of 88 (10.2%)**.
- An alarm = an owner outside the expected parent with more than 10% of an FRN. Correct alarms are labeled actual owner, family or known holder; wrong ones are stale filing, data error or unresolved (no outsiders found).
- Per-FRN causes overlap (one FRN can have several), so the right panel counts owner pairs, which don't.
- Not printed in the figure: segments of 1 (documented: 1 actual owner, 1 family, 1 false-only FRN; named-upstream: 1 unresolved and 1 data-error pair). Give these in the caption or point to `tab:alarms`.
- Final: every label is checked, including control 1's "Malone, John C" (confirmed 2026-12-03). Lane A's handoff calls these numbers final.

## `rmd_coverage`: Robocall Mitigation Database providers

- Source: `results/rmd_coverage.md`. RMD snapshot 2026-11-23; FCC ownership snapshot 2026-10-25.
- Funnel of 11,593 providers: 2,030 (17.5%) in our database → 1,606 (13.9%) any recorded owner → 723 (6.2%) documented owner → 286 (2.5%) documented chain of 2 or more hops.
- Domestic vs foreign stacked. 2,194 foreign providers, of which 13 are in our database and 4 have a documented owner (too few to see in the bars).
- "Any recorded owner" includes Form 602 named indirect holders. The RMD itself names no owners.
- The 2+ hops stage ignores dates.

## `planted`: planted structures

- Source: `results/planted.md`. 30 plants on synthetic licensees in a marked copy of the database.
- Grid: plants found out of plants placed, per pattern and view. The last column is "shares contact details" evidence (a lead, not an owner).
- Caption number: **every plant came out as expected (0 differences)**. The grid shows only found counts; the expected counts are in `results/planted.md`.
- What it tests: the walk, the nominee rule, the named-upstream view and match handling work as designed. It does **not** measure how often real data hides owners this way (ASSUMPTIONS §5b).
- Secret nominees (2) are missed in every view and leave no clue. Name this limit in the caption.

## `match_precision`: entity matching

- Source: `results/merged_b/match_eval.md` when present (the paper leads with variant B, 2026-12-04), else `results/match_eval.md`. B's numbers: the 206 November hand-labeled pairs (one labeler) re-placed by B's own scores, 202 still stored, so indicative (the axis label says so); B's org ↔ org FCC 100% (43 labeled), org ↔ GLEIF 97%, person 84%; below 0.9: 94%, 85%, 41%. The current-version numbers below stay in `tab:merge` and fig. `merge`.
- Left: precision of rank-1 matches at score ≥ 0.9 (org ↔ org FCC 100%, org ↔ GLEIF 97%, person ↔ person 84%). Right: share of stored candidates below 0.9 that are the same entity (B: 94%, 85%, 41%; current version: 92%, 87%, 41%).
- Intervals are 95% Wilson intervals on the effective sample size, with strata weighted by their share of stored links.
- The right panel is why the 0.9 threshold is conservative: most company candidates below it are still the same entity.
- Recall is only relative to stored candidates. Pairs that no blocking rule proposed were never scored.
- Person matching has the widest intervals (19 and 30 labels).

## `staging_links`: NANP and RMD name links

- Source: `results/nanp_coverage.md` and `results/rmd_matching.md` (both from staging files, not the main database); same numbers as `tab:staging-links`. Added 2026-12-04 (Session 1).
- Left: share linked, all unverified. NANP: OCN companies with an exact cleaned-name link to an FCC, RMD or GLEIF entity, 2,567 of 2,946 (87.1%). RMD, rank-1 score ≥ 0.9: 1.3% of the 9,511 new providers with a usable name (dark) and 3.6% of all 11,533 (light). RMD, exact name at any score: 12.3% of new providers.
- "New" = the provider's FRN wasn't in the database before the RMD import (9,563 providers; 52 have no usable name).
- Right: precision from 30 hand labels each, one labeler, 95% Wilson intervals: NANP 30/30 = 100% (89–100%), sampled per OCN; RMD 26/30 = 87% (70–95%), sample pooled over all providers, not only new ones. The RMD exact-name count has no precision ("not measured"): same name, not verified to be the same company.
- RMD links use the saved November models without retraining. All 4 wrong RMD links are FCC links; 3 are related companies (parent/subsidiary, "I" vs "II", sold and renamed).
- Most exact-name RMD pairs score below 0.9, which is why the exact-name bar is far longer than the 0.9 bar; whether a lower threshold would work is future work.

## `merge`: current vs merge variants A and B

- Source: `results/merged_*/paper_tables.md` via `results/merged_vs_current.md` (`tab:merge`).
- Left: links at score ≥ 0.9 per version. FCC company ↔ FCC company 7,182 / 7,182 / 7,907; FCC company ↔ GLEIF 2,563 / 2,563 / 2,575 (current / A / B).
- Right: precision with 95% Wilson intervals, the same in all three (100% and 97%); B's re-places the November labels by B's scores, so it is indicative.
- Current = main database (NANP and the NANP/RMD links in staging files); A = staging links loaded, no retraining; B = NANP loaded and all models retrained with the RMD and NANP names. The paper leads with B.
- People (223 links in all three) aren't shown.
- Main point: retraining (B) adds ~725 FCC company links at the same precision; loading links alone (A) changes nothing at ≥ 0.9.

## System figures (`scripts/make_figures.py`; no numbers)

- **`architecture`**: the seven layers of `docs/architecture.md` (Sources → Raw records → Statements → Computed layer → Metrics → Outputs → User review), each with the code that implements it; side inputs: hand-built case graphs (into Statements) and evaluation answer keys (into Outputs); engineering strip (Python, DuckDB, Splink, NumPy, SciPy, Flask, Docker, pytest, ruff in CI, AGPL-3.0). Every layer is built (2026-12-05). Phone lookup is command line only.
- **`pipeline`**: the same stages as data flow (Collect → Extract → Record statements → Match and infer → Measure → Present), with what each produces, and the user-review loop (confirm / reject matches feeds back into matching). "Infer" = timing and shared-contact evidence; no inferred ownership links are created.
- **`schema`**: every database table with primary and foreign keys, read from `schema.py`, grouped in bands: Provenance (with GLEIF staging nested inside), What sources say, Computed on top (rebuildable), User and reproducibility.
- Text and stage boxes are set by hand in the script; the schema is generated from the code.

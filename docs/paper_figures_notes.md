# Figure caption notes (Lane B)

Notes for writing the captions of the five results figures. Each figure is in `results/figures/<name>.pdf` and is made by `python scripts/make_result_figures.py` from the results file named below. Numbers are as of 2026-12-03 19:22 (Lane A's final rerun). If a results file changes, rerun the script and recheck the numbers here.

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
- Caption numbers: parent recovered **54 of 88 (61.4%) documented, 55 of 88 (62.5%) named-upstream**. False-alarm FRNs **1 of 88 (1.1%) documented, 22 of 88 (25.0%) named-upstream**; without stale filings **0 and 9 of 88 (10.2%)**.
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

- Source: `results/match_eval.md`. 206 hand-labeled pairs, one labeler.
- Left: precision of rank-1 matches at score ≥ 0.9 (org ↔ org FCC 100%, org ↔ GLEIF 97%, person ↔ person 84%). Right: share of stored candidates below 0.9 that are the same entity (92%, 87%, 41%).
- Intervals are 95% Wilson intervals on the effective sample size, with strata weighted by their share of stored links.
- The right panel is why the 0.9 threshold is conservative: most company candidates below it are still the same entity.
- Recall is only relative to stored candidates. Pairs that no blocking rule proposed were never scored.
- Person matching has the widest intervals (19 and 30 labels).

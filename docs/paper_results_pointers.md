# Pointers for writing Results (2026-11-30)

Bullet pointers, not prose: you write the section. Numbers come from `results/paper_tables.md` (generated 14:21 on 2026-11-30). **Before pasting any number, regenerate the tables** (`python -m teleownermap.paper_tables`): the alarm labeling and the double-counting fix will change the negative-control rows. Table labels (`tab:…`) match `results/paper_tables.tex`.

## Suggested order

Lead with what the data covers, then each evaluation in the order the Methods section introduces them.

1. Data (tab:data) → 2. Matching accuracy (tab:match) → 3. Development cases (tab:dev) → 4. Planted structures (tab:planted) → 5. Negative controls (tab:negctl, tab:alarms) → 6. How much RMD ownership is visible (tab:rmd)

## 1. Data loaded (tab:data)

- Scale in one sentence: 11.4M FCC source records, 11,612 RMD filings, 9,581 promoted GLEIF records out of 3.48M staged, 45 exhibit pages imported by hand.
- The entity counts (1.02M companies, 791k people) are mostly parties named in individual filings, not distinct real-world organizations. Say so, or readers will read them as a census.
- State plainly that the NANP import is in progress.

## 2. Entity matching (tab:match)

- Headline: companies 100% (FCC–FCC) and 97% (FCC–GLEIF) rank-1 precision at the 0.9 threshold; people 84%.
- Always give the intervals and the labeled counts with the percentages. People rest on 19 labels (62–94%), so the 84% is soft.
- The interesting finding is in the column "same entity among links below": 92% / 87% of the sampled candidates below 0.9 were still the same entity. The threshold is conservative, and the "unverified" view misses most true duplicates (~9,000 FCC pairs). This is a result, not just a limitation.
- Recall is relative to blocking. Say it in the same sentence as any recall-like claim.

## 3. Development cases P3–P9 (tab:dev)

- The core comparison is "disclosed" (filings alone) vs. "full" (verified ground truth). What makes the case is where the two differ.
  - In P3, P4 and P5, ownership metrics are identical in both views, but the full view adds a controller: DePriest (P3), DISH (P4), Gabelli (P5). A pointer for your argument: hidden influence in these cases shows up as control, not equity.
  - P5: 100% unknown owner in both views; the filings disclose nothing. Entropy 1.00 bit.
  - P6–P9: no difference between views. The state-owned chains are disclosed; what's hidden is not the owner but the significance of the owner. This fits the advisor's "public records → ownership structure" framing.
- P4's 85% "public" is DISH being publicly traded (now sourced, see `ground_truth/cases.md`). Explain that "public" means public shareholders, not unknown owners.
- Ranges (P6: entropy 0.00–0.88) come from share ranges; one sentence on why a range is reported instead of a point.

## 4. Planted structures (tab:planted)

- 30 of 30 plants behaved as designed in every view. Present this as a check that the implementation is correct, not as a detection rate (Limitations already says so).
- The informative rows:
  - "named-only gap": found only in the named-upstream view (5/5), which is why that view exists.
  - "clue-only nominees": 0 found as owner, 3/3 surfaced as "shares contact details". The tool shows the clue without inventing an owner.
  - "secret nominees": missed by design, which shows the limit.

## 5. Negative controls (tab:negctl, tab:alarms)

- Parent recovery: the documented walk reaches the known parent for only 2 of 90 FRNs, but 54 name the parent as an upstream party, and the named-upstream view reaches 55. The main finding is that structured filings stop at intermediate companies and the parent appears only as a named upstream party.
- Over-allocation: 15 FRNs in the documented view vs. 72 in named-upstream. The double-counting fix (branch `metric-fixes`, not merged yet) leaves these counts the same but lowers many share ceilings (e.g. Japan's Ministry of Finance 32% → 16%). Recheck after the merge.
- Alarms: for the draft, report them as an unreviewed upper bound. Documented view: 21 of 90 FRNs. Named-upstream view: 49 of 90. Use the breakdown by owner type. After the fix merges: still 49 FRNs, but owners drop from 44 to 41 in the named-upstream view.
- For the final paper, replace this with the rule-based labels and the breakdown by cause (stale filing / tool data error / unexplained outsider) per the 2026-11-30 decisions. The labeling session is producing those.
- Watch your wording: a false alarm here means "the tool flags an owner a journalist would then have to rule out", not "the tool is wrong".

## 6. RMD voice providers (tab:rmd)

- The coverage headline: of 11,593 voice providers in the RMD, only 17.5% appear anywhere in FCC/GLEIF data, 6.2% have a documented owner, and 2.5% have a chain of 2+ hops.
- Foreign providers: 13 of 2,194 (0.6%) appear in our data. A strong sentence for the motivation.
- The sample of 200 providers with documented owners: 20% fully accounted, 33% partly, 46% with nothing accounted (in `results/rmd_coverage.md`, not in the table). Worth a sentence.
- This ties to the STIR/SHAKEN paper's RMD counts (Related Work; see `docs/related_work_stir_shaken.md`).

## Cross-cutting

- One sentence per table on what it shows before the numbers.
- Every evaluation has a "what this does not show" counterpart in Limitations. Point there instead of hedging inside Results.
- A figure would help: a disclosed vs. full chain diagram for one case (P4 or P9), or a bar chart for tab:rmd. `scripts/make_figures.py` exists for figures.

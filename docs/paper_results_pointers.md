# Notes: Results

Facts for writing Results (2026-12-04). One fact per bullet, each with its source. All numbers are final unless marked `[OPEN]`. Table labels match `results/paper_tables.tex`; figure captions are in `docs/paper_figures_notes.md`. Old pointers version (with suggested framing): git history.

Order used here: data → matching → merge versions → dev cases → planted → negative controls → RMD → NANP → held-out.

The paper leads with merge variant B (decided 2026-12-04): §1 and §2 give B's numbers, with the current version's in brackets; every other section is identical in all three versions (§2b).

## 1. Data loaded (`tab:data`, `results/merged_b/paper_tables.md`; variant B)

- FCC ULS bulk (snapshots 2026-10-24/25): 11,377,992 source records.
- RMD export (2026-11-23): 11,612 filings.
- GLEIF (2026-10-30): 3,479,309 entities staged; 14,071 promoted (current 9,581).
- NANPA (2026-11-23): 205,414 code blocks, loaded into B's database (current: staging file only).
- Form 602 exhibits: 45 pages, downloaded by hand.
- Entities: 1,026,526 companies, 790,772 people, 13,175 governments, 35,888 unclassified; 225,267 licenses (current 1,022,059 companies, 13,171 governments).
- These are parties as named in filings, not distinct real-world organizations.
- Statements: 17,340 equity links, 27,762 control links, 2,119,850 other relationships (current 17,338 / 27,647 / 2,119,143).
- 50,925 stored "possibly same" match candidates (current 34,652).

## 2. Entity matching (`tab:match`, `results/merged_b/match_eval.md`; variant B)

- 206 hand-labeled pairs (drawn from the November candidates), one labeler, model scores hidden.
- On B each labeled pair is placed by B's own score: 202 still stored (6 in a different score band), 4 no longer stored and left out.
- So B's estimates are indicative: pairs only B proposes could not be labeled.
- Rank-1 precision at ≥0.9: FCC↔FCC companies 100% (92–100%, n=43); FCC↔GLEIF 97% (86–99%, n=37); people 84% (62–94%, n=19). Current: 100% (n=44), 97% (85–99%), 84%.
- Links at threshold: 7,907 / 2,575 / 223 (current 7,182 / 2,563 / 223).
- Same entity among candidates below 0.9: companies 94% (FCC) and 85% (GLEIF); people 41% (current 92% / 87% / 41%).
- Estimated same-entity pairs below threshold: ~12,538 (FCC companies), ~1,668 (GLEIF), ~24 (people) (current ~9,025 / ~1,621 / ~24).
- So the unverified view catches under half of FCC company duplicates.
- Intervals: 95% Wilson. Recall only relative to blocking candidates.

## 2b. Merge versions: current vs A vs B (`tab:merge`, fig. `merge`, `results/merged_vs_current.md`)

- Three versions, each in its own database copy: current (NANP and the NANP/RMD name links in staging files), A (staging links loaded, no retraining), B (NANP loaded, all three matching models retrained with the RMD and NANP names).
- Same rule in all three: only rank-1 links at score ≥ 0.9 enter the unverified-matches view.
- 8 of 10 paper tables identical in all three: `tab:dev`, `tab:heldout`, `tab:planted`, `tab:negctl`, `tab:alarms`, `tab:rmd`, `tab:staging-links`, `tab:heldout-tool`.
- A changes only `tab:data`; B changes `tab:data` and `tab:match`.
- Stored candidates: 34,652 / 45,657 / 50,925 (current / A / B).
- GLEIF records promoted: 9,581 / 14,064 / 14,071.
- FCC company links at ≥ 0.9: 7,182 / 7,182 / 7,907; FCC↔GLEIF 2,563 / 2,563 / 2,575; people 223 in all three.
- Precision at ≥ 0.9 the same in all three (100% / 97% / 84%); B's is indicative (§2).
- Negative-control scores identical in all three; B changes only unverified-view details (`results/merged_b/negative_controls.md`).
- Case study: identical apart from B's unverified view of King Street walking 9 links instead of 7, same outcome (`results/merged_b/case_study.md`).
- B's NANP name run gives the same links as the staging run: 9,870 links, 1,171 rank-1 ≥ 0.9 (`docs/methodology.md`, variant B).
- B merges one company with its parent (Shenandoah Cable Television ↔ Shenandoah Telecommunications Company, score 0.991, shared DBA name and address), closing an ownership loop in the unverified view of Control 11; reported, metrics blank for that view (`results/merged_b/negative_controls.md`).

## 3. Development cases P3–P9 (`tab:dev`, `results/dev_cases.md`, fig. `dev_cases`)

- Disclosed (filings alone) vs full (verified ground truth), each at the case's own snapshot date.
- Equity metrics (unknown, public, entropy, anonymity set, hops) identical in both views for all 14 licensees.
- Difference only in control reach: full view adds Donald R. DePriest (P3), DISH Network Corp. (P4, both licensees), Gabelli entities (P5, all five).
- P5: 100% unknown owner in both views; entropy 1.00 bit.
- P4: 85% "public" = DISH's public shareholders (DISH listed; sourced), 15% unknown.
- P6–P9: no difference between views.
- P6: ranges (public 0–30%, entropy 0.00–0.88) come from a disputed 70–100% share.
- P7: 70.9% unknown, 29.1% public, 1 controller.
- P9: 66.4% public, 3.92 expected hops.

## 4. Planted structures (`tab:planted`, `results/planted.md`, fig. `planted`)

- 30 synthetic structures, each on its own synthetic licensee, in a marked DB copy.
- All 30 behaved as expected in every view (0 differences).
- Found: documented 12/12, unverified 18/18, named-upstream 17/17 (expected counts).
- Named-only gap shells: found only in the named-upstream view (5/5).
- Clue-only nominees: 0 found as owner; 3/3 shown as "shares contact details".
- Secret nominees: 0/2 in every view, no clue left.
- GLEIF parents: unverified matches found only in the unverified view (6/6); below-threshold never (0/2).
- Tests correct behaviour, not real-world detection rates.

## 5. Negative controls (`tab:negctl`, `tab:alarms`, `results/negative_controls.md`, `results/negative_control_scores.md`, fig. `negative_controls`)

**Parent recovery** (88 FRNs, 13 controls, snapshot 2026-10-25)
- Documented equity walk reaches the parent for 1 of 88.
- The parent is named as an upstream holder for 53 of 88.
- Named-upstream view reaches the parent for 59 of 88 (67.0%; 55 before the 2026-12-04 name-lookup fix).
- Parent recovered (walk or named): documented 54 (61.4%), named-upstream 59 (67.0%).
- Why the walk stops: intermediate holders file no Form 602 of their own (e.g. Cellco → GTE Wireless).
- Over-allocated FRNs: documented 14, named-upstream 72.

**Alarms** (owner outside the parent with >10%)
- FRNs with an alarm: documented 18 (17 only correct alarms), named-upstream 46 (24 only correct).
- False-alarm FRNs: documented 1 (1.1%), named-upstream 22 (25.0%).
- Named-upstream causes (overlap): 14 stale filing, 5 data error (all Japan's Ministry of Finance), 4 unresolved, 0 unexplained outsiders.
- 12 named-upstream false-alarm FRNs also carry a correct alarm.
- Without stale filings: documented 0, named-upstream 9 (10.2%).
- 40 alarming (control, owner) pairs: 19 actual owner, 13 stale filing, 4 known holder, 2 family, 1 data error, 1 unresolved.
- 19 "actual owner" pairs = answer-key errors the tool caught (e.g. Apollo/Brightspeed, Searchlight/Consolidated, Liberty Latin America).
- 35 distinct alarming owners: 24 people, 9 unclassified, 2 governments.

**Answer-key changes before scoring**
- 2 FRNs removed (belonged to CommNet Cellular, not ATN's Commnet Wireless).
- Control 7 (Frontier) updated per FRN for sales closed before the snapshot: Verizon ×10, BCE ×1.

**Double-counting fix** (`methodology.md`, 2026-12-03)
- 9,741 named links dropped, 112 kept (on 49 FRNs) to avoid undercounting.

## 6. RMD voice providers (`tab:rmd`, `results/rmd_coverage.md`, fig. `rmd_coverage`)

- 11,593 providers (RMD 2026-11-23; FCC ownership 2026-10-25).
- Already in our DB 2,030 (17.5%); hold FCC licenses 622 (5.4%).
- Any recorded owner 1,606 (13.9%); documented owner 723 (6.2%); documented chain ≥2 hops 286 (2.5%).
- Foreign providers: 13 of 2,194 (0.6%) in our DB; 4 with a documented owner.
- Sample of 200 with a documented owner: fully accounted 38 (19%), partly 66 (33%), nothing 96 (48%).
- Shared contact phones: 564 numbers shared by 2,034 providers (max 129 on one number).
- 1,584 providers' contact phones also appear in FCC bulk files.
- 726 contact names shared by 2+ providers (2,412 providers); same name ≠ same person.

**RMD name matching** (`results/rmd_matching.md`; staging file only) (`tab:staging-links`, fig. `staging_links`)
- Saved November models, no retraining; threshold 0.9 (same as everywhere else).
- Rank-1 link ≥ 0.9: 125 of the 9,563 providers new to the database; 413 of all 11,593.
- Precision at ≥ 0.9 (30 hand-labeled, FCC and GLEIF pooled): 26/30 = 87% (95% CI 70–95%).
- Same cleaned name, any score ("same name, not verified"): 1,168 of the new providers; 2,136 of all.

## 7. NANP (`results/nanp_coverage.md`; staging file only)

- 205,414 central office codes; 198,911 (96.8%) assigned; 142,900 (69.6%) pooled.
- 2,946 OCN companies.
- Exact cleaned-name links to FCC/RMD/GLEIF: 2,567 OCN companies (87.1%), holding 91.3% of assigned blocks.
- Exact-name precision (hand labels): 30/30 = 100% (95% CI 89–100%). Source: `results/nanp_coverage.md`.
- Caveat: exact-name links only (not the Splink candidates).
- Caveat: sampled per OCN (30 linked OCNs, one exact-name partner each), so OCNs with many partners count once.
- Caveat: one labeler.
- All other NANP links stay unverified. (`tab:staging-links`, fig. `staging_links`)
- B's `tab:data` lists NANPA as a loaded source (205,414 code blocks); its note says NANP data and the NANP and RMD name links are loaded (merge variant). The current version's lists it as "staging file".
- The NANP coverage and precision numbers above come from the staging run; B's NANP run gives the same links (§2b).

## 8. Held-out cases P1, P2, P10–P12

Sources: `results/case_study.md`, `tab:heldout`, `tab:heldout-tool`. Held out: not used to shape any design choice.

**Hand-built graphs, disclosed vs full** (`tab:heldout`; each case at its own date)
- Snapshots: P1 2015-01-29 (Auction 97 close), P2 2008-03-18 (Auction 73 close), P10 2008-06-30, P11 2014-12-31, P12 2009-06-30.
- Unknown and public shares identical in both views for every held-out licensee.
- Other equity metrics identical for P1, P2, P11 and Uzdunrobita (P12); they widen in the full view for P10 (entropy 0 → 0–1.00 bits, hops 1 → 1–2) and Takilant/KolorIt (entropy up to 1.00 → 1.58 bits).
- Otherwise the differences show in control, as in the dev cases.
- P1 (Advantage Spectrum): 14.2% unknown, 75.8% public (TDS), entropy 1.13; full view brings U.S. Cellular closer (2 → 1 hops).
- P2 (Carroll, Barat, King Street): wide ranges (unknown 0–100%); full view: U.S. Cellular 2 → 1 hops for all three.
- P10 (Unitel): 100% unknown in both views; full view adds an Uzbek government official as controller.
- P11 (Coscom): 94–100% unknown in both views; no controller found.
- P12 (Uzdunrobita, Takilant, KolorIt): full view adds Government Official A (all three) and Executive 1 (Uzdunrobita, KolorIt) as controllers.
- P10/P11 use only user-verified hops; links resting on unopened DOJ/SEC documents are gaps (unknown).
- Full-view link status: alleged (P1, P2), admitted (P10, P12 DOJ), settled findings (P12 SEC).

**Tool run on FCC bulk data alone, P1/P2** (`tab:heldout-tool`; snapshot 2026-10-25, no court documents loaded)
- Scored as a checklist per licensee record (6 records; two are second FRNs).
- (a) U.S. Cellular reached as owner: documented 4/6, unverified 5/6, named-upstream 5/6 (up to 90–100% through U.S. Cellular).
- (b) Disclosed controller (Vail for P1, DiNardo for P2) shown: documented 2/6, named-upstream 4/6.
- (c) DiNardo across the P2 partnerships: documented 1 of 4 records, named-upstream 3 of 4.
- (d) Equity/control mismatch (controller has control, U.S. Cellular carries the equity): 2/6 in every view (Advantage Spectrum, King Street).
- Caveat: present-day filings; Carroll and Barat were transferred to U.S. Cellular in 2012, so their filings now name U.S. Cellular as controller.

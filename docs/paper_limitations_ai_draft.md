# Notes: Limitations and AI-use disclosure

Bullet notes to write from (2026-12-03). Numbers from `results/paper_tables.md`. Sourced paragraph version: git commit 524d3f9.

## Limitations

**Data coverage**
- Sources: FCC ULS bulk files (4 services: market-based, cellular, paging, coast; all transfers in `a_aatc`), FCC Robocall Mitigation Database (RMD) export, GLEIF.
- Not used: state corporate registries, OpenCorporates, ICIJ leaks, foreign national registries.
- Licensees holding only microwave / amateur / GMRS / ship / aircraft / private land-mobile licenses are not loaded.
- RMD export has no parent/affiliate fields (only on each filing's web page; not ingested).
- NANP OCN data (2,946 OCN companies, 205,414 number blocks) is loaded only in database copies (merge variants A and B); the main database keeps it in a separate staging file (`results/merged_vs_current.md`).
- The NANP coverage and precision numbers come from the staging run (B's rerun gives the same links).
- Exact cleaned-name links for 2,567 of 2,946 OCN companies (87.1%, holding 91.3% of assigned blocks); unverified apart from the hand-labeled sample.
- Exact-name precision 30/30 (95% CI 89–100%): exact-name links only, sampled per OCN, one labeler (`results/nanp_coverage.md`).

**Ownership filings**
- FCC's bulk ownership file holds almost only each filer's newest Form 602 (15,927 filings for 15,749 filers), so past ownership can't be rebuilt from bulk data.
- Upper layers are often only in exhibit PDFs; FCC blocks automated download, so they're downloaded by hand (45 pages so far).
- Exhibit text is searchable evidence only, never turned into links; scanned exhibits aren't read (no OCR).

**Current vs. proposed filings**
- A filer with any C (current) filing: only its C filings are used. A filer with only P (proposed) filings: kept, labeled "proposed".
- Whether each proposed deal closed is not checked.
- Results at past case dates use present-day filings.
- A date-aware rule was measured and dropped: no change at the 2026 snapshot, and it removed nearly all Form 602 evidence at past dates (e.g. MariTEL's DePriest link, 2005).
- Real history would need archived weekly bulk files.

**Counting indirect holders**
- Form 602 repeats one stake at every level of a chain (e.g. NTT DoCoMo and NTT for one ~16% stake in AT&T Wireless).
- Documented view: direct holders only. Named-upstream view: adds indirect holders as modeled links.
- Double-count fix: drop named link Y → C if Y already reaches C via another owner and those routes carry ≥ Y's stated share; otherwise keep it.
- On the 88 negative-control FRNs: 9,741 named links dropped, 112 kept (on 49 FRNs) to avoid undercounting.
- Named-upstream shares are still upper bounds (Japan's Ministry of Finance: up to 16% in AT&T's chain; true ceiling ~6%).

**Entity matching**
- Splink probabilistic matching; records are linked, never merged.
- 206 pairs, one labeler. Rank-1 precision at 0.9: companies 97–100%; people 84% (95% CI 62–94%, n=19).
- The paper's version (B) retrains matching, but its labels come from the November sample: 202 of 206 re-placed by B's scores, 4 left out, so B's precision is indicative (`results/merged_b/match_eval.md`).
- Pairs only B proposes were never labeled.
- B merges one company with its own parent (Shenandoah Cable Television ↔ Shenandoah Telecommunications Company, 0.991, shared DBA name and address), closing an ownership loop in the unverified view; the report flags it, nothing stops such merges yet (`results/merged_b/negative_controls.md`, Control 11).
- Threshold fixed before labeling, not tuned.
- Conservative: most company candidates below 0.9 were the same entity; the "unverified matches" view catches under half of FCC duplicates.
- Recall only over pairs proposed by blocking, so a renamed company with a different first word and address is never scored.
- Bias: entities with many names get more chances; transliterated/common names.
- RMD name matching: precision at ≥ 0.9 is 26/30 = 87% (95% CI 70–95%), one labeler (`results/rmd_matching.md`).
- All 4 wrong RMD links point to FCC entities (`ground_truth/staging_match_labels.csv`).
- 3 of the 4 are related companies: parent/subsidiary, "I" vs "II", sold and renamed; 1 has different names.
- RMD exact-name counts (1,168 new / 2,136 all providers) are "same name, not verified": the labels cover only the ≥ 0.9 tier.

**Shared FRNs**
- Some filings put directors/subsidiaries under the filer's own FRN, so they fold into the filer (Doyon, Limited: ~50 names, typed "person").
- This weakens person matching and can hide layers; fixing it needs a rebuild and re-labeling (future work).

**Modeling choices**
- Share ranges kept as ranges; an unstated share = 0–100%, so many metrics are bounds.
- Unaccounted shares of listed companies are labeled "public shareholders", not hidden owners.
- Every listed-company flag is sourced and was checked by the author at its snapshot: DISH (P4), China Mobile Ltd (P6), China Telecom Corp Ltd (P7), China Unicom (HK) (P8), CITIC Telecom International and CITIC Ltd (P9).
- P7: a 2021 6-K gives the parent ~62.70% vs the graph's 70.89% (PSI, ~2020); kept as a conflicting figure, graph unchanged.
- Case graphs don't model owners above a listed company (e.g. the Ergens' ~52% of DISH).
- One snapshot per case, so change over time (e.g. P9's 2008 CITIC transfer) is not measured.
- Timing evidence is never scored; its comparison groups may contain shells.

**Evaluation**
- Small ground truth: 7 dev cases (P3–P9) and 5 held-out (P1, P2, P10–P12); Azercell excluded.
- Case reconstruction is a hybrid: scored where bulk data and transfers can rebuild a case; walk-throughs (hand-built graphs + exhibits) for older ones.
- Planted test (synthetic licensees, marked DB copy): checks the tool behaves as designed, not how often real owners hide this way. Fully secret nominees are undetectable by design.
- Negative controls: 88 user-verified FRNs of 13 carriers (2 wrong-company FRNs removed). The key names only the top parent, so subsidiaries, former names and disclosed holders can alarm.
- Parent recovered: documented 54/88 (61.4%), named-upstream 59/88 (67.0%).
- False alarms as a user sees them (FRNs with ≥1 wrong owner >10%): documented 1 (1.1%, a stale filing); named-upstream 22 (25.0%: 14 stale, 5 data error (all Japan's Ministry of Finance), 4 unresolved; causes overlap; 12 also show a correct owner).
- Without stale filings: documented 0; named-upstream 9 (10.2%).
- 40 alarming (control, owner) pairs: 19 actual owner (answer-key errors caught), 13 stale, 4 known holder, 2 family, 1 data error, 1 unresolved.
- The "licensee owns itself" tool error (unclassified starting licensee) was fixed before scoring.
- Stale filings are themselves a finding: public ownership records go out of date (the tool could flag filings that predate a completed transfer using `a_aatc`).
- Source: `results/negative_control_scores.md`, `tab:alarms`.

**Privacy and misuse**
- Personal details are stored only as keyed hashes, but an installation's admin can brute-force them.
- The method is public, so the people it studies can use it too.

**Hardware**
- 8 GB RAM / ~20 GB disk target for a full load not yet confirmed.

## AI-use disclosure

- Tool: Claude (Anthropic), via Claude Code. No other AI tools.
- Ground-truth research: AI found candidate cases, primary documents and quotes. The author checked every ownership hop against its primary document. Hops without a primary quote became gaps.
- Software: most of the code, tests and documentation were written with AI assistance. The author decided every modeling choice that can change a result; each is logged with its reason (`docs/decisions.md`, `ASSUMPTIONS.md`).
- The tool itself uses no generative AI. Its only learned part is Splink; exhibit text is extracted without AI.
- Labeling: the author made all 206 match labels alone, with scores hidden. For the alarms, the author set six rules, AI drafted each label with a cited source + quote, and the author checked every one against its citation.
- Labeling (2026-12-04): the author also labeled 60 NANP and RMD links alone (30 + 30), with scores hidden (`ground_truth/staging_match_labels.csv`); AI built the samples and the labeling tool.
- Paper: AI made figures, proofread, and produced bullet notes; the author wrote the text.

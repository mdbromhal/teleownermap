# Match accuracy

Hand-labeled sample in `ground_truth/match_labels.csv`; 206 of 206 pairs labeled (0 unsure, excluded). Estimates weight each stratum by its share of all stored links; intervals are 95% Wilson intervals on the effective sample size. Pairs no blocking rule proposed were never scored, so recall is relative to stored candidates.

Labels re-placed by this database's own scores: 202 labeled pairs still stored (6 in a different stratum than when drawn), 4 no longer stored and left out. The labels come from the November sample, so pairs only this database proposes could not be labeled; read these estimates as indicative, not a fresh random sample.

| Run | Precision of rank-1 links at score ≥ 0.9 | Links at threshold | Share same among stored links below threshold | Est. same-entity pairs below threshold |
|---|---|---|---|---|
| org_fcc | 100% (92%–100%; 43 labeled) | 7,907 | 94% (79%–98%; 39 labeled) | ~12,538 |
| org_gleif | 97% (86%–99%; 37 labeled) | 2,575 | 85% (69%–94%; 34 labeled) | ~1,668 |
| person_fcc | 84% (62%–94%; 19 labeled) | 223 | 41% (24%–60%; 30 labeled) | ~24 |

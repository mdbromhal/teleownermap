# Match accuracy

Hand-labeled sample in `ground_truth/match_labels.csv`; 206 of 206 pairs labeled (0 unsure, excluded). Estimates weight each stratum by its share of all stored links; intervals are 95% Wilson intervals on the effective sample size. Pairs no blocking rule proposed were never scored, so recall is relative to stored candidates.

| Run | Precision of rank-1 links at score ≥ 0.9 | Links at threshold | Share same among stored links below threshold | Est. same-entity pairs below threshold |
|---|---|---|---|---|
| org_fcc | 100% (92%–100%; 44 labeled) | 7,182 | 92% (77%–98%; 40 labeled) | ~9,025 |
| org_gleif | 97% (85%–99%; 37 labeled) | 2,563 | 87% (72%–95%; 36 labeled) | ~1,621 |
| person_fcc | 84% (62%–94%; 19 labeled) | 223 | 41% (24%–60%; 30 labeled) | ~24 |

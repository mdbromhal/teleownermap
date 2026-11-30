# Advisor meeting, 2026-11-23: fitting the suggested datasets into the project

Goal of the meeting: decide how much of the advisor's suggestions (FCC Robocall Mitigation Database,
FTC/FCC enforcement actions, NANP Operating Company Numbers, the STIR/SHAKEN paper) go into this
project before the Dec 1 draft / Dec 7 final, and how much becomes future work.

Items marked **(verify)** are my understanding, not yet checked against a source.

## What the STIR/SHAKEN paper (Hamid, Adei & Reaves, IMC '26) gives us

- 7.75M unsolicited calls from two NCSU honeypots (Robocall Observatory, RRaptor), Nov 2021 to Feb
  2026; 1,434 provider names and 1,284 Service Provider Codes (SPCs) seen signing calls.
- **Finding 25 is our problem in their data:** SPCs don't uniquely identify providers. The same
  company appears under several names after mergers ("AT&T Services, Inc.", "ATT", "ATT SHAKEN
  E-E" for SPC 4036), one SPC was reused by unrelated companies over time (SPC 1001), and
  some SPCs are shared by several companies. That's the entity-resolution and corporate-family
  question this prohttps://github.com/ncstate-ece/aros-foram-microscope/issues/17ject's tool answers for FCC licensees.
- **Finding 3 uses the RMD:** 10,798 registered providers, including 2,109 foreign ones from 157
  countries (as of Apr 12, 2026).
- Findings 26–27 and the discussion: identifying abusive callers and the responsible providers is
  unreliable (origids reused, traceback hard). Knowing who owns a provider is a missing piece.
- Their certificate dataset (13,861 certificates) is public:
  https://github.com/wspr-ncsu/STIR_SHAKEN_Certificates. Certificates name the provider's SPC and
  organization, so they map SPC → organization name without any call data.
- Call-level data can't be shared (partner agreements).

## How each dataset could connect to this project

| Dataset | What it adds | Link to our data | Effort before Dec 1 |
|---|---|---|---|
| Robocall Mitigation Database (RMD) | Every voice provider (incl. VoIP, foreign), far beyond our wireless licensees; filers must list principals, affiliates, subsidiaries and parent companies | FRN (filers need one; checked); whether the parent/affiliate lists are in the CSV export or only in uploaded plans is unconfirmed | Pilot ~1–1.5 days |
| FCC/FTC enforcement actions and press releases | Named bad actors: RMD removal orders, cease-and-desist letters, fines | Company names, sometimes FRNs; new case studies / positive controls | Each new case is ~half a day of answer-key work |
| NANP Operating Company Numbers (OCNs) | Stable company IDs for numbering; whether SPCs equal OCNs is unconfirmed **(verify)** | OCN → company name → FRN (by name only; no FRN in NANPA files) | NANPA's Central Office Code Assignment Records (NPA-NXX, OCN, company name) are free and updated daily (checked); the LERG (iconectiv) is paid |
| The S/S paper's provider/SPC list | The providers actually carrying robocalls | SPC → org name (certificates) → FRN → ownership | Needs the lab's provider list; ~2–3 days |

The chain that ties them together: **honeypot call → SPC (certificate) → OCN / company name → FRN
(RMD) → ownership graph (our tool) → anonymity metrics**.

## Three ways to scope it

1. **Light (≈ half a day):** related-work paragraph on the S/S paper and RMD, plus a future-work
   section describing the chain above. No new data.
2. **Medium (≈ 1.5–2 days), my recommendation:** download the RMD, match its providers to our
   database by FRN (and name as a fallback), and report coverage: how many registered voice
   providers have any ownership data in FCC bulk filings, and how many of those resolve to a
   known parent. This turns "ownership of voice providers is opaque" into a measured number for
   the paper's motivation, without new answer keys. Future work as in option 1.
3. **Heavy (≈ 4–5 days):** option 2, plus run the ownership metrics on the honeypot-observed
   providers and add 2–3 enforcement-action cases as new ground truth. Strongest result, but it
   doesn't fit before Dec 1 alongside the planted structures and case reconstruction; it could go
   in the Dec 7 final or a follow-up.

Remaining week-6/7 work this would compete with: case-study reconstruction, planted structures,
results tables and figures, Methods/Results writing.

## Questions to ask

1. What's the goal: widen the tool from wireless licensees to voice/VoIP providers, or use these
   datasets to validate the current analysis? (Decides option 2 vs. 3.)
2. Which OCN source did you mean: NANPA's public code-assignment data, the LERG, or something
   else? Do we have LERG access through the lab?
3. The RMD has a CSV export of all filings and every filer has an FRN (checked). Are the
   principals/affiliates/parent companies in that export, or only in the uploaded plans?
4. Could this project use the lab's provider/SPC list from the honeypots (names and SPCs only, no
   call data)? Is that covered by the data agreements?
5. Timing: should any of this be in the Dec 1 draft, or is the Dec 7 final / future work fine?
6. Enforcement actions: any specific cases (e.g. providers removed from the RMD that came back
   under a new name) that would make good case studies?

## Checked 2026-11-23 (web search)

- RMD: CSV download of all filings from the RMD welcome page; filers need a CORES FRN; filings must
  name principals, affiliates, subsidiaries and parent companies
  (https://www.fcc.gov/files/rmd-instructions). FCC proposals in 2026 would expand ownership
  disclosures (proposed, not final).
- Enforcement: Enforcement Bureau removal orders list removed providers in appendices (e.g. 185
  traceback-linked providers, then 1,200+ in Aug 2025, mostly for deficient filings; removed
  providers can't refile without Bureau consent). Robocall cease-and-desist letters are listed at
  https://www.fcc.gov/robocall-facilitators-must-cease-and-desist (index seen through Apr 2024).
- OCNs: NANPA Central Office Code Assignment Records, free, daily
  (https://nanpa.com/reports/co-code-reports/cocodes_assign).

# Notes: Hamid, Adei & Reaves, "Characterizing the Deployment of the STIR/SHAKEN Telephone Network PKI" (IMC '26)

**Notes for the user (2026-11-30).** Source: `docs/3777912.3839819.pdf`, doi:10.1145/3777912.3839819, pages 323–338 of the IMC '26 proceedings. Page numbers below are the printed ones. Check every quote against the PDF before citing it.

## Summary

- **What it is.** A four-year measurement of STIR/SHAKEN (S/S), the call-signing PKI the FCC required US voice providers to deploy under the 2019 TRACED Act. It covers 7,749,934 calls from two telephone honeypots (Robocall Observatory and RRaptor), November 2021 to February 2026 (p. 326).
- **Method.** A validation pipeline with 43 checkpoints derived from the ATIS and IETF standards, in three layers: PASSporT/SIP consistency, certificate structure, and cryptographic integrity. Two PhD students reviewed it independently (pp. 326–327, Appendix B).
- **Headline results:**
  - S/S adoption is rapid: 91.1% of calls carry a PASSporT by Feb 2026 (Finding 1).
  - Non-compliance is pervasive: 53.7% of calls break at least one requirement (Finding 14), mostly formatting rather than cryptography.
  - The authors' verification disagrees with one provider's for 71.7% of calls (Finding 15).
  - Validation is time-sensitive because providers rotate certificates and the standard doesn't require archiving them, which hurts traceback (Finding 12).
  - S/S "has made virtually no impact on unsolicited call volumes" (p. 324).
- **Code and data.** Pipeline: github.com/wspr-ncsu/STIR_SHAKEN_Validation_Pipeline. Its 13,861 certificates are public at github.com/wspr-ncsu/STIR_SHAKEN_Certificates. Call data is not shared (p. 335).

## Where it touches our project

| Their element | Ours | Overlap |
|---|---|---|
| **Robocall Mitigation Database** (Finding 3, p. 327; snapshot Apr 12, 2026): 10,798 providers registered, 2,109 of them foreign from 157 countries; 65.9% of US providers report full or partial S/S | Our RMD snapshot, 2026-11-23: 11,593 providers, 2,194 foreign (`results/rmd_coverage.md`) | Same source, different use. They read its S/S implementation field; we read FRNs, names and contacts to find **owners**. Our import already keeps `implementation` (`ingest/rmd.py`), so S/S status could be shown next to ownership. Their counts are close to ours, seven months earlier, which is a useful sanity check to cite. |
| **Service Provider Codes don't identify providers uniquely** (Finding 25, p. 332): 1,284 providers by SPC but 1,434 by name. Naming variants ("AT&T Services, Inc.", "ATT", "ATT SHAKEN E-E" for SPC 4036); SPCs move to other entities after mergers; SPC 1001 is reused by four unrelated names; Toly Digital Networks shares five SPCs with other providers | Our identifier problem: one FCC FRN can carry several organizations (Doyon), one company has several FRNs, and name variants need record linkage (Splink) | **The strongest connection.** Telecom identifiers (SPC, FRN, OCN) don't map one-to-one to legal entities, so entity resolution is needed whichever identifier is used. This supports our "never merge; possibly-same links with evidence" design. |
| **Provider identities in certificates.** Certificate subject fields carry the provider's identity and SPC (p. 332). The 13,861 certificates are public | No SPC data yet | A possible new source: certificate subject org name → SPC → our entities through name matching. That would connect the call-signing layer to the company layer. |
| **Number providers and downstream reuse** (Finding 28, p. 333): origids are shared across providers; Bandwidth Inc. appears most often, "as a telephone number-providing organization," with downstream providers reusing values tied to numbers from upstream | NANP OCN import (in progress): number block → OCN → company | Shows that the company a number is assigned to (OCN) isn't necessarily the provider that originates a call. This is a caution for our NANP step: a number block's OCN tells you who holds the numbers, not who placed a call. |
| **Traceback** (Industry Traceback Group [36]; Jäger, CCS '24 [1]): finding the originating provider of an abusive call. They note C attestation and coarse origids hurt traceback (Findings 7, 27) | We map a provider to its owners | **Complementary.** Traceback ends at a provider, which is where our tool starts. A Related Work or Discussion line can say that our tool answers the next question: who owns that provider? |
| **Foreign providers and international calls** (Findings 29–30): 120 originating countries; US providers re-sign foreign calls with A attestation | Foreign RMD providers: only 13 of 2,194 (0.6%) are in our FCC/GLEIF data | Both papers find foreign providers hard to see. Ours quantifies the ownership side. |
| **Limitations** (p. 334): honeypot sampling bias and one provider's verstat | — | No direct overlap. Their "results characterize ... calls reaching our vantage points" framing is a model for wording our negative-control and case-set scope limits. |
| **Ethics appendix** (Appendix A, p. 337): IRB approval, PII in calling numbers, aggregate-only analysis | Our privacy design: hashing, no plain personal addresses | If the paper needs an ethics paragraph, theirs is a compact template. [USER: does your course or venue need one, and was IRB relevant here? Public records, no human subjects contacted.] |

## Draft Related Work paragraph (adapt freely)

> Hamid, Adei and Reaves [X] measure the deployment of STIR/SHAKEN, the call-authentication PKI the FCC required under the TRACED Act, over 7.7 million honeypot calls, and use the FCC's Robocall Mitigation Database to estimate provider adoption. Their work identifies *which provider* signed or carried a call. Ours asks *who owns* that provider. They also find that the S/S Service Provider Code does not identify a provider uniquely: one provider appears under several names, and codes are reused across unrelated entities and after mergers. This is the same identifier problem we find with FCC Registration Numbers, and it motivates resolving telecom identifiers to legal entities with explicit, evidence-backed links rather than treating any one identifier as an entity.

(Short version, if space is tight: drop the second sentence about SPCs.)

## Ideas it suggests for our remaining work (options, not decisions)

1. **Show S/S implementation status next to ownership** for RMD providers. The column is already ingested, so this is cheap. A table could cross ownership visibility with S/S status, e.g. "providers with no documented owner that report no S/S."
2. **Add SPCs as an identifier** from their public certificate set (subject organization + SPC). The SPC would get "possibly same" links to our entities by name. This needs a new ingest and is post-deadline material.
3. **Caution for the NANP step:** state in the NANP coverage report that an OCN identifies the number holder, not necessarily the calling provider (their Finding 28).
4. **Discussion framing:** traceback (ITG, Jäger) finds the provider, and our tool maps that provider to its owners.
5. **Citation details:** they cite the RMD portal as [29] (fccprod.servicenowservices.com/rmd). Use the same URL form so both papers cite the RMD the same way.

## Things to check

- Is this paper one of the advisor's group's? All three authors are at NC State, and the advisor suggested it. If so, cite it carefully and consider asking the advisor about the SPC data.
- Their RMD date is Apr 12, 2026 and ours is Nov 23, 2026. Cite both dates if you compare counts.

# Notes: Related Work: Hamid, Adei & Reaves, STIR/SHAKEN deployment (IMC '26)

Bullet notes (2026-12-04). Source: `docs/3777912.3839819.pdf`, doi:10.1145/3777912.3839819, IMC '26 pp. 323–338; page numbers are the printed ones. Check every quote against the PDF before citing. Earlier version with a draft paragraph and a comparison table: git history.

## The paper

- Authors: Hamim Hamid, David Adei, Bradley Reaves (NC State). Code and certificates are under GitHub org `wspr-ncsu`.
- Four-year measurement of STIR/SHAKEN (S/S), the call-signing PKI required under the 2019 TRACED Act.
- 7,749,934 calls from two telephone honeypots, Nov 2021 – Feb 2026 (p. 326).
- Validation pipeline: 43 checkpoints from ATIS/IETF standards, in three layers: PASSporT/SIP consistency, certificate structure, cryptographic integrity (pp. 326–327, App. B).
- 91.1% of calls carry a PASSporT by Feb 2026 (Finding 1).
- 53.7% of calls break ≥1 requirement, mostly formatting (Finding 14).
- Their verification disagrees with one provider's for 71.7% of calls (Finding 15).
- Certificates rotate and aren't archived, which hurts traceback (Finding 12).
- S/S "has made virtually no impact on unsolicited call volumes" (p. 324).
- 13,861 certificates public; call data not shared (p. 335).

## Connections to our work

**RMD (same source, different use)**
- They read the RMD's S/S field: 10,798 providers, 2,109 foreign from 157 countries, as of 2026-04-12 (Finding 3, p. 327).
- We read its FRNs, names and contacts to find owners: 11,593 providers, 2,194 foreign, as of 2026-11-23.
- Counts agree, seven months apart. Give both dates if comparing.
- They cite the RMD portal as fccprod.servicenowservices.com/rmd [29]. Use the same form.

**Identifiers ≠ entities (strongest link)**
- SPCs don't identify providers uniquely: 1,284 providers by SPC vs 1,434 by name (Finding 25, p. 332).
- One provider, several names: "AT&T Services, Inc.", "ATT", "ATT SHAKEN E-E" (SPC 4036).
- SPCs move after mergers; SPC 1001 is used by four unrelated names.
- Ours: one FRN can carry several organizations (Doyon); one company has several FRNs.
- Shared conclusion: telecom identifiers (SPC, FRN, OCN) need entity resolution → our "never merge; evidence-backed possibly-same links".

**Traceback → ownership (complementary)**
- Traceback (Industry Traceback Group; Jäger, CCS '24) ends at a provider (their Findings 7, 27).
- Our tool starts there and asks who owns that provider.

**Numbers vs callers**
- Origids are shared across providers; Bandwidth Inc. is a frequent number provider whose numbers downstream providers reuse (Finding 28, p. 333).
- So a number block's OCN (our NANP step) shows who holds the numbers, not who placed a call.

**Foreign providers**
- They: 120 originating countries; US providers re-sign foreign calls with A attestation (Findings 29–30).
- We: 13 of 2,194 foreign RMD providers (0.6%) appear in our FCC/GLEIF data.

**Scope and ethics wording**
- Their limitations frame results as "calls reaching our vantage points" (p. 334), a model for scoping our case set and negative controls.
- Their Appendix A (p. 337) was the template for our Ethics notes.

## Ideas (options, not decisions; all after the deadline unless you say otherwise)

- Show RMD S/S status next to ownership; `ingest/rmd.py` already keeps the `implementation` column.
- Add SPCs as an identifier from their public certificates (subject organization + SPC → name matching).
- After Dec 7: the author may email the authors about the certificate (SPC) data.

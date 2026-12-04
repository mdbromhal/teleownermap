# Notes: Ethics and data handling

Bullet notes to write from (2026-12-03). Model: STIR/SHAKEN paper's Appendix A (`docs/related_work_stir_shaken.md`). Sourced paragraph version: git commit 524d3f9. No IRB statement (decided 2026-12-03).

**Data and contact**
- Public records only: FCC license/ownership/transfer filings, RMD, NANPA assignments, GLEIF.
- No one contacted; no interaction with the people or companies studied.

**Protecting private individuals**
- Filings name officers, directors, small owners and filing contacts; a name plus a location can be enough to find someone.
- A person's street address, city, ZIP, phone, fax, email and an individual licensee's transmitter sites are stored only as keyed hashes (HMAC-SHA256), with a random per-installation key kept outside the DB.
- The tool can say two parties share an address without showing it.
- Race, ethnicity and sex fields are never stored, not even hashed.
- Exhibit text (may hold unhashable addresses) is left out of exports by default.
- Every address attached to a person is treated as possibly residential.
- Search shows people only with state, country and filing roles.

**Collection**
- Bulk downloads use an honest client label; any server refusal stops the download.
- Per-company lookups on outside services are avoided (they leave a trail).
- Every file is kept unchanged with its URL and SHA-256, so results can be checked against the exact data.

**Evidence, not conclusions**
- Each ownership link carries its source, legal status (stated / alleged / found / admitted / settled) and uncertainty range.
- Matches are shown as "possible match, unverified", never merged.
- "Shares contact details" = evidence of a relationship, never of ownership.

**Dual use** (keep the judgment, decided 2026-12-03)
- The method is public, so the people it studies can learn from it.
- Judgment: transparency outweighs this, because the records are already public and the aim is accountability for hidden control of critical infrastructure.

**Ground-truth cases** (name both outcomes, decided 2026-12-03)
- Taken from court opinions, regulatory orders and company filings.
- Allegations are labeled as allegations (e.g. FCA hops that restate a relator's complaint).
- Cases that ended without a finding are marked: the Swedish criminal trial ended in acquittal (secondary source); the King Street FCA case was dismissed on 2023-03-22 under the public-disclosure bar, never adjudicated.

# Assumptions and limitations

**Draft.** Built from `docs/decisions.md` and `docs/methodology.md`. Every modeling choice that can change a result is listed here, so you can judge the evidence yourself. Items marked **(open)** are still pending or due to be revisited.

Each item gives the assumption, **why** it was made, and its **effect** on results.

This tool presents evidence; it does not draw conclusions. Its method is public, so the people it studies can use it too.

## 1. Data sources and snapshots

- **Only US FCC data (ULS bulk files and the Robocall Mitigation Database) and GLEIF are loaded so far.** No state registries, OpenCorporates or ICIJ data.
  Why: FCC licensees are where investigations start, and GLEIF has clean, free parent-company data.
  Effect: ownership that appears only in other registries is missing. Incorporation dates and officer changes aren't available for timing.
- **The RMD is loaded from its CSV export only.** Filings attach to the entity with the same FRN; providers' self-listed other FRNs become "self-reported same company" evidence, never merges.
  Why: the export is the bulk form FCC offers; parent and affiliate fields appear only on each filing's web page.
  Effect: the RMD names no owners here. In the main database RMD names are not in the entity matching; they were matched separately in a staging file with the saved models (0.9 threshold, all links unverified); a hand-labeled sample of 30 links at ≥ 0.9 gave 26/30 = 87% precision (95% CI 70–95%, `results/rmd_matching.md`). The paper's version (merge variant B, a database copy) retrains all matching with the RMD names included (`results/merged_b/`).
- **NANP central office code assignments (OCNs) are imported into a separate staging file, not the main database** (until after 2026-12-07); the merge variants load them into database copies, and the paper's version (B) uses one. OCN names are linked to FCC, RMD and GLEIF names by exact cleaned name and a NANP-only Splink run, all labeled unverified.
  Why: the main database is read-only during the final week, and NANP rows carry only a name.
  Effect: in the main database no other result uses NANP; in variants A and B only the data table and the match counts change (`results/merged_vs_current.md`); exact-name links measured 30/30 = 100% precision on a hand-labeled sample of 30 linked OCNs (95% CI 89–100%, one labeler, `results/nanp_coverage.md`); Splink name-only candidates are not measured.
- **FCC data covers four license services: market-based, cellular, paging and coast.** Microwave, amateur, GMRS, ship, aircraft and private land mobile are skipped.
  Why: these four cover every development case and the carrier negative controls, and the rest add bulk and personal data with little ownership value.
  Effect: licensees that hold only skipped services aren't in the data.
- **Exception: every transfer and assignment of control in `a_aatc.zip` is loaded, whatever the service.**
  Why: a transfer of control concerns the companies, and filtering by service could drop the transfer that shows who took over a carrier.
  Effect: transfer history is complete for 1987–2026, even for companies outside the four services.
- **Only ULS record types for licensee, dates, transfers, markets, sites and license history are loaded** (HD, EN, AD, MK, LO, HS, plus TA from `a_aatc.zip`). Frequencies, antennas and other technical tables are skipped.
  Why: they don't describe ownership.
  Effect: technical overlaps between licensees can't be used as evidence.
- **Every download is kept unchanged as a dated snapshot**, labeled with the publisher's date, with its URL and SHA-256 fingerprint.
  Why: FCC overwrites its weekly files, and evidence must be checkable against the exact data version.
  Effect: results can be reproduced from the named snapshot set. The original files hold whatever FCC published, including personal details (see section 2).
- **Downloads use bulk files, not per-company lookups, and identify the tool honestly as "teleownermap".** Any refusal (HTTP 403/429) stops the download; the tool never pretends to be a browser.
  Why: looking up one target on an outside service leaves a trail, and disguising the tool would be dishonest.
  Effect: if a server refuses, data stops at the last good snapshot. FCC refuses Python's downloads, so FCC files are fetched with curl.
- **All of GLEIF is staged, but GLEIF companies become entities only if they are connected to an FCC entity** (a possible match plus its full parent chain).
  Why: filtering by country would drop the foreign parents we're looking for, and unconnected companies can't affect any licensee.
  Effect: a GLEIF company appears in results only if matching connects it to an FCC record.
- **Only a subset of GLEIF's 338 columns is kept** (identifiers, names, addresses, jurisdiction, category, legal form, statuses, key dates, successor LEIs, events). **(open)** — due to be revisited.
  Effect: other GLEIF fields can't be used as evidence.
- **Each case is analyzed at one snapshot date** (its key event), using only links valid on that date. Some snapshot dates are approximate.
  Why: change over time is left for future work.
  Effect: earlier or later structures don't show in that case's results.

## 2. Privacy and hashing

- **Sensitive personal details are stored only as keyed hashes (HMAC-SHA256), never as plain values.** This covers a person's street, address line 2, city and ZIP; individual licensees' phone, fax, email and transmitter sites. State and country are shown.
  Why: the tool shouldn't hand anyone a path to a person. A name plus a city can locate someone.
  Effect: the tool can say "same address as X" and link to the public source record, but never shows the value.
- **Every address attached to a person in FCC filings is treated as possibly residential.**
  Why: the data doesn't say which addresses are homes, and guessing could expose one.
  Effect: some business addresses of people are hidden too.
- **Company addresses are shown normally but also hashed**, so "same address" can link a person to a company.
- **Addresses are standardized locally before hashing** (uppercase, no punctuation, USPS street-suffix abbreviations, 5-digit ZIP, street and line 2 joined, ISO country and region codes; a blank FCC country is read as US). Hashes are made at three levels: full address, ZIP, city.
  Why: hashes only match exactly, and no address goes to an outside service.
  Effect: small spelling differences that standardizing misses mean some true "same address" matches are missed.
- **Each installation gets its own random key**, stored outside the database and data folder.
  Why: a copied database or the public code alone can't reverse the hashes.
  Effect: the person who runs an installation can still guess-and-check hashes (brute force). Losing the key means rebuilding the database.
- **Race, ethnicity and sex fields in FCC records are never stored, not even hashed.**
  Why: no use for ownership analysis, and highly sensitive.
- **Imported exhibit text is shown in full but left out of exports by default.**
  Why: free text can contain home addresses that can't be hashed field by field.
- **Law firms, filing contacts and certifiers keep their phone and email visible.**
  Why: these are published professional contact details.

## 3. Ownership graph and metrics

### Equity vs control

- **Equity and control are separate graphs.** Owner probabilities come from equity only (an absorbing Markov chain over share × link confidence). Control is analyzed as plain reachability (who, how many hops), with no probabilities.
  Why: control links have no weights, and inventing one would be a hidden choice.
  Effect: a controller with no shares doesn't change owner probabilities, but is reported separately.
- **Control without equity counts as a real connection** (e.g. a board seat at 0%) and is marked on the equity graph.
  Why: untracked money or influence may exist.
- **Control links are looked for anywhere along the licensee's ownership chain**, not just on the licensee.
  Effect: a party controlling a parent higher up (e.g. SASAC in case P7) is reported.
- **A controller isn't flagged "control without equity" if its own owners hold equity in the chain** (nominee arrangements don't count).
  Why: otherwise ordinary general partners owned by the limited partner would be false alarms.
- **Directors, officers, key management and management contracts are control links**, kept with the exact title as written.
- **Registered agents, law firms, filing contacts and certifiers are not control.** They are evidence only, weighted by how many companies share them.
  Why: they serve many unrelated companies, but can also front for hidden owners.

### Shares and ranges

- **Reported ranges stay ranges** (e.g. 25–50%), and an unstated share is 0–100%.
  Why: no precision is invented.
  Effect: results are reported as ranges, with true lower and upper bounds searched over all share values (entropy can peak mid-range). An optional midpoint mode is clearly labeled.
- **When sources disagree, the value becomes a range spanning all of them, each with its source.**
  Effect: a single bad source widens the range; users can spot and exclude it.
- **When sources disagree on a link's confidence, the highest is used** and the disagreement is recorded.
  Effect: one documented source makes a link documented.
- **If owners' shares add up to more than 100%, they are scaled down proportionally and the company is flagged.**
- **The unconfident part of an inferred link (share × (1 − confidence)) goes to "unknown owner."**
  Effect: doubt about a link shows up as unaccounted ownership.

### Unknown owner

- **Each company's unaccounted share goes to its own "unknown owner"**; for publicly traded companies it is labeled "public shareholders."
  Why: dispersed public ownership isn't concealment. Every publicly-traded flag in the case graphs (P4, P6–P9) is sourced and was checked by the user against its filing (`ground_truth/publicly_traded_check.csv`).
- **Each unknown owner counts as a separate endpoint in entropy**, and entropy over known owners only is also reported.
  Why: several unknowns might be the same hidden party.
- **A licensee with no ownership filing is shown as "no ownership filing found,"** not as unaccounted ownership.
  Why: a missing filing isn't evidence of concealment.
- **Parties a source doesn't classify (e.g. "Government Official A") are treated as final owners**, like people.
  Exception: when the licensee being analyzed is itself unclassified, its owners are walked as for a company; with no recorded owners it shows "no ownership filing found" (100% unknown).
  Why: otherwise the licensee was shown owning 100% of itself (CenturyTel of Postville, Frontier Communications of Indiana), a tool artifact; typing it by its name would be a guess.

### Nominees

- **A "nominee for" link passes ownership and control through to the hidden party**, with any unconfident remainder staying with the nominee.
  Why: otherwise the analysis would stop at the proxy and the concealment would succeed.

### FCC Form 602 specifics

- **Form 602's percentage is treated as equity**, because the form's instructions call it "the ownership percentage."
- **Only direct Form 602 holders enter the equity math.** Indirect holders are shown as "named upstream parties," with the reported share as an upper bound.
  Why: FCC rules report any stake over 50% (or controlling) as 100% and list each level of one stake separately, so adding them would inflate and double-count.
  Effect: upper layers often come only from exhibits (see section 6).
  Exception: a separate, labeled third view ("with named upstream parties") counts indirect holders and F/H holdings as modeled links of 0 up to their stated share. The documented view is unchanged.
- **In the named-upstream view, a repeated stake is counted once:** a named link Y → C is dropped when Y already reaches C through another owner of C and those routes can carry at least Y's stated share; otherwise it is kept with a note.
  Why: Form 602 lists one stake again at every level of a chain, so adding every level double-counts; keeping the link when other routes carry less means no party falls below what its filing states.
  Effect: on the 88 negative-control FRNs, 9,741 named links are dropped and 112 kept; shares in this view are still upper bounds. A per-party cap at the stated share (rule B) was measured and dropped because it changed no alarm.
- **Other FCC-regulated businesses a filer holds (F/H records) are treated like indirect holders**: shown with an upper-bound share, kept out of the equity math, but used to connect licensees that share owners.
- **Current filings win over proposed ones.** Form 602 filing type C is a Current Filing and P a Proposed Filing (Main Form, May 2014, p. 1). A filer with any C filing is described by its C filings only; a filer with only P filings keeps them, every link labeled "proposed (deal may not have closed)", and the negative-control report marks them. C and P are never mixed for one filer. Whether each proposed deal closed (transfers file `a_aatc`) is not checked. A date-aware version (only filings made by the snapshot) was measured and dropped: the bulk file holds almost only each filer's newest filing, so it changed nothing in 2026 and removed nearly all evidence at past case dates (see section 6).
  Effect (2026-10-25 snapshot): 178 filers have both kinds, so 4,897 links from their P filings are left out; 627 filers have only P filings, so 13,975 links are kept as proposed.
- **A direct holder's 0.00% is read as unstated (0–100%)**, noted "reported 0.00," because a direct interest of zero is most likely a blank field.
- **Person vs company comes from which name field the filer used.** FCC's `type_entity` code is kept as written; code "b" is treated as government (checked against one ULS filing). Other codes stay raw labels until checked. **(open)**
- **When one FRN is typed differently across records, the FRN holder's own filing decides**, and the conflict is flagged.
- **Across sources, the first source loaded sets an FRN's type** (license files first, Form 602 last). **(open)** — cross-source type conflicts were due to be revisited with entity matching.
- **ULS "Owner" rows are kept as records only**, because on every license that has one they repeat the licensee's name.
- **ULS entities are typed from FCC's Applicant Type Code** (Individual → person; Governmental/Tribal → government; corporations, partnerships, LLCs, trusts and similar → company; Other or blank → unclassified).
- **Licensees' own answers on foreign ownership, revocations and convictions are shown as evidence**, outside the metrics.

### GLEIF specifics

- **"Consolidated by" links are control links; an equity link is added only when GLEIF gives a percentage.**
  Why: consolidation means accounting control, not a stated ownership share.
- **GLEIF's consolidation percentage is used as the equity share**, labeled "GLEIF consolidation percentage; GLEIF doesn't define it as equity."
  Why: in group accounts it is normally the parent's ownership interest, but GLEIF's schema doesn't call it equity.
- **"Ultimately consolidated by" is a cross-check only**, because it skips middle layers and would double-count.
- **"Fund-managed by" counts as control; sub-fund, feeder and branch links are shown but kept out of the metrics.**
- **GLEIF reporting exceptions** (e.g. "natural persons," "non-public") **are shown word for word beside the unaccounted share** but never change the metrics.
- **Links from lapsed LEIs are kept**, labeled "LEI lapsed; data last updated <date>."
- **GLEIF categories map to entity types**: general → company; fund → company (fund); branch → company (branch); sole proprietor → person; government entities and international organizations → government.

### Legal status labels

- **Each link carries a legal-status label: stated, alleged, found, admitted or settled finding.** It's a filter, not a confidence number.
  Why: no probability is invented for an allegation. "Admitted" covers e.g. a DOJ statement of facts the company admitted; "settled finding" covers e.g. SEC findings neither admitted nor denied.
- **Subjective red flags (politically exposed persons, secrecy jurisdictions) are kept out of owner probabilities** for a separate overlay later.

## 4. Timing evidence

- **Timing is evidence only.** It never changes match scores or ownership metrics.
  Why: its comparison groups are confounded, and no evaluation test measures whether it helps.
- **"Close in time" is scored as a percentile within a comparison group the user chooses** (e.g. same auction or radio service).
  Why: closeness means nothing without knowing what's normal.
- **Two entities' timing is measured by their closest pair of events.**
  Why: one coincidence is what makes two filings look coordinated.
- **Comparison pairs that tie the observed gap count as "as close."**
  Effect: percentiles never overstate how unusual a gap is.
- **Comparison groups of more than 200,000 pairs are randomly sampled with a fixed seed.**
  Effect: large groups stay fast and results stay reproducible, at the cost of a little sampling noise.
- **Groups with fewer than 30 entities are flagged as small** (a rule of thumb). Both counts are shown (e.g. "9 bidders, 35 pairs").
  Why: pairs grow much faster than entities and aren't independent.
- **Comparison groups may themselves contain shell companies.**
  Effect: a percentile is not a comparison against a clean population.
- **Timing is shown mainly for pairs already linked by other evidence;** unlinked pairs are optional and labeled "possibly close by chance."
  Why: comparing every pair guarantees chance hits.
- **Only event types in FCC and GLEIF data are used** (license and application dates, transfers, Form 602/175 filings, LEI registration and GLEIF entity creation). FCC doesn't publish FRN registration dates, so they're not used.

## 5. Entity matching

- **Records are never merged.** Similar records are tied by a "possibly same" link with its evidence.
  Why: the user decides whether they're the same.
- **Records sharing one FCC FRN or one GLEIF LEI are one entity**, with conflicting details flagged and the record splittable. A company's different FRNs are linked only by evidence-backed "possibly same" links.
  Why: same-registry IDs are reliable, and one FRN can appear on over a thousand rows.
- **What is matched:** FRN companies, government bodies and unclassified parties with each other and with GLEIF, and FRN people with each other.
  Why: this fits an 8 GB laptop and covers the development cases.
  Effect: parties that appear only as contacts or certifiers (no FRN) get no match link (see section 6).
- **Names are compared after romanizing (anyascii), uppercasing and removing punctuation**, using every name a record lists (legal, other, transliterated). The legal form (Inc, LLC…) is compared separately.
  Effect: "X Inc" vs "X LLC" counts as weak evidence against. Common names are down-weighted by Splink's name-frequency adjustment. Transliterated and common names may still over- or under-match.
- **The name comparison's m-probabilities are set by hand**: among records of the same entity, 85% have identical names, 7% Jaro-Winkler ≥ 0.95, 5% ≥ 0.88, 3% otherwise. Everything else is learned from the data (u from seeded random pairs, m by EM). The hand labels are never used for training.
  Why: left to itself, the model learned "shares an office" instead of "same entity."
  Effect: name similarity drives matching. If evaluation shows poor precision, these values would be learned from separate training labels instead.
- **The prior (chance two random records match) is estimated from near-certain rules** (same name, same legal form and a shared address or ZIP), **assuming those rules find 60% of true matches.**
  Why: Splink's default prior is far too high for FCC × GLEIF. The 0.6 is a stated guess, not a measurement.
  Effect: a different guess shifts every match probability up or down.
- **Only some pairs are scored (blocking):** same normalized name; same first word and Jaro-Winkler ≥ 0.88; shared ZIP hash and same first word; and, within FCC, a shared phone or email hash.
  Why: comparing every pair is infeasible.
  Effect: renamed companies with a different first word and different address are never scored. Measured recall only counts pairs that were scored.
- **A candidate counts as "possibly same" only if names are at least fairly similar** (Jaro-Winkler ≥ 0.88).
- **An entity pair is scored by its best-scoring name pair**, and the two names are shown.
  Why: transliterated or trading names are often the only ones that match (e.g. NTT DOCOMO).
  Effect: entities with many names get more chances to match.
- **Shared address, phone or email is counted once** (most specific wins). Entities that share contact details are recorded as "shares contact details," with how many entities share it, and are never pooled.
  Why: affiliates run from one office share all three; counting them separately made DISH and Northstar Wireless look like one company.
- **An FRN whose names aren't similar to each other is flagged** "carries unrelated names (renamed, or one FRN used for several organizations)," but stays one entity.
  Why: FCC's own records put several organizations under one FRN.
  Effect: the flag shows on its matches as a zero-weight evidence row.
- **"Possible match, unverified":** in the "including unverified top matches" view, an entity's top candidate with Splink probability ≥ 0.9 counts as the same entity at full weight.
  Why: 0.9 is a convention fixed before labeling, not a calibrated 90%, and isn't tuned on the evaluation labels.
  Effect: matched records are treated as one node with their owner statements pooled (disagreements become ranges); nothing is merged in the database. A toggle hides this view.
- **A closed ownership loop in the unverified view is reported, not resolved.** If unverified matches pool a company with its own owner so that ownership only circles, that view shows "closed ownership loop" with the matches involved and no ownership metrics; a loop in the documented or named-upstream view still stops the run.
  Why: the loop is a wrong merge (e.g. variant B pools Shenandoah Cable Television with its parent), and guessing an owner would hide it.
  Effect: one negative-control FRN in variant B has no unverified-view metrics; no paper number uses that view.
- **Variant B's match precision reuses the November labels**, each pair placed by B's own score (202 of 206 still stored).
  Why: no time to label a new sample from B's candidates.
  Effect: B's precision is indicative; pairs only B proposes were never labeled.
- **Up to 5 GLEIF candidates per FCC entity with match weight above 0 are shown**, each with its parent chain.
- **Scores are ranked and explained, not headlined as percentages.** Each score breaks down into what each piece of evidence adds or subtracts, including evidence against.
- **Evaluation labels:** about 200 pairs, hand-labeled with scores hidden (roughly ±7% precision). A pair is "same" only if both records are the **same legal entity** (another FRN, a rename, a typo, a re-registration); parent/subsidiary, sister and affiliated companies are "different."
  Why: a match makes two records one node, which would hide a parent → subsidiary hop.
  Effect: related companies appear as "shares contact details" evidence instead of as matches.

## 5b. Planted-structure test

- **Plants sit on their own synthetic licensees** in a marked copy of the database, not above real licensees.
  Why: each plant's expected outcome is then known exactly, and plants can't change real results or each other.
  Effect: the test checks that the walk, the nominee rule, the named-upstream view and match handling work as designed; it doesn't measure how often real data hides owners this way.
- **A hidden owner counts as found when its share, or the share of its own "unknown owner" or "public shareholders" endpoint, is above zero** in a view.
  Why: a company with no recorded owners passes its share on to its unknown owner, so the walk reaching it is what matters.
- **Expected outcomes are fixed by design, before running:** documented shell chains and stated nominees in every view; named-only gaps only in the named-upstream view; foreign parents behind an unverified match only in the unverified view, behind a confirmed match in every view, and behind a below-threshold match in none.
- **Nominee plants come in three kinds:** 5 stated ("alleged") nominee links, expected found as owner in every view; 3 with no statement where the listed holder and the hidden owner share an address or a contact person's email (hashed exactly as real records, with the installation key), expected not found as owner but reported as "shares contact details" evidence; 2 fully secret, expected missed with no evidence.
  Why: shared contact details are evidence of a relationship, never of ownership, so the tool should surface the clue without inventing an owner; the secret ones show the limit.

## 5c. Negative-control evaluation

- **The negative controls are 88 user-verified FRNs of 13 legitimate carriers**, each scored against its carrier's top parent at the 2026-10-25 snapshot. Inactive FRNs are included.
  Why: a tool that hunts hidden owners should still find the known parent of an ordinary carrier and not flag strangers.
- **Where a unit was sold before the snapshot, the FRN is scored against its owner at the snapshot**, with the original answer kept in a notes column (control 7, Frontier: Verizon for ten FRNs, BCE for one).
  Why: the answer key was written before those sales closed; scoring against an old owner would count the tool's correct answer as a miss.
- **An alarm is an owner outside the expected parent whose share range's upper end exceeds 10%** (FCC's Form 602 disclosure threshold) and whose name doesn't contain the parent's.
- **Every alarming owner is labeled under six rules set by the user; AI drafted each label with a cited source and quote, and the user checked every one.**
  - Correct alarms: *actual owner* (the answer key was wrong or out of date, including fund principals named as their fund's controllers), *family* (in the parent's SEC Exhibit 21 or shown merged into it), *known holder* (named as a major holder in the parent's proxy or 10-K, or owning part of one, one level up).
  - False alarms: *stale filing* (ownership from before the parent bought the company: a filing made before the purchase, a later filing still describing the earlier stake, or a stake held through a company the parent later bought), *tool data error*, *unexplained outsider*, *unresolved* (no rule clearly fits; counted as false).
  - *Wrong FRN*: an FRN shown to belong to another company is removed from the list and reported (2 removed).
  Why: rules fixed before labeling keep the labels consistent and checkable.
- **The false-alarm rate is per FRN, out of all 88:** an FRN counts as a false alarm if any alarming owner is wrong, even if it also has a correct alarm (how many is reported).
  Why: it shares the parent-recovery rate's denominator, and a user looking at that FRN still sees a wrong owner flagged.
- **Two rates are reported: as a user sees it (stale filings included) and without stale filings**, with a breakdown by cause.
  Why: a user would really be told a wrong current owner, and leaving the category out would look like excluding inconvenient cases; stale public records are themselves a finding.

## 6. Known limitations

- **FCC's bulk ownership file (`owner.zip`) has only each filer's current filing** (15,927 Form 602 filings for 15,749 filers). Past Form 602 ownership reports aren't available from it.
- **Results at past dates use present-day filings.** A case analyzed at, say, 2005 is walked with the filings in the 2026 bulk file; real history would need archived weekly bulk files or per-filing pages (after the deadline).
- **Upper ownership layers are often only in exhibit PDFs**, which the bulk file lists but doesn't include. FCC blocks automated downloads, so the user downloads exhibits in a browser and imports them. Exhibit text is searchable evidence only, never turned into ownership links. Exhibits not yet read are flagged.
- **No OCR.** Exhibit text is read from the PDF's text layer; scanned pages with no text are counted and flagged, not read.
- **Parties that appear only as contacts or certifiers get no match link.**
- **Some filings list directors and subsidiaries under the filer's own FRN**, and since records sharing an FRN are one entity, those people and companies are folded into the filer (e.g. Doyon, Limited's FRN carries about 50 names and is typed "person"). This weakens person matching and can hide ownership layers; the "unrelated names" flag marks such FRNs but can't tell them from renamed companies. To be fixed after the deadline. **(open)**
- **The 0.9 unverified-match threshold is conservative:** in evaluation, most stored company candidates below it were still the same entity, so the "including unverified matches" view captures under half of the FCC duplicates; the rest remain visible as "possibly same" candidates.
- **Blocking misses renamed companies** whose first word and address both changed.
- **Entities with many names have more chances to match.**
- **Transliterated and common names carry residual matching bias.**
- **Address hashes match exactly**, so small address differences cause missed links.
- **Skipped FCC services** (microwave, amateur, GMRS, ship, aircraft, private land mobile) aren't covered.
- **No incorporation dates, officer changes or FRN registration dates**, so timing evidence is limited.
- **Each case is analyzed at one date**; change over time isn't analyzed.
- **Hashes can be brute-forced by an installation's administrator.**
- **The method is public and can be used by adversaries too.**
- **The 8 GB RAM / ~20 GB disk target is still to be confirmed after a full load.** **(open)**
- **Some modeling choices are still tentative:** modeling name and owner changes under one ID with dated attributes, and treating GLEIF duplicate/successor LEIs as documented links rather than merges. **(open)**

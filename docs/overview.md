# teleownermap

<!-- DRAFT written by Claude from the paper; check and edit. The dashboard's Present view shows this file. -->

Who really owns a telecom network is often hidden behind shell companies, nominees and offshore holding chains. In Azerbaijan, for example, the president's daughters secretly held 72% of the 3G monopoly Azerfon. In the U.S., ownership is spread across FCC ULS licenses, Form 602 disclosures and state filings, and these share no common entity identifiers.

**teleownermap** is an open-source Python tool that treats ownership like an anonymity network. The FCC licensee is the *exit node*, shell companies are *relays*, and the ultimate owner is the *entry node*. It links FCC and GLEIF records, traces ownership backwards from each licensee, and uses Tor-style anonymity metrics to measure how well the real owner is hidden: owner probabilities, Shannon entropy, anonymity set size and hop counts.

The design principle is to **present the evidence, not a conclusion**. Every link carries its source, ownership ranges are never collapsed to a single number, and possible matches stay labeled as unverified. That way the journalists and investigators using it judge the evidence themselves.

Paper draft: [PDF](<docs/Mapping_Telecom_Ownership_Using_Tor_Anonymity_Analysis_Techniques NO AUTHOR.pdf>) · Slides: [PDF](<docs/774 project.pdf>)

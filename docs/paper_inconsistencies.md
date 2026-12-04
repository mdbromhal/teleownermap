# Slide and paper inconsistencies to fix

Found 2026-12-04 by searching each page of the PDFs; page numbers are PDF pages.
- **Paper (Nov 11):** `Mapping_Telecom_Ownership_Using_Tor_Anonymity_Analysis_Techniques.pdf`, 8 pages.
- **Paper (Oct 11):** `docs/Mapping_Telecom_Ownership_Using_Tor_Anonymity_Analysis_Techniques NO AUTHOR.pdf`, 4 pages. Same text as the Nov version for every item below.
- **Slides:** `docs/774 project.pdf`, 18 pages.

| # | Where | Says | Should be | Source |
|---|---|---|---|---|
| 1 | Paper p. 1 (col. 1, U.S. Cellular paragraph) | "roughly $133 million in bidding credits [8]" | **~$113 million** (slides p. 9 already say $113M) | D.C. Cir. No. 23-7041 (Sept. 26, 2025): "nearly $113 million in bid credits"; D.D.C. ECF 170 p. 5: $451,072,000 bid − $338,304,000 paid = $112,768,000 (`ground_truth/cases.md` line 40) |
| 2 | Slides p. 9, title | "U.S. ex rel. **O'Conner** v. U.S. Cellular (2025)" | **O'Connor** (the slide's own body text, its sources line and the paper all say O'Connor) | case caption |
| 3 | Slides p. 5, "Key Threat Actors" | "The **Afron** and China Telecom investigations" | **Azerfon** (as on slides p. 2 and in the paper) | — |
| 4 | Paper p. 2 (col. 1, ~line 17) | "Dingledine **et. al.** found …" | "et al." (no period after "et") | — |
| 5 | Same sentence, paper p. 2 | "Also in 2004, **Dingledine et al.** found … location diversity in Mixmaster and Tor … [17]" | **"Feamster and Dingledine [17]"**: ref [17] is N. Feamster and R. Dingledine, "Location diversity in anonymity networks," WPES 2004. Feamster is first author, and with two authors "et al." doesn't apply | paper p. 4, ref [17] |

Also worth a look:
- Paper p. 1, "addressed in 2025": ref [8] points to a U.S. Chamber of Commerce web page. Consider citing the D.C. Circuit opinion itself (No. 23-7041, decided Sept. 26, 2025) (`cases.md` line 40).
- The title and framing of both papers and slide p. 1 are still the Tor/mixnet analogy. That analogy was removed from the repo on 2026-11-23. The repo left renaming the paper, the repo folder and the GitHub repo to you.

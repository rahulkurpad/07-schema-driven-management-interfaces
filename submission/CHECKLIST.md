# IEEE Access pre-submission items

The evidence and status of every item is recomputed by `scripts/check_readiness.py` and recorded in `READINESS_CHECKLIST.md` (the owner's 20-row checklist). This file lists the IEEE Access items behind rows 18 and 19 of that checklist and who completes each. Venue facts and their sources are in `VENUE_PLAN.md` and, read live, in `results/venue_check.json`.

| Item | Who | Where checked |
| --- | --- | --- |
| Required IEEE Access LaTeX template (`ACCESS_latex_template_20260513`, zip SHA-256 pinned) with a matching PDF | package | `scripts/package_submission.py`, `source/BUILD.txt`; row 18 |
| No template sample metadata (sample DOI, dates, volume) | package | `paper/paper_access.tex`, `scripts/scan_terms.py`; row 18 |
| Files under 40 MB; abstract 150 to 250 words; 3 to 10 keywords; under 20 pages recommended | package | row 19 |
| Abbreviations defined at first use in the text | package | Introduction and Background |
| Biography for every author below the references | package (minimal), author may extend | `paper/paper_access.tex` |
| AI disclosure in the Acknowledgment, system identified and cited, sections and level stated | package; author confirms | `paper/back.tex`, `DECLARATIONS.md`; row 14 |
| Supplementary material and replication package | package; author uploads | `supplement.pdf`; `DECLARATIONS.md` gives the archive command |
| Cover letter originality and no-concurrent-submission sentence | author | `cover_letter.md`; row 19 |
| Funding statement and competing interests | author | `DECLARATIONS.md`; row 19 |
| Public, populated ORCID linked to the portal account | author | row 19 |
| Manuscript type "Research Article", keywords, subject, suggested or opposed reviewers, AI-use, originality and duplicate-submission questions, copyright form | author, in the portal | row 19 |
| APC acceptance and discounts | author | `VENUE_PLAN.md`, `results/venue_check.json`; row 19 |
| Grammar check (Paperpal Preflight offered by the journal) | author, optional | |

# Submission package: study 07, IEEE Access

Title: Measuring Silent Failures in Schema-Generated Forms: An Outcome Taxonomy and Replay Method for Schema Evolution

Author: Rahul Kurpad, independent researcher (ORCID 0009-0007-1478-9881).

| File | Content |
| --- | --- |
| `manuscript.pdf` | Manuscript in the IEEE Access template, built from `source/` |
| `source/`, `source.zip` | LaTeX source to upload with the PDF: `paper_access.tex` and the files it inputs, `generated/` tables and macros, `figures/`, `references.bib`, `paper_access.bbl`, `BUILD.txt`. The IEEE template itself is not included |
| `supplement.pdf` | Supplementary material: per-schema sampler yield (Table S1), per-schema transition replay results (Table S2), compose-spec validation profiles and replay (Tables S3, S4), WebKit against Chromium (Table S5) |
| `READINESS_CHECKLIST.md` | The owner's 20-row final readiness checklist with status and evidence, written by `scripts/check_readiness.py` |
| `SHA256SUMS` | Hashes of every file in this folder except `source/` |
| `VENUE_PLAN.md` | Venue facts with sources, fallback venues |
| `CHECKLIST.md` | Pre-submission checklist with status and evidence |
| `DECLARATIONS.md` | AI assistance, data and code availability, funding, competing interests, authorship |
| `ANONYMITY.md` | Why no anonymous manuscript is needed |
| `cover_letter.md` | Cover letter |
| `REVIEWER_RISKS.md` | Likely objections and where the manuscript answers them |
| `ARTIFACT_INDEX.md` | Map from every claim class to the script and result file that produces it |

Rebuild: `python scripts/package_submission.py`. It needs pdflatex and bibtex with the TeX Live packages listed in the script, tectonic for the supplement, and the pinned template zip, which it downloads once into `paper/.ieeeaccess/` (the publisher's site may refuse scripted downloads; the script then uses the Internet Archive copy and checks the SHA-256). `paper/paper.pdf` is the same text in the plain IEEEtran journal layout, built by `scripts/reproduce.sh` with tectonic.

Reproduce the results: `scripts/reproduce.sh`. The package was prepared on 2026-12-24 and revised on 2026-12-25 and 2026-12-30. Nothing has been submitted anywhere.

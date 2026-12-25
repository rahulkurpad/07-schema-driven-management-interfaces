# IEEE Access pre-submission checklist

Status: **done** = checked in this package on 2026-12-25; **author** = only the author can do it; **portal** = done in the IEEE Author Portal. Venue facts and their sources are in `VENUE_PLAN.md`.

| Item | Status | Evidence |
| --- | --- | --- |
| Required IEEE Access LaTeX template (`ieeeaccess.cls`, template of 2026-05-13, zip SHA-256 pinned) | done | `scripts/package_submission.py`, `source/BUILD.txt` |
| No template sample metadata: no sample DOI, publication or current-version dates, volume or year | done | `paper_access.tex` has no `\history`, an empty `\doi`, and suppresses the class's fixed DOI label and its sample volume-and-year footer; `scripts/scan_terms.py` fails on the sample strings in any text file or zip entry; the text of every page of `manuscript.pdf`, `supplement.pdf` and `paper/paper.pdf` was searched for them (0 hits) |
| LaTeX source and matching PDF | done | `manuscript.pdf` is built from `source/` (the content of `source.zip`) with pdflatex + bibtex and `SOURCE_DATE_EPOCH`; two builds gave the same SHA-256 |
| Files under 40 MB | done | manuscript, supplement and source zip are each under 1 MB |
| Abstract 150 to 250 words, one paragraph, no abbreviations, references or math | done | 247 words after macro expansion; react-jsonschema-form spelled out |
| 3 to 10 keywords, alphabetical | done | eight keywords in `paper/keywords.tex` |
| Abbreviations defined at first use in the text (rjsf, WCAG, WAI-ARIA, DOM) | done | Introduction and Background |
| Page count | done | manuscript 15 pages, supplement 2 pages; no limit, under the recommended 20 |
| Biography for every author, below the references | done (stub) | minimal `IEEEbiographynophoto`; **author** may extend it |
| AI disclosure in the Acknowledgment, system identified and cited, sections and level stated | done | Acknowledgment, reference `kiro2026`, `DECLARATIONS.md` |
| Author confirms the "reviewed the work" sentence of the AI disclosure | author | `DECLARATIONS.md` |
| All numbers generated from `results/` (macros), no hand-typed result | done | `scripts/make_macros.py`; claims re-checked against `results/` in this preparation |
| Every cited key exists and every key is cited; DOIs and URLs checked against Crossref and the web | done | `scripts/verify_citations.py`: 16 DOIs, 9 URLs, 0 failed (`results/citations_verified.json`); BibTeX log has no warnings |
| No undefined references or citations, no LaTeX errors | done | the build fails otherwise |
| Every page visually inspected | done | rendered pages of `manuscript.pdf` and `supplement.pdf` checked for overlaps, overflow and float placement |
| Restricted-term scan | done | `scripts/scan_terms.py`: 0 hits |
| Python tests and Node tests | done | pytest 99 passed; `baselines/browser` node tests 6 passed |
| Full offline reproduction | done | `TRANSITIONS=analyze scripts/reproduce.sh --offline` reproduced every tracked result, figure, macro and PDF from the committed transition traces; two `.csv.gz` raw files differ only in the gzip header time, their contents are identical. The transition replay itself was run once per generator and mode (about three hours); a repeat of the rjsf load step changed 24 of 5,222 outcomes (`results/transition_repeat.json`), reported in the paper |
| Transition plan frozen before the replay | done | `data/transitions/manifest.json` (SHA-256 of the plan) written before the first replay; rules in `docs/PROTOCOL.md`; deviations in `docs/DEVLOG.md` items 16 to 18 |
| Single-anonymized review, so no anonymous manuscript | done | `ANONYMITY.md` |
| Supplementary material ready | done / author | `supplement.pdf` here; replication zip built by the author from the submitted commit (`DECLARATIONS.md`) |
| Cover letter | done | `cover_letter.md`; **author** confirms the originality and no-concurrent-submission sentence |
| Funding statement and competing interests | author | none written |
| Public, populated ORCID linked to the portal account | author | |
| Manuscript type "Research Article", keywords, subject, opposed reviewers (optional) | portal | |
| AI-use, originality and duplicate-submission questions | portal | mirror `DECLARATIONS.md` |
| APC acceptance (USD 2,160 plus taxes as of 2026-12-22; check discounts) | author | `VENUE_PLAN.md` |
| Archive with DOI | author, optional | `DECLARATIONS.md` |
| Grammar check (Paperpal Preflight offered by the journal) | author, optional | |

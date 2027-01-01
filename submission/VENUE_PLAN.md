# Venue plan

## What the paper is

A measurement-method paper with a replication package: an outcome taxonomy for schema-driven forms, a replay method, a synthetic corpus, real commit histories of 18 SchemaStore files and of the Compose Specification schema, one prototype generator, react-jsonschema-form headless, and react-jsonschema-form and JSON Editor driven through a local headless Chromium on a small replay set. The evidence is one prototype and one repository of schemas. It is not a new technique with a human or industrial evaluation, and it makes no accessibility claim. The third revision (2026-12-30) added validation profiles, pinned external references, a second public history and a WebKit sample, and reran every transition replay; `docs/DEVLOG.md` item 19 lists the changes.

## Primary: IEEE Access (Research Article)

The ieeeaccess.ieee.org pages refuse scripted fetches (Cloudflare), so each fact below was read from the Internet Archive copy whose capture date is given. Re-read the live pages on the submission day.

| Item | Fact | Source (capture) |
| --- | --- | --- |
| Template | Double-column, single-spaced, in a required IEEE Access template; Word or LaTeX file **and** a matching PDF are both required; files up to 40 MB | [Submission guidelines](https://ieeeaccess.ieee.org/authors/submission-guidelines/) (2026-10-17) |
| Template version used | `ACCESS_latex_template_20260513` (zip SHA-256 `60c7efc9db8ac9e8bdb31c550ad4e03cb6f258a878ececc0bc690b6203e45a67`), linked from Preparing Your Article | [Preparing your article](https://ieeeaccess.ieee.org/authors/preparing-your-article/) (2026-10-29) |
| Review model | Single anonymized, minimum two reviewers, binary accept/reject; no anonymous manuscript is needed | [Stages of peer review](https://ieeeaccess.ieee.org/authors/stages-of-peer-review/) (2026-08-09), [Rapid peer review](https://ieeeaccess.ieee.org/about/rapid-peer-review/) (2026-10-17) |
| Abstract | 150 to 250 words, one paragraph, no abbreviations, footnotes, references, displayed math or tables (template instructions) | `access.tex` in the template zip |
| Keywords | 3 to 10 at submission; the template asks for alphabetical order | Submission guidelines; `access.tex` |
| Length | No page limit; under 20 pages strongly recommended; over 20 pages gets an editorial check | Submission guidelines |
| Abbreviations | Define at first use in the text even if defined in the abstract | Submission guidelines |
| Biographies | Required for all authors, below the references; a photograph is optional (`IEEEbiographynophoto`) | Submission guidelines; `access.tex` |
| ORCID | The submitting author must have a public, populated ORCID linked to the portal account | Submission guidelines |
| AI policy | AI-generated content (text, figures, images, code) must be disclosed in the acknowledgment, the AI system identified, and the sections and level of use stated; fabricated content, including references, leads to rejection | Preparing your article; Submission guidelines |
| Supplementary material | Code, data and other files may be submitted and are posted on IEEE Xplore; Code Ocean and IEEE DataPort are offered | Preparing your article |
| Preprints | Posting a preprint is allowed; after publication it must be replaced by the DOI citation or the accepted version with DOI | Preparing your article |
| Fees | APC USD 2,160 per article plus local taxes, no page charges; 5% IEEE member and 20% IEEE plus society member discounts, low-income-country waivers | [APC page](https://ieeeaccess.ieee.org/about/article-processing-charges/) (2026-12-22) |
| Grammar | Poor grammar leads to immediate rejection; Paperpal Preflight is offered | Submission guidelines |

What this package does about them: the manuscript is built with the pinned template (`scripts/package_submission.py`, pdflatex), the abstract has 247 words and no abbreviations, there are eight keywords in alphabetical order, the manuscript is 15 pages, the template's sample DOI, dates and volume footer are removed, a minimal biography without photograph is in place, the AI disclosure is in the Acknowledgment and cites the tool, and the per-schema yield table is moved to `supplement.pdf`.

Not verifiable from here: the portal's form fields, any section-specific requirement, whether the APC has changed after 2026-12-22, and whether the editors accept the AI disclosure wording as is.

## Fallback 1: ICSME 2027 (IEEE International Conference on Software Maintenance and Evolution)

* Fit: schema evolution, maintenance cost and empirical replication are core topics.
* Not verified: tracks, deadlines, page limit and the review model. If review is double-anonymous, build an anonymous variant (remove the author block, the Acknowledgment's tool attribution to the author and the repository paths) and switch to `\documentclass[conference]{IEEEtran}` with a cut to the page limit. `paper/paper.tex` (IEEEtran journal layout) is the starting point.

## Fallback 2: IEEE Open Journal of the Computer Society

* Fit: general computing, open access, rolling submissions.
* Not verified: scope text, APC and review model.

## Venues considered and not chosen

* IEEE Transactions on Software Engineering: expects a larger evaluation (many independent systems, human studies or industrial adoption) than a measurement method on one prototype and one schema repository.
* IEEE Software and similar magazines: practitioner format and length.
* IEEE Transactions on Network and Service Management: the management-interface angle is incidental here.

## Order

Submit to IEEE Access once the author has completed the items marked "author" in `CHECKLIST.md` and accepted the APC. If the APC is not acceptable, adapt for ICSME 2027 after reading its call for papers.

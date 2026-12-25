# Declarations

Items marked **author** are facts only the author can state or confirm. Nothing here has been entered into a submission portal.

## AI assistance

The manuscript's Acknowledgment carries the disclosure IEEE asks for (system identified, sections and level of use stated, tool cited as reference `kiro2026`):

> Kiro, an agentic AI coding assistant whose underlying model was selected by the tool and not recorded, was used throughout this work under the author's direction. It generated and revised the source code, the tests, the experiment, analysis and plotting scripts that produce every number, table and figure, and the packaging scripts, and it ran them. It drafted and revised the text of every section of this article, including the abstract, and prepared the bibliography, whose entries were checked against Crossref and the cited web pages. This includes the transition replay added in revision: the assistant wrote its plan, harness additions and analysis under the author's direction, froze the plan before the replay and ran it. The figures are plots made by those scripts; no generative image model was used. The author set the research questions and the study design, reviewed the work and is responsible for its content. The assistant is not an author.

| Material | Level of AI use |
| --- | --- |
| Code in `src/`, `scripts/`, `baselines/` and tests | Generated and revised by the assistant |
| Every number, table and figure | Produced by those scripts from `results/`; no number is typed by hand |
| Manuscript text, all sections, abstract, supplement | Drafted and revised by the assistant |
| Bibliography | Prepared by the assistant; DOIs and URLs checked by `scripts/verify_citations.py` (`results/citations_verified.json`) |
| Figures | matplotlib and TikZ from scripts and source; no generative image model |
| Submission documents | Drafted by the assistant |

**Author**: confirm before submission that you reviewed the code, results and text, as the Acknowledgment states, or change that sentence. Mirror the statement in the portal's AI-use question.

## Data and code availability

Code: Apache-2.0. Data, results, text and figures: CC BY 4.0. Public schema histories are exact copies of SchemaStore and Swagger Petstore files and keep their Apache-2.0 licence; sources, commits and hashes are in `NOTICE.md`, `data/public/provenance.json` and `data/public/history_plan.json`. The baselines' npm dependencies (MIT, Apache-2.0), the Playwright Chromium shell and the Python format libraries of jsonschema's `format-nongpl` extra (MIT, BSD-3-Clause, ISC, Apache-2.0, MPL-2.0) are installed from the lock files and not redistributed. The IEEE Access template is not redistributed either; `scripts/package_submission.py` fetches the pinned zip.

The manuscript says the replication package accompanies the article as supplementary material. **Author**: upload it with the submission, for example

```
git archive --format=zip -o study07-replication.zip HEAD:studies/07-schema-driven-management-interfaces
```

from the repository root at the submitted commit, and upload `supplement.pdf`. Depositing a tagged copy with a DOI (Zenodo, IEEE DataPort or Code Ocean) is optional at submission; if done, add the DOI to the Data and Code Availability section.

## Funding, competing interests, ethics

* **Author**: funding statement. None is written. If there is none, the IEEE Access template's first-page `\tfootnote` can be left out; if there is, add it there.
* **Author**: competing-interest statement for the portal.
* Ethics: no human subjects and no personal data (`DATA_CARD.md`).

## Authorship

Single author, Rahul Kurpad, ORCID 0009-0007-1478-9881. **Author**: the ORCID must be public, populated and linked to the IEEE Author Portal account. The biography in the manuscript is a minimal stub (independent researcher, research interests of this article); extend it with education and positions if wanted.

# Anonymity

IEEE Access uses single-anonymized review: reviewers see the authors' identities (`VENUE_PLAN.md`). The submission is therefore the named manuscript only, and no anonymous variant is built.

Identifying content in `manuscript.pdf`, all intended: the author block, the e-mail address in the affiliation and corresponding-author lines, the biography, and the Acknowledgment. Repository paths in the text are relative to the study folder and name no person or organisation. `scripts/scan_terms.py` reports no unrelated project or vendor names in the study's files.

If the paper moves to a double-anonymous venue (see the ICSME fallback in `VENUE_PLAN.md`), remove the author block, e-mail, biography and the author sentences of the Acknowledgment, replace "the author" with neutral wording, and upload the replication package through an anonymised link.

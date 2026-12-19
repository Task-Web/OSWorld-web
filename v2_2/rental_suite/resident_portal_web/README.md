# Resident Portal

Applicant rental portal and interactive tenancy form helper (`tenancy.rental.test`).

This is the existing rental application portal extracted for its first consumer,
task 2-020. Applicants view offered tenancy conditions, update contact numbers
and desired move-in dates, request viewings, exchange portal messages with the
letting team and submit supporting documents (`ID`, `PAYSLIP`, `BANK_STATEMENT`,
`REFERENCE`, `OTHER`) without granting self-certified landlord approval.
Implementation: `portal.py` and `pdf_forms.py`; frontend files live in `web/`.

The applications compose through `rental_web_core` in one per-attempt deployment.
See `../rental_web_core/README.md` for build, database initialization and offline
tests. Task-specific offers, official PDF templates, landlord personas, milestone
locks and scoring remain in the task and are not distributed here.

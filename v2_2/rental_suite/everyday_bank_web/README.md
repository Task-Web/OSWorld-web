# Everyday Bank

Personal e-banking accounts, Pay Anyone transfers and transaction activity (`bank.rental.test`).

This is the existing personal banking application extracted for its first
consumer, task 2-020. It provides available vs current balances, payee selection
and search, BSB/account/description entry, confirmation review, interrupted-payment
reconciliation dialog and transaction activity history. Implementation:
`banking.py`; frontend files live in `web/`.

The applications compose through `rental_web_core` in one per-attempt deployment.
See `../rental_web_core/README.md` for build, database initialization and offline
tests. Task-specific payees, cash calendars, spending rules and scoring remain in
the task and are not distributed here.

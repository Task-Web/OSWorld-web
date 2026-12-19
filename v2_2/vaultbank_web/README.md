# VaultBank

An isolated mock banking website with accounts, transactions, transfers, bills,
cards, investments, loans, mobile deposits, per-workspace file uploads,
and corporate payment approvals and settlement.
It does not connect to a financial institution. New workspaces retain the
standard example accounts; task setup injects its scenario state through the
existing state API separately. No task customer records or assets ship here.

The frontend uses the checked-in npm lock. With Node 20.19+ or 22.12+, run
`npm ci && npm run build`. Its API defaults to same-origin `/api`; set
`VITE_API_BASE` only for an intentional separate API origin. Explicit `?cookie=`
workspace selection survives SPA navigation, reload, and other tabs' host cookies.

For local development, run `uv run uvicorn app.main:app --port 8000` from
`backend/` and `npm ci && npm run dev` from `frontend/`. Vite forwards
`/api` requests to the local backend. Production deployments can serve the
frontend and API on the same origin.

Run backend tests from `backend/` with `uv run --extra dev pytest`.
Run frontend tests from `frontend/` with `npm test -- --run`.

Corporate workflows use the native corporate payment API and Corporate Payments
page. They are shared banking features, with scenario records injected through
the state API rather than stored as a separate task-specific application.
See [API.md](API.md) for the public endpoint contract.

# Northstar

An organization workspace for procurement, receiving, accounting, fiscal claims,
and closing packages. The Next.js interface uses the independent Python service
in `backend/`. That service owns its SQLite records and immutable file uploads.

Configure an organization through `POST /api/workspaces`, authenticated with
`NORTHSTAR_OPERATOR_KEY`. The setup declares entities, periods, permissions,
budgets, supplier records and document versions. Browser actions use
`/api/commands/{action}` as the configured current actor. Independent approvers
use operator credentials plus `X-Actor`; a browser cannot choose its approver.

Run the backend with `uvicorn northstar.app:create_app --factory --port 8000`.
Run the frontend with `npm ci` and `npm run dev`. Route `/api` to the backend.
Run backend tests with `python -m pytest backend/tests`, and frontend tests with
`npm run test:run`. The sample tests use unrelated organization records.

No benchmark scenario, colleague model, scoring rules or answer data is hosted
by this application. Optional external services can consume `/api/events` and
publish business documents through `/api/documents/{id}`. Both require operator
authorization. Deployment gateways must keep management endpoints private.

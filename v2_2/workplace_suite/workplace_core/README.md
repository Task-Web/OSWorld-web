# Composed workplace applications

Shared runtime for Outmail, Teams workplace, OneDrive, Spaces, Visitors, Expense
management and Activity console. Each application has its own top-level directory.
The common gateway preserves the established browser routes, `/api/state`,
`/api/action/{kind}`, upload/download APIs, and ONLYOFFICE callbacks. The original
vanilla JavaScript/CSS frontend, FastAPI and PostgreSQL stack are retained.
The existing `teamchat_web`, `mailhub_web`, `calendar_web` and `northstar_web` sites
are unchanged. Consumers of those sites do not inherit this deployment.

## Build and start

Provision a Python 3.12 runtime with `requirements.lock` and Poppler first. The
2-001 image already supplies these dependencies; the Docker build copies source
only and does not install another runtime. From `v2_2/`:

```sh
docker build --build-arg WORKPLACE_BASE=<provisioned-runtime-image> \
  -f workplace_core/Dockerfile -t workplace-products .
```

Run PostgreSQL 16.10 and supply `DATABASE_URL` and `WORKPLACE_RUN`. Call
`workplace_core.db.migrate()` and create the run record and its initial records
through `Store` before starting employee listeners. There are no default employee
identities, task seed or hidden scenario. `tests/conftest.py` provides a small,
unrelated studio fixture as an executable setup example. PostgreSQL retains
`runs`, versioned `records`, and the immutable `audit` log; each operation is
scoped to a run and mutations are serialized per run.

Start one listener per identity with `WORKPLACE_ACTOR=<seeded-user-id>`:

```sh
uvicorn workplace_core.launch:create_app --factory --host 0.0.0.0 --port 8000
```

For the private management listener set `WORKPLACE_OPERATOR=1` and `OPERATOR_KEY`.
The gateway must fix employee identity and keep operator/database ports private.
Never expose an operator listener as an employee URL. Browser actor headers do
not change employee identity. The management API supports snapshot export,
freezing, saved-document recovery and document conversion. The guest portal is a
separate `visitors_web.guest:app` listener, addressed by invitation tokens.
Persistent database/ONLYOFFICE volumes belong to the deployment, outside Git.
Run `python -m workplace_core.maintenance` for ordinary call/share expiration;
a task with its own worker can call `maintenance.maintain(store)` in its transaction.

Configure ONLYOFFICE 9.2.1 with `ONLYOFFICE_JWT_SECRET`,
`ONLYOFFICE_PUBLIC_URL`, `ONLYOFFICE_INTERNAL_URL` and
`ONLYOFFICE_STORAGE_URL`. The browser must reach the public document URL, and the
document server must reach the storage and callback URL. Employee HTTPS and CA
installation are the caller's deployment responsibility. The source does not
install a shared public deployment or configure cloud accounts.

## Task extension boundary

`make_app(default_actor, operator=False, extension=None)` builds a standalone
application, or composes a caller-supplied extension. Optional callbacks are:

- `projection(store, actor)`: additional public business state and presentation data.
- `before_action(store, actor, kind, data)` and `after_action(store)`: scenario timing.
- `action(store, actor, kind, data)`: caller-owned operations; return `NotImplemented`
  for an operation owned by the product.
- `register(app, run, actor, operator)`: caller-owned routes. Private task routes
  must only be registered on the authenticated operator listener.
- `staff_workflow(store)`, `check_confirmation(store, actor, proposal)`,
  `booking_review(store, actor, proposal)`, `issue_invoice(store)`, and
  `final_expense_submission(store, report)`: optional workflow decisions made by
  the caller. Normal product authorization, access and version checks still apply.

Extensions are request-scoped with ContextVar, including synchronous route
handlers. A worker/CLI binds its extension explicitly with `extensions.bind()`;
use `reset()` when leaving an enclosing scope. An app without an extension never
imports the caller's task. No dynamic task-module discovery or module aliases exist.

Activity participants and dates come from configured project records (`editors`,
`principals`, `date`), never fixed employee IDs. Optional completion copy and
milestone state are caller-supplied presentation data. Product operations record
business facts; they do not grade arrangements or offer correction hints.

## Validation

Install the locked guest requirements plus pytest/httpx for tests, then run from
`v2_2/`:

```sh
PYTHONPATH=. python -m pytest -q workplace_core/tests
```

These offline tests use an isolated SQLite test store for HTTP/business contracts.
They do not replace PostgreSQL deployment, browser or real ONLYOFFICE checks.
The 2-001 task owns its separate integration and evaluation regressions.

No fixtures for the campus task, NPC personas, evaluator, ground truth, binary
inputs, credentials or rollout evidence are distributed in these directories.

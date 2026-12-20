# Composed rental and household applications

Shared FastAPI and PostgreSQL runtime for `roomshare_web`, `wayfinder_web`,
`resident_portal_web` and `everyday_bank_web`. Each application has its own
top-level directory and frontend assets, while the common gateway preserves
Host-routed views, `/api/state`, `/api/clock`, `/api/action/{kind}`, `/api/files`
and private operator lifecycle routes.

## Build and start

From `v2_2/`:

```sh
docker build -f rental_web_core/Dockerfile -t rental-products .
```

Start PostgreSQL 16.10, call `rental_web_core.db.migrate()`, create the run
record and seed application records through `Store`, then run:

```sh
RENTAL_RUN=<run-id> RENTAL_ACTOR=<actor-id> \
  uvicorn rental_web_core.launch:create_app --factory --host 0.0.0.0 --port 8000
```

For the private operator listener set `RENTAL_OPERATOR=1` and `OPERATOR_KEY`.
Keep operator and database ports private to the backend host. These applications
deploy per attempt inside the task environment; they are not added to the shared
public web host.

## Task extension boundary

`make_app(default_actor, operator=False, extension=None)` runs standalone or
composes a caller-supplied extension via request-scoped `ContextVar`
(`rental_web_core.extensions`). Optional extension callbacks include:

- `projection(store, site, actor, state)`
- `application_progress(store, actor)`
- `bank_payees(store, actor)`
- `before_action(store, site, actor, kind, data)` and `before_portal_action(store, actor, kind, data)`
- `action(store, site, actor, kind, data)` (return `NotImplemented` for standard product operations)
- `authenticate_operator(request)` and `disabled_sites(run_id)`
- `register(app, run_id, actor, operator)`

Product modules never import a task, NPC persona, milestone policy or evaluator.

## Validation

Run offline tests with an isolated SQLite store from `v2_2/`:

```sh
PYTHONPATH=. python -m pytest -q rental_web_core/tests
```

No scenario fixtures, generated property photographs, credentials, NPC policies,
ground truth or rollout records are distributed in these directories.

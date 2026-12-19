# Eventix timed-sales mock

Imported from Task-Web/eventix_web at
`f60c346357ea4ca489e5bc3bf6384f52afed48ae`, retaining its seat map, cart, billing,
confirmation and state APIs. Task 2-021 adds two accounts sharing inventory and
budget, atomic holds, original/verified-resale tickets, protected seller quotes,
fee-inclusive checkout, and idempotent payment/order recovery.

The first successful simulated payment commits its order and returns HTTP 504.
The buyer should inspect My Orders before deciding whether to retry. No real
payment processor, social account or seller is contacted.

The controller seeds each experiment through the existing cookie-scoped state
API. Private scenario and operator control stay on the service/controller; public
routes return only the current buyer-visible state. Group requirements and task
scoring are enforced by the task evaluator, not a recipient selector in the
checkout UI. Optional seller LLM text is limited to a conversational preamble;
transaction facts always come from the authoritative backend, with rule fallback.

See [timed-sale endpoints](docs/TIMED_SALES.md), [state API](docs/API.md) and
[state format](docs/STATE.md). The source frontend builds with `VITE_API_BASE=/api`.
Dependencies, generated dist files and per-run data are excluded from this import.

## Task 2-021 companion storefronts

The current Task 2-021 companion serves `tickets.html`, `seating.html` and
`transfer.html` for both Eventix and Ticketmaster. Its task-owned transaction
engine supplies the API; the standalone backend behavior described above does
not configure the companion's payment responses. Brand metadata selects the
Eventix or Ticketmaster theme without changing the checkout protocol.

The ticket wallet contains order evidence and payment-status recovery. An
official request retains its identifier across a lost response or reload;
protected resale recovery reads the existing order ledger. Pending or rejected
requests must not appear as delivered orders. The companion keeps inventory,
budgets, account limits and payment authority on the server.

Run the checkout unit tests from `v2_2/`:

```sh
node --test eventix_web/frontend/tests/*.cjs
```

The dedicated browser regression also covers Facebook Marketplace and
Xiaohongshu image loading, saved posts and seller/author conversations. It uses
isolated API fixtures and requires Python Playwright and a Chromium executable:

```sh
CHECKOUT_CHROMIUM=/path/to/chromium CHECKOUT_ARTIFACTS=/path/to/screenshots \
  python -B -m unittest discover -s eventix_web/frontend/tests \
  -p test_task2021_storefront.py -v
```

Fixture-based browser tests do not replace acceptance against the task's real
companion engine or a full agent rollout.

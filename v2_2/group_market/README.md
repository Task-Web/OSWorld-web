# Shared dynamic group market

## Opt-in v9 ordinary policy presentation

`2-052-pair-changes-v9` reuses linked-room accounting with a versioned ten-person
initial roster and eight-person final roster. Public views use neutral phase
messages and ordinary, collapsible group-rate terms. They do not disclose
private-update locations, exchange pairs or temporary-duplicate instructions.
Financial previews, amendment rules and final duplicate/coverage validation
remain available. V8 and earlier presentation/registration behavior is preserved.
Deploy to fresh identities; never reset a live TeamChat process to refresh code.

## Opt-in v8 linked-room support

`2-052-reallocation-v8` adds a separate GBP 300 group credit for at least three
active direct Royal Double/Twin/Family rooms, each independently confirmed.
Guest changes retain qualifying room count but revalidate identity discounts.
Cancellation below the threshold removes the credit; qualifying replacements
restore it. Gross receipts are never rewritten. The shared coordination panel
displays the net ledger and token-bound cancellation preview; amendment previews
show the resulting group total. Keep the shared components deployed with the
engine. Legacy registrations do not receive these rules.

V8 allows temporary guest overlap while amending a room cycle, without freeing
stock or changing any other receipt. Only the quoting copy masks reserved guest
names; final coverage rejects duplication and excludes the withdrawn traveller.
TeamChat delivers versioned private updates to multiple DM conversations exactly
once.
The original three-minute holds and continuous schedule remain unchanged.

Opt-in server-side support for OSWorld task 2-052 v5. Unbound identities use
each site's existing commerce/state implementation. No real payments.

All three Next servers and TeamChat must use the **same** absolute
`OSWORLD_MARKET_DB` path on a shared local disk. Keep its directory private and
give the service users access. Use Node with `node:sqlite` enabled (tested with
`NODE_OPTIONS=--experimental-sqlite`). The controller and StayAtlas receive the
same private `OSWORLD_MARKET_ADMIN_TOKEN`; never use a `NEXT_PUBLIC_` variable.

The operator registers a fresh attempt through `POST /api/market-admin` with
Bearer authorization. Clients only use `/api/group-stays`. Each request commits
elapsed events atomically before processing its action. Failed actions roll back
their changes, but elapsed time/expiry remain persisted. Existing request IDs
replay receipts instead of creating orders. The operator audit is read-only.

Deploy sibling `group_market/`, TravelHub commerce and Northbridge commerce/UI
modules in the build context. Current isolated per-app Docker contexts require
adjustment; multi-host/network-filesystem deployment is not validated. Legacy
booking `/api/state` remains the seed store; the market owns v5 orders. TeamChat
remains memory-backed and must not restart or expire during an attempt.

Tests: `node --experimental-sqlite --test group_market/engine.test.mjs` plus
TeamChat `backend/tests/test_market_events.py`. The task repository contains
the pinned scenario, independent evaluator and opt-in four-site HTTP control.

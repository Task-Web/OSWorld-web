# Northbridge Hotels — Local Mock

A fictional hotel brand with seven property pages and a four-step simulated reservation journey, based on the previously researched Hilton layout. Hotel identity, content, rooms, dated inventory/prices, discounts and add-ons are injectable. No traveler-specific solution is encoded.

## Run locally

Use Node 22/24 LTS.

```sh
npm ci
COOKIE_NAME=northbridge_user_id npm run dev -- --hostname 127.0.0.1 --port 3101
npm run test:run
npm run lint
npm run build
```

Open http://127.0.0.1:3101. The separate cookie avoids clashing with TravelHub on another localhost port. Keep loopback-only: inherited evaluator APIs are not production-authenticated.

## Scope

Home, rooms, hotel information, offers, gallery, location and dining; dates, multiple rooms/guest counters, special-rate fields, room details/filter/comparison, rate details, add-ons, guest form, simulated confirmation, stay history and cancellation.

Prices and policies are fictional, not Hilton policies. Per-night rates, room capacity, inventory, eligible discounts, add-ons, reservation snapshots and cancellation refunds are enforced by the backend. Eligibility is a self-declaration, not an identity-verification service. Account/support/maps/reviews and event-group sales inquiries are explicit placeholders. Password/card fields are disabled; use fictional guest information. No real booking/payment is possible.

## Group stays

Open `/group-stays` (also linked in the header). It supports Royal/Gardens property
comparison, room-specific guests and discounts, different arrival dates, individual
breakfast mornings, child beds, exact cancellation cutoffs, saved drafts, quote
review, confirmation and cancellation. The group domain is separate from legacy
single-property reservations; use only this domain for a group task attempt.

```sh
curl --fail-with-body -X PUT 'http://127.0.0.1:3101/api/state?cookie=group-preview' \
  -H 'Content-Type: application/json' --data-binary @fixtures/group-stays.json
```

Then open `http://127.0.0.1:3101/group-stays?cookie=group-preview`. This fixture
seeds inventory/policies, **not travellers or room assignments**. Direct discounts
are development candidates; the final three-site price matrix and independent
task evaluator are still separate work. Veteran credentials are declarations,
not independently verified documents. See `docs/STATE.md` for the full contract.

Cookie name/lifetime are compiled into both browser and server from `COOKIE_NAME`
and `COOKIE_MAX_AGE` during `next build` (default `northbridge_user_id`, 30 days).
Changing them requires a rebuild; a runtime-only environment change is not enough.

## Inject a local scenario

The fixture files are complete setup payloads, not browser-accessible resources. Use a fresh identity for each attempt:

```sh
curl --fail-with-body -X PUT 'http://127.0.0.1:3101/api/state?cookie=example-city' \
  -H 'Content-Type: application/json' --data-binary @fixtures/city-break.json
```

Then open `http://127.0.0.1:3101/?cookie=example-city`. For the contrasting sold-out-room scenario, use `fixtures/limited-suite.json` and a different cookie. Read the same `/api/state?cookie=...` after booking to inspect the saved quote. PUT replaces that identity's state; PATCH merges and validates the result before saving. Invalid hotel payloads return 422 without changing the existing state.

## Resources and state

The hotel gallery uses the bundled photos in `public/hotel-photos/`. Third-party research downloads in `public/reference-assets/` (images and fonts) and `references/` (screenshots, source CSS and provenance) are git-ignored and local-only.

scripts/import-reference-assets.mjs imports browser-exported bundles. Reimport needs their temporary paths; imported files remain usable independently. Checkouts without assets use labeled placeholders.

State is cookie-scoped, in-memory and single-process: browser refresh preserves saved selections, server restart clears them, inactivity expiry is 12 hours. Inventory is scenario-local, not synchronized across websites or identities. `asOf` is an injected scenario clock, not wall-clock time. This is not a production reservation backend. The browser uses typed /api/hotel actions, not the generic evaluator control plane.

See docs/STATE.md, docs/API.md and docs/REFERENCE-COVERAGE.md. No cross-site inventory, task evaluator, benchmark score, deployment or Git push is included.

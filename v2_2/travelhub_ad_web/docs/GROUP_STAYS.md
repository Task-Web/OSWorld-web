# Group-stay local prototype

## Scope

An opt-in TravelHub extension, not a replacement for released task052. Existing
hotel/search/checkout APIs and task052 state guards remain unchanged. The new
page consumes only its cookie-scoped `groupBooking` category. It does not seed
itself or contain the benchmark's traveller requirements/optimal answer.

The fixture offers Northbridge Royal and Gardens for 14–17 May 2027, five room
types, adult/child breakfast, and GROUP180 (three rooms, £3,000 room subtotal,
£180 off). Prices include tax and mandatory beds. Later arrivals still reserve
the room for the whole advertised stay. Guest birth dates determine breakfast
age at arrival. Each room must have an adult. No passports or payment cards are
collected by this prototype.

Room attributes and refund deadlines are injected, not inferred from occupancy.
Refundable room charges and prepaid breakfast are returned before the deadline;
non-refundable lines are retained. Coupon allocation uses floor-rounded pence
for every line except the last, which receives the remainder. Cancellation is
whole-order only. The simulation clock is `catalog.bookingDate` at 12:00 UTC.

## Verification

```sh
npm run test:run
npm run type-check
npm run build
```

Tests cover mixed rooms, child pricing, late arrivals, coupon thresholds,
overbooking, duplicate guests, stale prices, retry idempotency, concurrent booking,
cancellation, API errors, cookie isolation, retained legacy state, and date-input
synchronization. Next.js uses Vitest route tests rather than Python/pytest;
this follows the repository's existing `travel-contract.test.ts` convention.

Browser acceptance: seed a new identity; add accessible, double, twin and family
rooms; enter eight synthetic guests, one arriving May 15; select 20 adult and
three child breakfasts; apply GROUP180. Expect room base £4,110 + breakfast
£387 − £180 = £4,317. Confirm, reload and verify the one order; cancel and inspect
refund/retained values. This tests one valid single-site booking, not the global
optimum or an agent/evaluator run. Also check another hotel's offers, sort order,
fresh-cookie isolation, `/api/info` and `/api/state`.

Verified locally on 2026-10-06: 52 Vitest tests passed; standalone TypeScript check
passed; production `next build --no-lint` passed. The default build stalled in its
combined lint/type phase, so lint completion is not claimed. Browser testing
confirmed the eight-person £4,317 booking, reload persistence, cancellation
(£2,311.76 refunded / £2,005.24 retained), and production-page hydration. No live
cloud website or model was used. The date-field regression now listens to input
events and has a component test. The page is dynamically rendered to use the
existing request-scoped CSP nonce without weakening middleware security.

## Boundaries before deployment

- Northbridge's direct site and StayGo do not exist yet. Inventory currently
  coordinates only orders within this TravelHub identity, not across websites.
- The server checks commercially valid bookings, not trip-specific requirements
  from TeamChat. An independent evaluator still needs to check those requirements.
- Pricing covers the fixture's fixed stay; arbitrary-date availability, flexible
  nightly rates, credential-based discounts and real payments are out of scope.
- The existing memory store expires after its configured idle TTL (12 hours by
  default) and loses state on server restart. Save API readbacks as evidence.
- Per-identity group mutations serialize in one Node process. Multi-process/shared
  inventory requires transactional persistent storage before scaling. Admin state
  injection is a trusted setup action, not synchronized with active bookings.
- `/api/state` remains accessible by design. The evaluation
  harness must forbid its use by the task agent; this preview is not hardened
  against an agent rewriting its own state.
- UI selections persist as drafts, not inventory holds. A fresh quote is required
  after edits and prices/availability are revalidated at confirmation.

## Constitution check

Cookie isolation, query overrides, REST/MCP legacy contracts
and default data are preserved. This checkout already blocks `/state-manage` and
`/state-doc` with 404, contrary to its older template documentation/constitution.
This inherited divergence is not repaired here: restoring a deliberately blocked
control UI would broaden this feature change. Trusted setup uses the state API.
New behavior is versioned and opt-in. Only the
new page, domain module, new API route, fixture, tests and documentation change.
Rollback removes the optional category/new routes; existing task state is intact.
No production deployment or push is part of this local verification.

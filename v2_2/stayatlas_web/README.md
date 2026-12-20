# StayAtlas local hotel-booking mock

A fictional second OTA, separate from TravelHub and the Northbridge direct site.
All reservations, identities and payments are simulated. No real payment fields
or external booking integrations are present.

## Run

Use Node 22 and run `npm ci`, then `npm run dev` (127.0.0.1:3103).
`npm test`, `npm run typecheck` and `npm run build` provide verification.
`npm start` serves the production build on the same loopback address and port.

The site reuses the pure booking calculations and schemas in
`../hilton_mock_web/src/lib/group-booking.ts`; install that sibling project's
locked dependencies too. Next is configured to compile the sibling source.
No Northbridge state, cookie, order store or HTTP service is shared.

## Supported interactions

- Booking.com-inspired blue header, yellow search bar, filter sidebar and property cards.
- Destination/property search, price/name sorting, budget, accessibility and refundable-room filters.
- Session-view saved properties, location directory, six-photo gallery and room quantity table.
- Room inventory and policy inspection; multiple rooms and guests per order.
- Per-guest stay dates and breakfasts, optional extra beds, saved drafts.
- Itemized quote, idempotent confirmation, receipts and order-level cancellation.
- The catalogue explicitly advertises fixed dates; it is not a live date-search engine.

## State contract

`GET /api/info` returns the application and current identity. Pass an opaque
`?cookie=<test_identity>` when seeding/opening a test; subsequent browser calls
use the independent HttpOnly `stayatlas_user_id` cookie.

`GET /api/state` returns `{user_id, state: {data: {groupBooking: ...}, note}}`.
`PUT /api/state` replaces that identity's validated state with
`{data: {groupBooking: ...}}`; `DELETE` resets it.
`GET /api/group-stays` reads the UI state. Its `POST` endpoint accepts `draft`,
`quote`, `confirm` and `cancel` actions. Confirmation requires a request ID and
the expected quoted total; retrying the same ID does not create a second order.
Order IDs use `SA-`, independently of Northbridge's `NB-` IDs.

State lives in memory for up to 256 identities and expires after 24 hours
of inactivity. Run a single worker. Restarting it clears the state.
The state API is unauthenticated. Keep it on a private control network
and block access from the browser.

The preview catalogue uses sample channel prices without direct-hotel
eligibility discounts. The controller can supply a separate catalogue for
all three booking channels. This preview has no affiliation with a real OTA.

## Design references and boundaries

The layout was inspected against [Booking.com](https://www.booking.com/) and its
[The Scholar property page](https://www.booking.com/hotel/gb/masson-house.html)
on 2026-10-07. This is an independently implemented, fictional local mock, not a
pixel-perfect copy or a complete Booking.com clone. It does not copy live hotel
ratings, reviews, prices, guest accounts or payment flows. The map button opens
a location directory, not a live map. Dates are deliberately fixed by the task
catalogue; saving properties lasts only in the current search view.

The six JPEGs in `public/photos/` illustrate the gallery. They do not
establish room accessibility or facilities. The original project notes
attribute them to the Hilton reference set. Verify redistribution rights
or replace the images before distributing the site.

Six unit/API tests cover state isolation, idempotent confirmation/cancellation,
state injection, search filters, inventory and cancellation availability. Browser
QA of this redesign verified search, refundable/accessibility filters, gallery,
room quantity selection, synthetic guest entry, quote and simulated confirmation.
TypeScript checking and the production build passed on 2026-10-07. Cancellation
now uses an in-page confirmation dialog; its browser retest remains pending
because the previous native browser confirmation blocked the automation tab.
The unchanged cancellation API still passes the unit/API regression test.

## Flights and airport transfers (local implementation)

`/flights` and `/airport-transfers` extend StayAtlas with a Booking.com-inspired
travel flow: airport/date search, stop filters, segment details, Basic/Standard/
Flex fares, passenger and baggage entry, itemized review, confirmation, download,
individual flight cancellation and atomic amendments. No real payments are made.
Receipts omit dates of birth. Transfers expose vehicle capacity, pickup times,
accessibility and hotel stops.

`src/lib/transport.ts` is pure integer-pence commerce; `transport-store.ts`
persists independent identity sessions in SQLite beside the existing hotel
market (`OSWORLD_MARKET_DB`). Configure the server's existing
`OSWORLD_MARKET_ADMIN_TOKEN`; never send it to the browser. Node must provide
`node:sqlite` (early Node 22/23 builds require `NODE_OPTIONS=--experimental-sqlite`).

Operator-only `POST /api/transport-admin`, using bearer authentication:

- `{"action":"register","config":{"identity":"...","catalog":{...},"events":[...]}}`
  validates and stores a fresh catalogue. An identical registration is idempotent;
  a different one cannot overwrite ongoing bookings.
- `{"action":"start","identity":"..."}` starts the persistent event clock once.
- `{"action":"audit","identity":"..."}` reads the complete private journal.

Browser `GET /api/transport` returns the current catalogue, available seats,
orders and net paid amount for `stayatlas_user_id`. `POST` accepts `quote`,
`confirm`, `cancel`, `change-quote` and `change`. Quotes return a fingerprint;
confirm/change must submit it and a request ID. One SQLite transaction checks
and commits all flight legs and payment entries. Failed actions cannot partially
cancel or replace an order. Future events and controller backgrounds are omitted
from public responses. Transient request retries with the same contents do not
charge twice.

The controller supplies private registration data at runtime. Unregistered
browser identities see a setup prompt. The hotel state endpoints remain
available independently of transport registration.

# Hotel state contract (version 2)

## Group stays (additive domain)

`data.groupBooking` is the multi-property group-stay domain used by `/group-stays`.
It does not migrate or reinterpret legacy `data.hotel` reservations. Use the group
domain exclusively for group task attempts; the two inventories are independent.
`fixtures/group-stays.json` contains a development catalog without travellers,
assignments or a precomputed solution. Royal/Gardens IDs match TravelHub. Base
prices currently match its prototype; direct discounts are candidate terms, not
a finalized three-site optimization matrix.

- `catalog`: version 1, GBP, fixed room-stay dates, an explicit `asOf` instant,
  adult/child breakfast prices, and multiple properties. All prices include tax.
- `hotels[].rooms[]`: full-stay base price and stock; structured beds (type,
  count, capacity), guaranteed step-free/walk-in-shower flags; mandatory fees;
  optional extra-bed price, permitted ages and guarantee. Room, breakfast,
  extra-bed and fee each have a separate nullable ISO refund cutoff with offset.
- `hotels[].discounts[]`: senior minimum age or veteran credential declaration,
  allowed room IDs, basis points and per-guest room limit. The qualifying guest
  must occupy that room for the whole room stay. Only one selected discount,
  applied to the room base; no stacking or blanket group eligibility.
- `draft`: hotel ID and rooms with `roomId`, `discountId`, `extraBed`, `guests`.
  Guests use the same name/birthDate/arrival/departure/breakfastDates fields as
  TravelHub, plus optional veteran credential reference and validity date.
  Incomplete names/dates are allowed only in drafts. No passport upload is needed.
- `orders`: server-generated confirmation ID, idempotency key, normalized
  selection, and immutable detailed quote including guests, guarantees, discount,
  breakfast guest/date lines, each charge and its refund cutoff.

The server verifies ages, actual-stay breakfast dates, full-stay adult supervision
for children, capacity, stock, overlapping duplicate guests, room-scoped discount
eligibility and expected total. A veteran reference is **self-declared**, not
independently authenticated against the TeamChat documents. The task evaluator
must independently compare the actual traveller credentials and requirements.
Bed sharing preferences and the cheapest cross-site solution are evaluator
requirements, not rules hardcoded to these eight named guests.

Cancellation uses the saved quote, including breakfast and mandatory fees, with
an inclusive precise cutoff (`asOf <= refundableUntil`). Null means non-refundable.
Inventory is cookie-local; no cross-site stock coordination. Refresh restores
drafts/orders; the inherited 12-hour in-memory lifetime still applies. Replaying
a confirmation key with a different selection or total fails; replaying it after
cancellation returns the cancelled order and never books again.

PUT/PATCH validate the whole group state before saving, use the same per-identity
lock as product actions, and preserve isolation. Private evaluator data must be
outside this strict domain and is never returned by the product endpoint.

The inherited `UserState` envelope stores the domain under `data.hotel`. PUT replaces state; PATCH deep-merges objects and replaces arrays. Feature actions preserve unrelated evaluator data, metadata and notes, which are excluded from browser responses.

## Injectable fields

- `schemaVersion: 2`, `asOf`: deterministic UTC scenario clock used for booking timestamps and cancellation deadlines; it does not advance automatically.
- `catalog.id/name/address/brand/loyaltyName`: stable identity. Future marketplaces should use the same ID/name for the same property.
- `catalog.content`: introduction, contact, check-in/out, dining, transportation, accessibility and member benefits; `policies`, `amenities`, local `images`.
- `catalog.rooms[]`: ID, name, category, capacity, features, description, image and `calendar[YYYY-MM-DD] = {price, inventory}`. Integer GBP pence; inventory is the total scenario stock per room type/date. Missing dates are unavailable. Legacy `price` never determines a booking quote.
- `catalog.rates[]`: multiplier, breakfast, refundability, UTC notice days and penalty (`full` or `first-night`). Non-refundable rates require `full`.
- `catalog.discounts[]`: label, basis-point reduction, allowed rate IDs (empty means all), terms, requirement (declaration/promotion/groupCode/corporateCode) and code. Codes are case-insensitive. Checkboxes declare a qualifying guest in every discounted room; per-person proof verification is not implemented.
- `memberDiscountBps`: per-room declared membership reduction. Only the largest qualifying discount applies; discounts never stack.
- `catalog.addons[]`: price, per-stay/per-room/per-room-night unit, cancellation refundability. Taxes are included; FX changes display only. Orders remain GBP.
- `session`: stay, per-room occupancy/selections/membership, eligibility, three codes, add-ons, comments, guest fields, page, filters, currency and cookie choice.
- `bookings[]`: ID, timestamps/status, immutable quote (night lines, discount, breakfast, policy, add-ons), guest/occupancy/comments snapshots and cancellation refund.

## Booking and inventory

Round each nightly base after the rate multiplier; then apply the best discount and round to pence. Sum all room nights and selected add-ons. Booking rechecks capacity, stock, guest fields and expected total. Confirmed bookings consume overlapping inventory; cancelled bookings release it. Hotel/injection operations for one identity share a process-local lock.

Booking request IDs are idempotent; replay with a different total is rejected. Refunds use the stored policy, not later catalog edits. Free cancellation is strictly before `arrival midnight UTC - noticeDays`; at/after cutoff the room penalty applies. Refundable add-ons are refunded independently.

## Validation and limitations

`src/lib/hotel-schema.ts` validates complete injected/merged state before mutation: IDs/references, dates, amounts, capacity, known fields and local image paths. Put private evaluator fields outside `data.hotel`; unknown hotel fields are rejected. Schema-v1 states are not silently migrated: use a new identity or explicitly inject v2.

Refresh preserves saved state; restart or 12-hour inactivity clears it. No database persistence, cross-site inventory, real payments/login, proof uploads or task optimizer/evaluator. Control-plane APIs are unauthenticated: bind loopback only.

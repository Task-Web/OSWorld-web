# Local API

GET /api/hotel returns {hotel}. POST /api/hotel accepts {action, payload}. Query ?cookie=ID overrides and sets the cookie; the page consumes this once and removes it from the address bar.

Actions: stay, special, currency, room, rate, customize, guest, navigate, filters, consent, book, cancel. See src/lib/hotel.ts and docs/STATE.md. Invalid JSON returns 400; invalid fields/actions/state return 422. Hotel and generic state operations for one identity share a process-local lock. Unrelated evaluator state is preserved but never returned.

## Trusted setup and evaluation

`PUT /api/state?cookie=ID` accepts `{data:{hotel:...},note?,meta?}`. `PATCH` validates the merged hotel before saving; arrays replace, objects merge. `GET` returns `{user_id,state}` for evaluation readback. `DELETE` resets the identity's state/files. Hotel fields use schemaVersion 2. Invalid injection returns a field-oriented 422 error with no partial save. Use full PUT on a fresh identity for reproducible setup; never reuse a live attempt cookie to inject another scenario.

The browser only calls `/api/hotel` and the narrow integrity API. No generic state editor is exposed, and private evaluator fields outside the hotel object never enter feature responses.

POST /api/integrity/developer-tools records the inherited integrity flag and returns only {ok:true}.

Inherited /api/state, /api/files, /api/info and /health remain for server/evaluator compatibility. No state editor/documentation UI exists. The control plane is not authenticated; keep local and do not expose to untrusted networks.
# Group-stay product API

`GET /api/group-stays` returns only `{group}` (catalog, draft, orders) and seeds
the synthetic default catalog for a fresh identity. Cookie scoping and query
override follow the base contract. `POST /api/group-stays` accepts these strict
actions; unknown fields/actions return 422, malformed JSON 400:

- `{action: "draft", selection}` saves an incomplete typed reservation draft.
- `{action: "quote", selection}` validates and returns `{quote}` without booking.
- `{action: "confirm", selection, requestId, expectedTotal}` rechecks stock and
  price, saves one idempotent order, clears the draft, returns `{group, order}`.
- `{action: "cancel", id}` records policy-based refund and returns `{group, order}`.

`selection = {hotelId, rooms: [{roomId, discountId, extraBed, guests}]}`.
Guests carry `name, birthDate, arrival, departure, breakfastDates` and optional
`credential: {type: "veteran", reference, validUntil}`. No product action accepts
catalog prices, clock changes or evaluator fields. Trusted local setup injects
`fixtures/group-stays.json` via the existing control-plane PUT, then reads back.
The browser uses only the feature API. This is local-only, unauthenticated mock
infrastructure; do not expose its control plane on a public host.

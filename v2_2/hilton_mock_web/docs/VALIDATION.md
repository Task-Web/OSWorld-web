# Local verification — 2026-10-06

## Group-stay development revision

- `npm run test:run`: **85 tests across 12 files passed**; TypeScript and production
  build passed. Existing image/Browserslist advisories remain.
- PUT the empty `fixtures/group-stays.json` catalog into a fresh local identity
  `northbridge-group-ui-20261006-02`; GET readback matched. No traveller draft,
  assignment or solution was injected.
- Through Chrome UI, selected four rooms, entered all eight synthetic travellers,
  set Mia's arrival to May 15, selected individual breakfast mornings, selected
  senior eligibility for the accessible twin and veteran eligibility for Daniel's
  double, then entered the synthetic veteran reference/expiry.
- UI quote and independent control-plane readback agreed: **GBP 4,213.50**, eight
  travellers, 23 breakfast servings, discounts GBP 144.00 and GBP 139.50 on only
  the corresponding rooms. Mia's saved breakfasts were May 16 and 17 only.
- Confirmed via UI, refreshed and verified one persisted order. Cancelled via UI;
  UI and backend agreed on **GBP 2,265.00 refunded / GBP 1,948.50 retained**, using
  the immutable refundable accessible/family room + breakfast charges. No duplicate
  order was created. Screenshots: `references/local-validation/northbridge-group-confirmed.png`
  and `northbridge-group-cancelled.png`.
- Offline cases cover expired/wrong-room eligibility, partial qualifying stays,
  child supervision, child-bed age restrictions/charges, invalid breakfasts,
  duplicate guests, stock, exact BST/UTC refund boundary, stale totals, idempotent
  confirmation/cancellation, snapshots, invalid injection, cookie isolation and
  queued draft/confirmation UI behavior.
- Fixed a verified page-identity defect: the old browser constant defaulted to
  `user_id` while the server used `northbridge_user_id`. Both now share the same
  build-time public cookie configuration. Rebuilt and verified that UI changes
  land under the explicitly injected identity. Native date inputs also save on
  blur; browser checks confirmed stored dates, not just rendered input values.
- Static browser bundles contain no `/api/state` or `state-manage` paths;
  `/state-manage` returns 404. Existing single-property tests remain passing.

This is a **local application functional smoke**, not an agent trajectory, formal
score or verified cross-site optimum. Direct-site prices/discounts are candidate
configuration. StayGo, a finalized three-channel matrix and independent credential/
task evaluation remain separate work. No deployment, commit or push occurred.

## State-driven Northbridge revision

- `npm run lint`: passed. `npm run test:run`: **59 tests passed across 8 files**. `npm run build`: passed; existing local-image advisory remains.
- Injected two complete schema-v2 fixtures into distinct local identities, then used Chrome UI (not backend action calls) for both complete reservation flows.
- City fixture: nightly GBP 100 / 120 / 140, Flexible Rate, GBP 25 add-on; confirmation and independent state readback both **GBP 385.00**.
- Limited-suite fixture: king room visibly sold out, one suite available, senior eligibility 20%, breakfast rate and GBP 180 add-on; confirmation/readback both **GBP 1,035.60**. Cancellation showed and recorded the full refund at the injected scenario date.
- Backend tests additionally cover stock exhaustion, repeated-room selection, missing dates, promo/rate restrictions, non-stacking discounts, cutoff/non-refundable cancellation, immutable price/policy snapshots, invalid injection, metadata preservation, cookie isolation and concurrent writes.
- Fixed a UI race where blur-triggered saving could disable the booking button before its click. A delayed-save regression test and a fresh browser check both confirm one-click submission and one order. Cancellation now navigates to Your Stays rather than retaining a misleading confirmation heading.
- Screenshots: `references/local-validation/northbridge-*.png`. Independent full state readbacks: `northbridge-city-ui-20261006-readback.json` and `northbridge-suite-ui-20261006-readback.json` in that directory. All test guests are fictional.
- The local in-memory process was restarted for the final build; preserved UI readbacks were restored, with fresh `northbridge-preview` and `northbridge-preview-suite` identities for user review.

No deployment, Git push, cross-site integration or formal agent/evaluator run. Third-party visual assets remain local research references, not newly licensed assets. The inherited dependency tree reports npm audit findings (33 on this install); this revision is **not** an internet-facing security hardening pass. Authentication, persistence, dependency remediation and asset rights must be addressed before deployment.

## Earlier layout-only prototype (historical)

## Automated

- Vitest: 6 files, **40 tests passed**.
- Next.js production build: passed, including TypeScript and ESLint checks. One advisory warning remains for ordinary local `<img>` elements.
- Tests cover invalid dates/fields, occupancy/capacity, per-room member pricing, extras, partial guest updates, stale totals, booking idempotency/cancellation, API isolation/concurrency and component navigation.

## Browser checks

Using Chrome on localhost:3101:

- Changed arrival/departure through the dual calendar; added a second room and adjusted adult count.
- Compared two rooms and selected separate room/rate combinations; verified distinct member/standard nightly amounts in the summary.
- On the final build, selected King Guest Room / Breakfast Included Honors; added early check-in and a request. Total: GBP 1,458.70 (sample prices).
- Entered fictional guest details, reloaded, and confirmed the values/selections remained. Submitted a **local simulated** reservation, then cancelled it and verified `cancelled` in the UI.
- Navigated hotel information, location, dining and rooms; filtered Executive rooms and checked their local images loaded.
- Filtered offers to Kids and family and saw one Breakfast Included card. Filtered the gallery, opened the lightbox and advanced an image.
- Saved screenshots in `references/local-validation/`; left the local home page open for review.

No real booking, login, payment, deployment or Git push occurred. This is website-prototype verification, not an agent task score. Mobile breakpoints exist but have not received a full device-matrix review.

## Local development pitfall

macOS marked some Desktop dependency files `compressed,dataless`, causing delayed/empty reads and a failed rebuild. Dependencies were reinstalled outside the cloud-managed Desktop at `~/.cache/osworld-web/hilton-mock-20261006/node_modules`, with a local symlink. Old generated directories remain recoverable under ignored `node_modules.offloaded-20261006` and `.next.offloaded-20261006`; they are excluded from source/test discovery. No unrelated files were removed.

The preview retains only in-memory state. Restarting its process clears test reservations.

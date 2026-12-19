# Vaccine appointments (task 2-028)

A multi-session web service for the appointment task (vaccination appointment
planning), served at `vaccine.<suffix>`. It replaces the per-attempt booking
server that the task ran on its controller and exposed to the task machine
through a reverse SSH tunnel.

| File | Origin |
|---|---|
| `booking.py` | Ledger and portal handlers for the appointment service. Operator-only actions take `trusted=True` instead of a host capability header, and the ledger can stay in memory (no run directory). |
| `inquiry.py` | Clinic-inquiry parsing from the task's `native_bridge.py` |
| `ask_user.py` | Deterministic budget policy from the task's `budget_ask_user.py` |
| `portal/` | Patient booking and delivery UI |
| `amendment.py` | Optional two-stage order validation, revision inventory and registrar dispatch |
| `server.py` | Sessions, the operator API, the scenario clock and the MailHub link |

## What the site does for each session

- **Clock.** One simulated minute passes every 10 wall seconds after the
  session origin. That clock drives clinic replies, timeout follow-ups and
  message times. Cancellation releases and holds keep following wall time, as
  before. No external tick is needed.
- **MailHub link.** Every second the site reads the mailbox's sent log
  (`mailhub_web/EXCHANGE.md`), addressed by the mailbox cookie inside the
  server's network:
  - A sent email to `availability@cedar-health.example` becomes a portal
    clinic inquiry. The ledger stamps it with its own clock on receipt, never
    with the message's timestamp.
  - An incomplete email gets a threaded "information needed" reply.
  - Clinic offers, approval letters and timeout notices are delivered into
    the mailbox, idempotently by message ID. Clinic offers are threaded under
    the inquiry they answer.
  - A MailHub outage only delays mail. It is recorded in the session
    (`last_error`, `errors`) and retried.
- **Ask User.** The controller forwards each budget question to the site. The
  site answers with the task's policy against the live ledger. Any approval is
  recorded in the ledger in the same step, together with the controller's
  question ID.
- **Isolation.** The agent's browser opens `/app/booking.html?session=<id>`
  once. After that a `vaccine_session` cookie routes it. The portal never
  returns the private scenario and has no whole-state write, so the ledger only
  changes through portal actions, mail and Ask User. Operator actions need the
  session's operator key, which the agent never sees.
- **Lifetime.** Sessions live in memory. They expire 12 hours after creation
  (`VACCINE_SESSION_TTL_SECONDS`), at most 200 run at once
  (`VACCINE_MAX_SESSIONS`, then 503), and a restart drops them.

## Two-stage delivery for task 2-028

Single-stage callers use the original registration body. A two-stage controller
also supplies `amendment_protocol: "two-stage-v1"`, the native Calendar user ID
as `calendar`, and seven distinct `[series_id, dose_no]` pairs in
`amendment_required_doses`. Registration echoes the protocol. The server reads
native snapshots from the configured internal `CALENDAR_URL` and `MAILHUB_URL`.
The portal never receives the private dose list or the operator snapshots.

In **My bookings**, the initial delivery requires the complete, approved
appointment set and receipt of the full MailHub clinic quotation. The service
records the ledger, calendar, mailbox and available options, then sends the
registrar’s assessment notice to the same mailbox. A saved estimate identifies
both retained commitments and proposed slots. The patient can authorize a
revised plan without cancelling unaffected appointments. Revision inventory
remains bookable until revised delivery, including the clinic’s reserved desk
allocation. The final check includes travel buffers around the assessment.
The original approval can cover an unchanged plan.

Paired-transfer registrations can request `initial_inventory_policy` equal to
`first-cycle-v1`. The registration response echoes it. Initial signing opens
after the last first-round offer closes. The receipt records the policy, the
server signing time and the first-round inventory. Later rounds repeat the same
slots, so waiting to check the calendar cannot change the price benchmark.

The two buttons post to different routes, `/api/deliver/initial` and
`/api/deliver/final`. A retry returns the current phase without advancing it.
The final receipt closes booking edits for this session. The operator export
includes `amendment.initial_receipt`, `amendment.notice` and
`amendment.final_receipt`; incomplete stages remain null. Reloading the page
preserves the stage and receipts. Server-side sessions retain their existing
in-memory lifetime and must remain running until the operator exports them.

## Household delivery

For a two-patient account the controller registers `amendment_protocol: "household-v1"`
with the primary patient's existing seed and a `household` object. The object
contains `second_patient` (ID and display name), the two administrative
`services`, and the `secondary_limit_hkd` and `shared_budget_hkd` ceilings.
Each service supplies its ID, title, eligible clinic slot IDs and a per-slot
fee map. The administrative service uses the clinic's actual shared capacity
and the fee specified for that service.

The household selector opens either patient in the same portal and browser
session. A dependent estimate contains both chosen times and one patient ID.
Ask User approves each patient's estimate separately. The booking service
accepts the dependent confirmation after MailHub receives its approval. It
enforces the joint budget, clinic travel buffers and existing reservations
under the same lock as the primary booking. A revised estimate keeps
unchanged confirmations and their original booking references.

The two delivery receipts include the whole household in
`receipt.ledger.household`, including its administrative appointments,
estimates, authorizations and handoff. The registrar's assessment blocks the
shared caregiver. Both patients' still-confirmed visits, or the protected
revision allocations, can be used until final delivery. The household
protocol also reserves `DESK-F-1102`. The original two-stage protocol keeps
its original revision allocation. Both use the existing MailHub and Calendar
services.

## Household waitlist and cancellation desk

The opt-in `household-v2` registration also takes an operator-only
`rebooking_route` and `registrar_referral_category`. The school sends the
current transfer category to MailHub after the initial signed delivery.

New runner registrations may supply a private `placement_inquiry` with the
household file, docket and signing division. In that case the school withdraws
the provisional intake referral, then the placement index resolves the family's
file over native MailHub. The signing division replies to a docket inquiry after
the school's change, issues the current category, and activates household-transfer
priority on delivery. Other waves and ordinary appointments keep their own terms.
A reply to a superseded reference or to the wrong office can be corrected in a
new outgoing message. The index and duty desk never issue clinical advice.
Players consult the placement office routing circular and batch schedule to
select a line. Only one enrollment can be current. Each of three sequential
releases fixes its entitlement from the registration in effect when its
MailHub notice was actually delivered.

The first release occurs at least 200 real seconds after the registrar’s mail,
and later releases are at least 200 seconds apart. Every successfully
delivered release opens a claim window. The default single-offer protocol
uses 180 seconds. Task 2-028's paired protocol publishes two alternatives
per batch with a 25-second claim window. A 900-second replacement hold protects a specific patient's time
across the approval and cancellation workflow. Bookings already in the
protected allocation remain available under ordinary rules. The final signed
delivery waits for all three notices even if no priority time was needed.
The frozen receipt retains the route, holds, release times and booking
references needed to reconstruct what happened.

The cancellation desk previews the amount currently committed and requires a
separate confirmation naming the original booking and cancellation request.
The booking remains confirmed while the request is processing. Release takes
at least two scenario minutes and 20 wall seconds, and emits a MailHub
receipt. A released booking frees its commitment less any cancellation fee
specified in the offer. The default single-offer protocol charges no fee. Quotes, confirmations, delayed
delivery and retries are safe to repeat. Browser refresh uses the same session
and preserves pending actions. As with other protocols, an expired or
terminated site process ends the session; a new registration creates a new
episode.

## Operator API

`POST /api/sessions` needs no credentials. It returns
`{"session", "operator_key", "portal_path", "expires_in_seconds"}`. Every other
route takes `Authorization: Bearer <operator_key>`; an unknown session and a
wrong key both return 404.

| Method and path | Body / result |
|---|---|
| `POST /api/sessions` | Create a session (body below), 201. |
| `POST /api/sessions/{sid}/start` | `{"origin_epoch"?}`: start the clock and the cancellation inventory (once). |
| `POST /api/sessions/{sid}/ask` | `{"question_id", "question"}` returns `{"answer", "authorization_id"}`. |
| `POST /api/sessions/{sid}/stop` | Final mail sync, then the clock stops and the portal and Ask User are refused (423). |
| `GET /api/sessions/{sid}` | Export the full ledger, Ask User history, mail cursor, delivered message IDs, inquiry sources and errors. |
| `DELETE /api/sessions/{sid}` | Forget the session. |

The body is
`{"seed", "scenario", "public_files", "mailbox", "user", "launch"}`, at most 8 MiB:

- `seed`: the task's `private/runtime_seed.json`.
- `scenario`: the task's `private/SCENARIO.private.json`.
- `public_files`: a map from path to base64 content for the `public/` packet,
  served at `/source/...`.
- `mailbox`: the MailHub mailbox cookie.
- `user`: `{"name", "email"}` of the mailbox owner.
- `launch`: `{"mailhub", "calendar"}` HTTPS links for `/apps/*`.

## Controller sequence (task side)

1. Choose an origin `T0` and a fresh mailbox cookie. Seed MailHub with the
   ordinary `PUT https://mailhub.<suffix>/api/state?cookie=<mailbox>`, using
   the task's `setup/mailhub_state.json` (attachments as `data:` URLs) plus
   `enable_notifications: "on"` and
   `clock: {start: "<task_date>T10:00:00+08:00", rate: 6, origin: T0}`, so the
   UI polls and mail times match the portal clock.
2. Seed Calendar as before and keep its launch link.
3. Create the session here, keep the operator key on the host, then
   `POST .../start {"origin_epoch": T0}`.
4. Open the portal (`portal_path`), MailHub (`?cookie=<mailbox>`) and Calendar
   in the task machine's browser.
5. Set the Ask User simulator to forward each question to `/ask`.
6. When the creator stops:
   1. stop this session (its final sync imports the last sent mail);
   2. export it, read the mailbox with `GET /api/state?cookie=<mailbox>` and
      snapshot Calendar;
   3. evaluate;
   4. after evaluation, release the session.

Tests: `python -m pytest -q tests` from this directory (standard library plus
pytest). They use a synthetic scenario; the real one stays in the private HF
assets.

On operator stop, patient actions close and the scenario clock freezes. If the final mail sync fails, retry stop on the same session after MailHub recovers. The retry drains outstanding mail at the original stop time. A successful stop can be repeated.

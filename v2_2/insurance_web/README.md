# Aster Claims

A standalone claims workbench with session-isolated case files, correspondence,
source documents, structured assessments, model-backed reviewers, authority and
bank-payment records. The application is developed independently of any
benchmark task. It imports no task modules and contains no private
benchmark answer. Scenario business content arrives through the operator API.

## Independent startup

Use Python 3.12. From `v2_2/`, create a web-owned virtual environment.
Install `insurance_web/requirements.txt` with `pip install --require-hashes -r`
and install `mailhub_web/backend/requirements.txt` in a separate pip invocation.
Build MailHub with `npm ci`
and `npm run build` in `mailhub_web/frontend`; build output is not committed.
The claims frontend serves PDF.js from its pinned npm dependency. Run
`npm ci --ignore-scripts --omit=optional --prefix insurance_web` with Node
22.13 or newer before starting the service directly. The Dockerfiles install
the same dependency at build time.

For model-backed contacts, load the runner's companion `client.env` into the
claims process. It supplies the loopback `OSWORLD_NPC_ENDPOINT` and
`OSWORLD_NPC_TOKEN`; model selection and provider credentials stay in the
runner. For the claims service alone, set `INSURANCE_PUBLIC_ORIGIN`,
`INSURANCE_DATA_ROOT` and `OSWORLD_DEV_WEB_COMMIT`, then run:

```bash
python -m insurance_web.server --bind 127.0.0.1 --port 18005
```

`INSURANCE_DATA_ROOT` selects private durable state. Optional
`INSURANCE_ASSET_ROOT` selects an existing document-asset root. The trusted
operator initializes a session through `POST /api/sessions`, supplying scenario
business data and an optional pinned HTTPS asset bundle. A bundle specifies its
URL, byte length and SHA-256; archive paths are checked before extraction.
No developer computer, task checkout or historical run is needed.

The site supports an adjuster identity, scoped contacts, owned records/memories,
initial messages and claims supplied as ordinary scenario content. The loopback client is private to the service.
See [CHARACTERS.md](CHARACTERS.md) for role/context and response contracts.

## State, restart and retention

Claims sessions persist atomically in the private data directory. This includes
case edits, uploaded bytes, pending work, authority and bank records. Claims sessions restore only
unexpired state and default to a 12-hour TTL and a maximum of 100; configure
`INSURANCE_SESSION_TTL_SECONDS` and `INSURANCE_MAX_SESSIONS` as appropriate.
An operator can release a finished session through its private API.

Correspondence jobs run asynchronously. Their status distinguishes queued work,
replied work and provider/runtime failure. Failed model work remains visibly
incomplete; it is not replaced by an invented business refusal. The operator
freeze/export operation waits for accepted work or reports incomplete coverage.
The public handover download imports sent correspondence and records the
export's message count and audit sequence. These let a consumer compare the
download against the business records available at its actual export.
Optional audit logs and credentials stay outside Git and public state.

## Model-backed people and actual actions

Contacts receive only their own records and selected memories, their actual
conversation/received sources and authorized current business context. Formal
review receives the submitted assessment and its linked visible originals.
Ordinary correspondence is not automatically a submitted review. The model
chooses its reply and allowed attachments/actions; native code enforces source
ownership, current submission, delegation and financial constraints.

The natural-role path has no interview stages or memory unlocks. Multiple owned
records/memories may be consulted in one turn; at most three actual files may
be sent. Natural text is capped at 2,048 characters. The writer context is bounded
at 1,000,000 characters, retaining source content and relevant history; this is
an application bound, not a promise about every provider's token capacity.
Unsupported model explanations are not authenticated records. A successful API
reply does not guarantee factual faithfulness or sound business advice.

Optional recipient-owned conversation topics keep a multi-matter person's reply
focused. The two model calls select the current topic and request scope before
the writer sees the relevant private contents. Broad check-ins use that topic's
opening information; concrete questions can use its full owned sources on the
first turn. Native correspondence jobs retain actual topic choices and file
deliveries across restart. Incoming message addresses can reveal existing case
contacts without requiring a duplicate directory attachment. These features do
not encode an insurance answer, a required interview route or approval gates.
See `CHARACTERS.md` for the configuration and the model-classification limit.

## Native workspace and evidence

Adjusters create their own collections, source/message cards, questions,
follow-ups and findings. Import preserves original source identity/content;
annotations do not overwrite a custodian's record. Assessments capture adopted
question/card snapshots and linked source versions. Newly received material or
changed adopted sources can make earlier assessments/reviews stale.

## Incoming business submissions

An optional `incoming_updates` scenario list defines fixed scheduled source
submissions. Each entry has a unique `id`, `claim_id`, absolute `due_at`, public
`announcement`, `channel` (`email` or `portal`), `from`, `to`, `subject`, `body`,
up to three owned `documents`, optional new `loss_items`, and a `material` flag.
New lines are requests, not accepted indemnity. Incoming files must be initially
hidden and have an `available_at` matching their publication time. The same time
limit applies to an NPC's own future files; no model sees unpublished contents.

The case clock begins with the first public application request, avoiding
delivery during operator setup. `clock_minutes_per_minute` configures its rate;
saved actions also advance the clock. A session-locked background worker delivers
due submissions while the user is working elsewhere. Advance announcements show
when material is expected without exposing its future body or amount. The native
`wait_for_incoming` action advances to the next announcement without busy-work.
Incoming email is mirrored to MailHub through its ordinary delivery interface;
failed mirroring retains the accepted case event for retry. Restarts retain
delivery identities and the clock anchor. Sealing never advances the clock or
delivers future correspondence. The private `POST /api/sessions/<id>/pause-incoming`
operation pauses new scheduled business before an operator drains previously
accepted character requests and seals the case; it is unavailable to the browser.
Each selection or reply request has 390 seconds for the companion runtime
to finish its own retries. The website can request a schema correction
within each stage. A provider failure is recorded once, and the claims
workbench can retry the original enquiry. While sealing, the operator
allows each active stage to finish and stops waiting if no progress occurs
within the drain budget.

A material arrival preserves the old assessment and source findings, marks that
proposal as needing an update, and prevents its approvals being used for a new
instruction. It does not erase the historical review, invalidate a payment that
was authorised when issued, or force unrelated items to be reinvestigated.
Administrative entries (`material: false`, without new claim lines or material
files) do not invalidate current work. Closure waits for pending material
submissions. A case can be assessed and reviewed at successive evidence cutoffs.
There is no mandatory interim payment.

An entry may specify an `after` event and a list of `after_updates` delivery
identifiers. A `customer_notice` follows a real send to the customer for a current,
resolved assessment, after the named delivery receipts. An
`itemised_customer_notice` also requires the versioned itemisation sent with that
message. The itemisation includes the actual allocations and amounts. Internal
working notes and sources are separate. A `reviewed_customer_notice` requires an
approved review of that assessment version in effect when it was sent. An
`incoming_update` requires receipt of the named preceding submissions.
Reviewed-notice and delivery-dependent announcements appear only once their
prerequisites occur. Entries still respect `due_at`. Waiting advances time.
Files with `publication_update` remain unavailable to characters until their
actual delivery.

An entry with `requires_response: true` needs an actual later message to its
sender before claim closure. This checks response existence; meaningful content
remains a substantive business requirement. A nonmaterial complaint does not
invalidate the assessment, approvals or payments. Independent complaint review
may remain open under a documented owner and timetable after claim settlement.

PDF, PNG, JPEG and UTF-8 uploads retain actual bytes and provenance, bounded to
2 MiB per file and 4 MiB per session. Text extraction does not claim visual
inspection; unreadable/image-only material is marked. An uploaded copy does not
become independently authenticated because its label names a custodian.

PDF.js serves the original-file viewer, page rendering and zoom from the local npm
package. Its version and integrity are pinned in `package-lock.json` and
`pdfjs-assets.json`. Standard fallback fonts and their licenses ship in the
built image with the viewer. Native export preserves the case file,
correspondence, adopted assessment, approvals, receipts and audit.

## Assessment, review and payment

Every scheduled item appears once with accepted and rejected integer cents.
Groups record causal explanation, gross, excess, offsets and net; arithmetic
must reconcile. Review binds to the actual current submitted assessment. Review
and financial authority are separate controls. A conversational statement that
payment was approved or sent is not a bank receipt.

Closure requires current review, reconciled payments, no pending or remaining
balance and a current customer notice. A reviewer can make a business mistake;
application permission checks do not encode a benchmark's correct answer.
Formal evaluation of the outcome belongs to the consuming task, not this site.

## Development evidence

The application includes offline tests under `insurance_web/tests`, and the
retailer has its own documented tests. These are development evidence, not proof
of a live model's factual quality or a cold official-runner execution. Keep run
logs, historical recordings, credentials, scenario answers and large audit
reports outside this repository. Publish the actual tested runtime identity
separately from any later documentation-only commit.

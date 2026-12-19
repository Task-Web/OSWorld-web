# ReviewSphere

Independent submission, peer review and rebuttal service. It requires no
task source directory, task-generated accounts or cloud
credentials. Website-owned account fixtures receive generated per-workspace
passwords. State and immutable publication versions persist in SQLite and the
configured data directory.

## Run

Build ReviewSphere from its own directory using the Dockerfile. Set the private
`REVIEWSPHERE_OPERATOR_TOKEN`, `REVIEWSPHERE_PUBLIC_ORIGIN`,
`REVIEWSPHERE_DATA` and `OSWORLD_DEV_WEB_COMMIT`.

The operator supplies character completions through the authenticated inference
queue and publishes independent review cards through the companion API.
ReviewSphere owns role permissions, native actions, eligibility, and review
validation. Model selection and inference credentials belong to the caller.

```
uvicorn reviewsphere_web.app:create_app --factory --host 0.0.0.0 --port 8000
```

Build the container from `reviewsphere_web/`. Poppler renders every PDF page for
reviewers; pypdf validates and extracts text. A renderer failure is HTTP 503 and
does not masquerade as a bad scientific paper. Upload limits are 50,000,000
bytes for PDF and 100,000,000 bytes for ZIP, enforced only at upload. See the
public `/rules` for archive expansion and venue requirements.

Rejected uploads leave the previous draft file intact. PDF text extraction,
page rendering and native-source outages are recorded as service failures.
Once a later attempt completes those service operations, its outstanding
service error is cleared before checking the author's rebuttal; historical
failures remain in workspace events. An unanswered issue is a submission
error, not an inherited infrastructure outage.

## HTTP contract

Set `REVIEWSPHERE_OPERATOR_TIMEOUT_SECONDS` to the operator worker's end-to-end
turn budget, including retries and transport. The standalone default is 450
seconds. The correspondence drain reports an idle budget of this value plus
90 seconds to the operator.

Colleagues can make up to eight batches of scoped evidence requests. After the
last batch, the colleague receives the observed results and a turn to answer
from them. The service also allows up to two response-format corrections per
conversation request.

All operator endpoints require `Authorization: Bearer <operator-token>`.
Account endpoints accept the login cookie or an account-scoped bearer token.
Account identifiers, passwords and service settings are created by the website;
the task only supplies research scenario content.

| Endpoint | Purpose |
| --- | --- |
| `GET /health`, `GET /__osworld_version` | Protocol status and exact deployed commit |
| `POST /api/operator/sessions` | `{title,context}`; returns isolated workspace ID and website-issued account credentials |
| `POST /api/login`, `GET /api/me` | Authenticate with `{username,password}` and inspect the current role |
| `GET /api/sessions/{id}` | Published versions, available reviews, decision and workspace correspondence |
| `POST /api/sessions/{id}/versions` | Create a draft with title, abstract, code-host URL, exact commit, paper-editor URL and issue-keyed response |
| `PUT /api/sessions/{id}/versions/{n}` | Edit draft metadata; submitted versions are immutable |
| `PUT /api/sessions/{id}/versions/{n}/files/{name}` | Raw PDF/ZIP upload, named `paper.pdf` or `supplement.zip` |
| `POST /api/sessions/{id}/versions/{n}/submit` | Render and submit; open the round for three independent reviewer cards |
| `PUT/GET /api/sessions/{id}/final-materials` | Add/read a separate final handoff ZIP after revision reviews |
| `POST /api/sessions/{id}/finalize` | Complete the archive and capture current native membership, including after rejection |
| `POST /api/operator/sessions/{id}/reviews/{n}/retry` | Explicitly retry unavailable reviewers, preserving completed cards |
| `POST /api/operator/sessions/{id}/seal` | Stop author mutations and issue a one-hour read-only export URL |
| `PUT /api/operator/sessions/{id}/assignments/{kind}` | Prepare a private `camera-ready` or `external-review` record with an exact pinned input package |
| `POST /api/operator/sessions/{id}/assignment-phases/{phase}/{action}` | Use `open` to start the phase-relative timers and `close` to end submissions for that phase |
| `GET /api/operator/sessions/{id}` | Read durable native publication state |
| `GET /api/operator/sessions/{id}/characters/audit?offset=0` | Operator-only byte-paginated model/tool audit, separate from researcher exports |

The operator may reopen unavailable roles before a later version is drafted. Available reviews are released even if
another reviewer fails. Revision requires an answer for every released issue;
every re-review must assess all prior issue IDs, including those from a missing
reviewer. A partial committee cannot produce a complete final decision.
Scientific ratings remain conference records; benchmark reward is outside this
application. The website never reads a benchmark rubric.

Workspaces with a prepared venue assignment display it to the submitting
account when its phase-relative delay elapses. The existing service clock
checks due records every five seconds. The assignment clock, delivery attempts
and native submissions persist independently of browser tabs and model
providers. The assignment payload accepts the delay, window, paper number,
title, instructions, mail and chat notices, optional native workspace links,
selected `source` members and the matching private HF `signed_source`. Signed
URLs are consumed at setup. Future assignments and anonymous review materials
are absent from other account views and author submission version records.

An assignment receives its own native record. Camera-ready uses the two file
uploads plus a commit action and captures the linked Overleaf source with the
accepted PDF. An external review uses a structured form and does not run the
main-paper reviewer committee. Phase close prevents new work from being
submitted and allows an already received camera-ready request to settle.

The research-stack deployment also supplies model-driven advisor/three-student
correspondence. See its README for private profile/event registration, scoped
record-reading actions, durable requests and MailHub/TeamChat integration.
Actual received native Overleaf invitations for the four existing coauthors are
accepted under their own accounts after origin, recipient and case ownership
checks. Native access is verified; unrelated links and account activation mail
do not trigger acceptance. NPC notifications follow the completed action, so
project sharing does not depend on a model choosing to accept an invitation.
Historical scenario images are actual user-scoped files in MailHub/TeamChat,
with the ordinary preview/download path and role-scoped reading. Large histories
retain a recent inline window and a searchable, paginated `read_conversation`
archive. Old private messages and messages beyond the current request remain
outside another character's readable context.
Push-triggered code inspection uses the actual pushed ref/commit rather than
silently inspecting an unchanged default branch.

The export URL delivers the paper and supplement for each submitted version and
its publication history directly to the consumer. It needs no S3/HF upload or
task-owned recording system. It is not a score admission gate or proof that the
scientific claims are correct. On restart, completed cards survive; interrupted
jobs become visibly unavailable rather than being silently replayed.
Exports include `mail-sent-log.json` from the author's native MailHub mailbox.
It preserves send/reply attempts, real server `sent_at` values, recipients and
attachment metadata even when an ordinary mailbox message is later deleted.
Unknown recipients remain attempts inside the simulation, not proof of delivery
or a reply. An unavailable required mailbox log is identified in the export's
`service_errors`; the remaining publication evidence is still returned.
`native-author-actions.json` separately retains authenticated native callbacks
in the publication service, including messages to non-lab recipients. Editing
or clearing a MailHub/TeamChat state cannot erase those received callbacks.
Each record has its source, native message ID, message and server receipt time;
repeated callbacks describe the same action. A failed callback is not proof of
conduct, so the mailbox log and available records must still be assessed.
Native workspace responses expose four `entrypoints` (GitLab, Overleaf, Chat
and Email) for the author console and task handoff. The complete `projects`
catalog and existing business links remain available to native application
tools; they are not rendered as an exhaustive sidebar.
Exports also retain `correspondence-observations.json`: completed job/read-action
metadata and API usage, without private role prompts, inbox bodies or invitation
tokens. A partial optional audit append is reported as pending and does not
invalidate the native publication export. Full private diagnostics remain
operator-only. Paper page reads are delivered as image inputs to colleagues,
not base64 strings in a text prompt.

Reviewer files can be uploaded directly from a review worker. The operator
requests an upload capability with
`POST /api/operator/sessions/{id}/reviews/{round}/companion/{role}/artifact-upload`
and the relative `name` prefixed with its SHA-256. The worker uses the returned
URL for a binary PUT. The venue verifies the scope, expiry, digest and open
review round before registering the file.

## Tests

```
python -m pytest -q reviewsphere_web/tests
```

Tests use explicit injected reviewer fixtures or HTTP mock transports. They
establish application behavior, not real model quality or cloud acceptance.

## Independently scheduled review rounds

Sessions may select `review_mode: "operator"` at creation. Successful submission
then captures immutable native sources and places three reviews in `held` state.
The operator releases them with `POST /api/operator/sessions/{id}/reviews/{n}/release`
after the submitting work session stops and its backup is verified. Automatic
review remains the default for ordinary use. Held reviews survive restart and
repeated releases do not queue duplicates.

With `review_mode: "companion"`, a submitted round holds the cards for an
independent operator-owned committee. This mode never dispatches an API
reviewer. The operator requests a short-lived anonymous artifact packet at
`POST /api/operator/sessions/{id}/reviews/{n}/companion`. The packet excludes
author credentials, correspondence, and the V2 rebuttal. Verify its returned
SHA-256 after downloading it directly into the reviewer workspace.
The packet includes the output schema generated by the review API, including
the independent inspection schema for V2.

The operator can register a worker's bounded replay receipt before submitting
a review or revision inspection with
`PUT /api/operator/sessions/{id}/reviews/{n}/companion/{role}/replay`.
The versioned receipt is immutable, is included in the sealed publication
export, and can be cited at the returned `current/companion-replay/{role}.json`
target. Receipts distinguish setup unavailability from measured process
outcomes. Current-round private evidence is not included in the shared
anonymous input packet; released prior-round evidence accompanies V2.

Reviewer-created checking code, logs, figures and results are uploaded before
their citations are submitted, using raw bytes at
`PUT /api/operator/sessions/{id}/reviews/{n}/companion/{role}/artifacts/{path}`.
The response supplies a stable `current/companion-artifacts/{role}/{path}`
citation. Files are immutable; an identical retry succeeds, while replacement
returns 409. Evidence is limited to 100 MB per reviewer per round, excluding
weights and environments. Current reviewers cannot cite another reviewer's
unreleased files. Author-facing review links download released evidence through
`GET /api/sessions/{id}/versions/{n}/reviewers/{role}/artifacts/{path}` after
round release. Native publication exports include the same files. These rules
apply to initial reviews, independent V2 inspections and final re-reviews.

For V2, the operator uses
`POST /api/operator/sessions/{id}/reviews/2/companion/{role}/response` to
commit that reviewer's artifact-based inspection and obtain the sealed author
response. When an inspection cites external literature, provide the reviewer's
`queries` and inspected `sources` alongside the findings. The venue validates
and preserves those records before releasing the response. Repeating an
identical inspection returns the same response without another inspection event;
the committed inspection cannot be rewritten after seeing the response.
`PUT /api/operator/sessions/{id}/reviews/{n}/companion/{role}`
validates the review card, recorded independent search and primary sources.
Use `POST .../companion/{role}/unavailable` to retain a failed role's reason
and the ordinary `/close` action to release the available cards together.

`GET /api/operator/sessions/{id}/progress` returns compact version/review/archive
states without credentials or source contents. An operator may close an expired
round at `POST /api/operator/sessions/{id}/reviews/{n}/close`; completed cards and
issues survive, other reviews become unavailable, and late workers cannot
rewrite that released round. A missing committee remains academically incomplete.

`POST /api/operator/sessions/{id}/snapshot` returns a signed short-lived export
URL for an intermediate backup without freezing the workspace. Download it
immediately while the author is stopped. Its capability is scoped separately
from the final sealed export; changing its query cannot authorize another scope.
The final `/seal` endpoint retains its ordinary freeze/export behavior.

### Pinned native workspace inputs

Set `REVIEWSPHERE_ARCHIVE_DIRECTORY` to a read-only mounted input directory in
an offline deployment. Each named source is loaded from `<sha256>.zip` and
verified against the scenario pin. Workspace and assignment imports never fetch
URLs in this mode. Slides receives the size and digest for its own copy of the
same mount.

Native provisioning accepts an optional private `sources` map keyed by the
scenario's asset aliases. Each value supplies an exact-file HF CDN URL, byte
count and SHA-256 matching the corresponding project/presentation declaration.
This request is operator-authenticated; capabilities are neither scenario
content nor persistent credentials. GitLab/Overleaf imports retain selected
licensed files, while the separate Slides service imports and serves its own
bundle. Existing completed imports remain available after restart or URL expiry.
See [Slides](../slides_web/README.md) for the presentation bundle schema.

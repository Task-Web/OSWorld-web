# Natural application characters

The application owns provider access, role identity, source ownership, actual
consent, correspondence, review and financial actions. It imports no task or
private answer key. An interactive character responds as its own person or office.

## Conversation

Each saved enquiry has two bounded model calls. First the person chooses relevant
owned records and memories to consult from neutral metadata. Several may be read
at once. Then the person receives the permitted actual contents and writes the
reply, choosing up to three real attachments. Only a team leader receives an
eligible review action. Message text is limited to 2048 characters.

There are no interview nodes, prerequisite conversations, memory-unlock lists,
prewritten account blocks, completion receipts or required enquiry order. A
reasonable complete request can succeed immediately. A broad enquiry may get a
focused partial answer or a contextual question. A person may recall their own
experience before a witness or merchant corroborates it. That recollection is
correspondence, not independent verification of the other source.

Roles receive only their own permitted records/memories, their actual received
material and conversation, and their own duties and motives. They do not receive
another custodian's unreleased holdings, evaluator conclusions or a settlement
target. Model output can be mistaken; the application does not certify free prose
as globally factual. Source records remain immutable and authoritative within
their actual scope. A statement that something was attached or approved does not
create that effect.

## Record access and actions

### Scoped conversation topics

An operator may configure `conversation_topics` for a person who handles several
separate matters. Each topic has an `id`, a neutral `label`, owned `record_ids`
and `memory_ids`, and subsets `opening_record_ids` and `opening_memory_ids`.
IDs must belong to that person, and runtime context retains only the current
case's sources. These are source scopes, not an interview graph or a task answer.

The first model call selects one topic, the enquiry scope (`general`, `focused`
or `multi_issue`), and the owned sources to consult. General progress checks or
requests for everything use only opening information. A concrete first enquiry
can consult the full topic immediately, including the person's own experience;
no prior source visit, attachment, turn count or phrase is required. Concrete
questions spanning separate matters receive one focused response and can be
continued normally. Related questions about one transaction can be answered
together. The server validates the selection before providing actual contents.
The scope classification itself remains a model judgment, not a semantic proof.

The writer receives the selected contents, that topic's actual prior exchanges,
the current and immediately preceding exchange context, and sources actually
shared in those exchanges. Prior selections and replies are persisted on the
native correspondence jobs. The next request reconstructs a private dialogue
index from those jobs, including already-sent files. Restart does not reset that
history. Previously spoken prose remains an account, not a fact that can override
the fixed source records. No generated summary changes the source history.

Claimants protect their own interests on open-ended requests while answering
ordinary concrete questions truthfully. Record holders keep requests within
their own remit and explain genuine gaps without inventing procedures. Neither
role is instructed to prepare the adjuster's complete investigation. Reading
several sources within a topic remains supported; three actual attachments and
2048 text characters remain the per-reply bounds.

Contacts already configured in the scenario can also be discovered when their
exact address appears in actual incoming case correspondence. Outgoing guesses
do not reveal a contact. This avoids a document-only directory gate when a
records holder has actually supplied the contact in prose. Discovery does not
grant record consent, authenticate that person's claims or waive source access.

The server checks source ownership, case, maximum attachments and actual limited
consent. An external custodian may need the customer's signed job/order authority;
a purchaser's account may need that purchaser's consent. The person explains that
specific issue in ordinary language. These are privacy permissions, not progress
locks. An optional content-comparison operation genuinely needs the source copy
being compared; it is not a prerequisite to unrelated records or conversation.

Approval requires an actually submitted current assessment and delegated reviewer.
Changed operative assessment versions invalidate prior approval/payment authority.
A native payment needs current financial authority and actual settlement evidence.
The server validates actions independently of persuasive prose or the benchmark
answer. An ordinary question is not an assessment submission.

Accepted outgoing messages are durable before model generation. Generation occurs
outside the case lock. One stage has one bounded schema repair within a 150-second
job budget; actual errors and retries remain in the private audit. Provider or
protocol failure is explicitly incomplete, never silently rendered as a refusal.
Sealing drains outstanding work and prevents late writers. The application does
not use another model to infer interview-state transitions from generated prose.

## Private provider

Load the runner-generated companion `client.env` into the service. The service
uses `OSWORLD_NPC_ENDPOINT` and `OSWORLD_NPC_TOKEN` to call the local NPC
runtime. Configure model, reasoning and authentication using the runner flags.

Remote providers require HTTPS; an explicitly configured HTTP loopback proxy is
allowed for local development. Credentials never enter source, scenarios, browser
state, evidence exports or fixed assets. Four workers and the per-session pending
request limit bound usage. Character generation is separate from Creator/Judge.

A memory has exactly `id`, `claim_id`, `label`, and `body`. It describes only that
person's experience, belief or uncertainty. There is no authored response string
to paste verbatim and no dependency on which files the investigator collected.

A completed dialogue job proves delivery, not responsiveness or truth. Qualify
actual multi-turn enquiries and their native business effects. Preserve outages,
interventions and limitations; a developer's known-answer API journey is not a
blind Creator measurement or cold companion acceptance.

### Equivalent scoped authority

A record's `consent` release policy names the data subject or purchaser and the
actual disclosure scope, not a mandatory source filename. Immutable authority
sources identify their `authorization_issuer`; an optional `authorization_excerpt`
must be an exact complete signed permission extract, including its limitations.
The custodian's existing source-selection stage assesses the actual supplied
signed document, extract, or natively forwarded customer message. The application
verifies source receipt, issuer, case and record ownership at delivery. Scope
interpretation is the custodian model's business judgment, not a deterministic
legal classifier or a scoring oracle.

The communications UI supports **Forward**. The application inserts the complete
original message and the question it answered; it preserves their provenance and
does not forward attachments automatically. Copying a sentence or claiming to
have permission does not create an authenticated customer message. Full claim
forms remain sensitive even if a consent clause within them is valid.

A held record awaiting consent stays explicitly labelled as held. The character
requests the actual missing scope instead of saying its own file is unavailable.
The recipient reasons from its own received conversation, including any supplied
restrictions or withdrawals. Other people's unshared conversations do not become
its knowledge or hidden release prerequisites. This is not a global consent
revocation registry. Existing case, owner, topic, three-attachment, reviewer and
financial-authority boundaries remain in force.

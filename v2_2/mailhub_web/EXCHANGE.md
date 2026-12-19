# Mail exchange

Other services, such as a task's booking site, can exchange mail with a MailHub
mailbox through three small additions to the ordinary cookie API. Nothing new
is configured and no token is involved: a mailbox is addressed by its cookie
(`?cookie=<id>`), exactly like the rest of the API, and everything lives in the
mailbox's in-memory state, under the same TTL and size limits.

- **Scenario clock.** Seed `data.clock` with `PUT /api/state` to stamp mail in
  scenario time instead of server time.
- **Sent log.** Every message the user sends or replies with is appended to
  `data.sent_log` in the same update. Deleting the message later does not
  remove it. Read it with a cursor.
- **Delivery.** `POST /api/mail/deliver` inserts one incoming message without
  replacing the rest of the state, so it never overwrites what the user is
  doing at the same time.

To make the UI pick up delivered mail, seed `enable_notifications: "on"`; the
UI then polls every 5 seconds for as long as the mailbox exists. A mailbox
seeded without these keys behaves as upstream, except that its state also
carries `sent_log`.

## Seeding

Seed with the ordinary `PUT /api/state?cookie=<id>` (`STATE.md`). The optional
`data.clock` is `{"start", "rate", "origin"?}`:

- `start` is the scenario time at `origin`. Both need a UTC offset.
- `origin` is the real time at which the scenario clock reads `start`. It
  defaults to the time of the request. Pass it to line the mailbox up with
  another service's clock.
- `rate` is scenario seconds per real second, `0 < rate <= 3600`.

An invalid clock returns 400. Sent, replied, drafted and delivered messages are
stamped `start + (now - origin) * rate`. Seeded messages keep their own
timestamps.

## API

| Method and path | Body / result |
|---|---|
| `GET /api/mail/sent-log?cookie=<id>&after=N` | `{events, last_seq, now}`. Each event is `{seq, email, sent_at}` for a message the user sent or replied with, after cursor `N`. Drafts are not included. `now` is the mailbox's scenario time. |
| `POST /api/mail/deliver?cookie=<id>` | Deliver one message (below). Returns `{email_id, thread_id, timestamp}`. |

Both return 404 for a mailbox that was never seeded or has expired.

The delivery body is
`{"email": {"id", "from": {"name"?, "email"}, "subject", "body", "bodyFormat"?, "attachments"?}, "in_reply_to"?}`:

- **Placement:** the message lands unread in the inbox, addressed to the
  mailbox user and stamped in scenario time.
- **Threading:** `in_reply_to` is the ID of an existing message; the delivery
  joins its thread. Sent-log entries and delivery receipts keep that thread addressable after permanent deletion (404 for an unknown ID).
- **Attachments:** `[{"name", "url"}]`, where `url` is a `data:` or `https:`
  URL that the UI opens directly.
- **Idempotency:** repeating the same ID and body is a no-op that returns the
  same result even after permanent deletion. A retry leaves the deleted email outside the inbox. Reusing an ID for different content returns 409.

## Trust

Anyone holding the cookie, including the user, can deliver mail or rewrite the
state, as with every other route. So a task must not score what a mailbox
claims other parties sent. Keep the authoritative record in the service that
owns it (for example the booking site's ledger) and treat the mailbox as the
channel. The user's own outgoing mail is safe to score, since the user
authored it.

Tests: `uv run --frozen --with pytest --with pytest-asyncio --with httpx python -m pytest -q tests`
from `backend/` (see `tests/test_mail_exchange.py`).

For a reply, the sent-log email contains `inReplyTo`, the ID of the message being answered in the thread. New messages have no parent.

`sent-log` events also include `authored_body`, the exact body supplied to the
send/reply operation. The `email.body` remains the displayed message, including a
collapsed quoted predecessor on replies. Consumers can distinguish new authored
text without parsing display HTML. Legacy direct callers of `record_sent` default
to the displayed body when no authored body is supplied.

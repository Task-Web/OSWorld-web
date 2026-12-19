# Private DM simulator (opt-in)

The simulator shares the judge's OpenAI-compatible API configuration but is
independent of scoring. It responds only in explicitly configured one-to-one DMs.
Existing identities, channels and fixed-response tasks are unchanged by default.
Do not restart a live memory-backed TeamChat attempt to enable this feature.

## Operator configuration

One long-running backend can serve many attempts. Launch it with a private admin
token. The model endpoint and key are best supplied per identity at registration
(below), so the website host stores no model credentials and a key can change
without restarting it. A server-wide fallback can still be set:

```sh
export TEAMCHAT_DM_ADMIN_TOKEN=$(cat /private/path/to/dm-admin-token)
export TEAMCHAT_DM_ENV_FILE=/private/path/to/judge.env   # optional fallback
```

For each fresh identity, the controller registers its personas **before** seeding
that identity's state, and reads the audit after the attempt:

```sh
curl -sS -X POST "$TEAMCHAT/api/dm-admin" -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"action":"register","user_id":"<identity>","personas":{...},
       "model":{"base_url":"https://...","model":"<name>","api_key":"<key>"}}'
# ... seed /api/state for <identity>, run the attempt ...
curl ... -d '{"action":"audit","user_id":"<identity>"}'    # {"records":[...]}
curl ... -d '{"action":"release","user_id":"<identity>"}'  # after evaluation
```

`register` validates the persona shape and returns `personas_sha256` and the model
name. `model` is optional (an OpenAI-compatible HTTPS endpoint); without it the
server-wide settings are used. The key stays in memory, is never written to audits
or responses, and is dropped on `release`. Repeating `register` with the same
personas and model is a no-op; different personas or model for a registered
identity, or registering an identity that is already seeded, return 409. At most 100
identities are registered at once (503 beyond that); `release` cancels pending
replies and forgets the identity's personas and records. Without
`TEAMCHAT_DM_ADMIN_TOKEN` the endpoint answers 403. Registration and audit
records live in memory: a backend restart loses them, so do not restart during
an attempt.

The earlier file mode still works for identities that were not registered:

```sh
export TEAMCHAT_DM_PERSONAS_FILE=/private/path/to/personas.json
export TEAMCHAT_DM_AUDIT_DIR=/private/path/to/attempt/dm-audit
```

When `TEAMCHAT_DM_AUDIT_DIR` is set, registered identities are also written there.

The environment file supplies `OSWORLD_EVAL_MODEL_PROVIDER` (`openai` or
`openai_compatible`), `OSWORLD_EVAL_MODEL_BASE_URL`, `OSWORLD_EVAL_MODEL_NAME`, and
`OSWORLD_EVAL_MODEL_API_KEY_ENV` plus its referenced key (or
`OSWORLD_EVAL_MODEL_API_KEY`). It is read without loading unrelated credentials
into the process. `TEAMCHAT_DM_PROVIDER`, `TEAMCHAT_DM_BASE_URL`,
`TEAMCHAT_DM_MODEL`, `TEAMCHAT_DM_API_KEY_ENV` and `TEAMCHAT_DM_API_KEY` override
their corresponding judge settings. HTTPS is required. Never put keys in task
seeds, browser state, persona files or committed examples.

The `personas` value, or the persona file's `identities` entry, has this shape.
Keep any persona file outside the web root with mode 600:

```json
{
  "identities": {
    "fresh-attempt-identity": {
      "dm_priya": {
        "sender_id": "priya",
        "background": "You are Priya. You and Owen need separate beds in one room. You cannot sleep on a sofa bed or rollaway because of back pain. Ordinary single beds are acceptable. Other facts are unspecified.",
        "updates": [
          {
            "message_id": "operator-delivered-change-id",
            "background": "Owen is no longer attending; you are travelling alone."
          }
        ]
      }
    }
  }
}
```

IDs must match the seeded users and DM participants. Future background updates
are withheld until their corresponding operator-authored message appears in that
DM. Each call receives only that persona and that conversation's text; attachments
are not fetched. Structured booking facts, other DMs and the optimal solution are
not automatically available. Describe needs rather than prescribed room names.

## Execution and evidence

- REST and MCP sends use the same asynchronous reply path. Configured DMs bypass
  old first-contact fixed answers, including after a simulator failure.
- Calls are serialized per DM and deduplicated by persisted outgoing message ID.
  A new HTTP send creates a new message; transport-level resend is not deduplication.
- Limits: 80 calls per attempt, 20 pending replies, four concurrent API calls,
  50 seconds per call, 2,048 output tokens, 32,000 history characters. No fallback
  dumps of facts.
- Timeouts, connection errors, 429 and 5xx responses are retried up to three
  attempts in total (2 s, then 4 s apart), so one request can take up to about
  160 seconds. A reply is delivered at most once. Malformed or truncated replies
  and other errors are not retried. Each final record lists `retried_errors`.
- Audit records (in memory for registered identities, mode-600 files in the audit
  directory) record started/replied/incomplete/cancelled states, prompts, replies,
  model, token usage and background hash, never the API key.
  Reset, replacement, eviction and shutdown cancel pending replies.
- Any incomplete simulator audit makes an experimental attempt infrastructure-
  incomplete, not an agent zero. The controller must inspect these records before
  scoring. The `dm_guests_v10` evaluator gates scoring on matching
  persona-readiness, request and reply receipts, including conversation resets.
  A controller that waits for a just-sent request before scoring must allow the
  full retry budget (about 160 seconds), not a single call's timeout.
- Background faithfulness is prompted, not guaranteed. Review generated replies
  for contradictions before using a run as benchmark evidence. Backend restart
  loses conversations and deduplication state; do not silently resume/reseed.

The `dm_guests_v10` task supplies ten private traveller
backgrounds, needs-based stage updates and the controller/audit integration.
Historical v9 fixtures and scores are unchanged. A verified transport audit does
not prove semantic faithfulness or make an experimental smoke a formal score.

## Verification

Run `python -m pytest -q tests/test_dm_model.py tests/test_dm_admin.py` from `backend/`. Tests use fake
model calls. An isolated live Routify call with a fictional traveller verified
`mr.gpt-5.5` connectivity; this is not a TeamChat GUI or task smoke result.

## Contacts in channels and DMs

Register a workspace through the same private `POST /api/dm-admin` endpoint
before importing its state. Use `contacts` to map chat user IDs to persona text.
For example:

```json
{"action":"register","user_id":"project-a","contacts":{"alex":"You are the analyst on this project."},"model":{"base_url":"https://model.example/v1","model":"chat","api_key":"..."}}
```

Registered contacts can answer in DMs or channels they belong to. Each sees
only conversations they belong to and may stay silent in a channel. Other
contacts can be driven by the authorized `/api/teamchat/deliver` integration.
Delivering as a model-owned contact is rejected. A registration selects either
`contacts` or the original per-DM `personas` protocol. Existing per-DM audits,
phase updates and private clarification behavior use the original protocol.

## Private message history

Enable history independently of contacts. Set `STATE_STORAGE_DIR`,
`TEAMCHAT_INTEGRATION_KEY` and `TEAMCHAT_HISTORY_WORKSPACES` on the backend.
The last value is a JSON object mapping workspace cookie to display clock
offset in seconds (use zero for real dates). This maps imported timestamps
onto wall time. Live send, edit and delete events use server time. History
and workspace updates commit together, including messages delivered by
external systems. Replacing a workspace starts its history afresh.

With the integration bearer key and workspace cookie, GET
`/api/teamchat/message-history` returns the ordered revisions. Supply
`?at=<Unix seconds>` for the messages visible at that instant, inclusive.
State import, patch and reset for tracked identities require the integration
key. History is private and is disabled by default.

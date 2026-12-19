# Base Experiment Site

Cookie-scoped experiment playground built with FastAPI (backend) and Vite + React (frontend). Each visitor gets an isolated state slice tracked via a cookie; state can be read, replaced, patched, or reset through well-documented APIs and a minimal UI for quick experiments.

## Quick start

Backend (uv):

```bash
cd backend
uv venv
uv pip install -r requirements.txt
uv run uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev -- --host --port 5173
```

Open the frontend at http://localhost:5173. The UI calls the backend at `http://localhost:8000/api` (overridable via `VITE_API_BASE`).

## Docker compose
```bash
docker compose up --build
```
Open http://localhost (nginx reverse proxy). It routes `/api` and `/mcp` to the backend and everything else to the production frontend container.

## Highlights
- Per-user state keyed by cookie; no login required.
- REST endpoints for state lifecycle (`GET/PUT/PATCH/DELETE /api/state`) plus system info and health.
- File uploads stored under `backend/files/<user_id>/` and served from `/api/files`.
- MCP server (Streamable HTTP) mounted at `/mcp` mirroring the REST operations; accepts `user_cookie` to target a specific state.
- You can pin identity via querystring `?cookie=your-id` on any API call; the backend will also set that as the response cookie.
- Auto-generated OpenAPI docs at `/api/docs` and curated `API.md`.
- Frontend panel to inspect/update state and view request/system context.
- Extensible patterns documented in `docs/EXTENDING.md`.

## Repository layout
- `backend/`: FastAPI app, config, and state store.
- `frontend/`: Vite + React UI with API client.
- `docs/`: Guides for extending the backend/frontend and experiments.
- `API.md`: Endpoint reference with examples.
- `AGENT.md`: Notes for automation/agent integrations.
- MCP Streamable HTTP endpoint at `/mcp` (tools: `get_state`, `replace_state`, `patch_state`, `reset_state`, `info`).

## Testing
- Backend (uv): `cd backend && uv pip install -r requirements.txt pytest pytest-asyncio httpx && uv run pytest`
- Frontend: recommended stack `vitest` + Testing Library (see `docs/TESTING.md` for setup).

## Environment variables
- `API_PREFIX` (default `/api`)
- `COOKIE_NAME` (default `user_id`)
- `COOKIE_MAX_AGE` (seconds, default 30d)
- `CORS_ORIGINS` (JSON list, default `["http://localhost:5173"]`)
- `DEBUG` (boolean)
- `STATE_TTL_SECONDS` (idle TTL, default `43200` / 12 hours)
- `STATE_MAX_ENTRIES` (default `1000`)
- `STATE_MAX_TOTAL_BYTES` (serialized state budget, default `1073741824` / 1024 MiB)

Set them in `backend/.env` (see `backend/.env.example`).

## Dynamic Events (time_data / action_data)

The backend now supports two optional keys in the state `data` payload, enabling
time-based and action-triggered message injection — similar to the MailHub
dynamic events system.

### time_data

A list of messages that arrive after a delay.  Each item is a normal message
dict with extra scheduling fields:

| Field | Type | Description |
|-------|------|-------------|
| `arrive_after_s` | number | Seconds after state init to deliver |
| `conversation_id` | string | Target channel or DM id |
| `conversation_type` | string | `"channel"` or `"dm"` |

Example:
```json
{
  "arrive_after_s": 120,
  "conversation_id": "dm_rachel_alex",
  "conversation_type": "dm",
  "messageId": "msg_timed_1",
  "senderId": "user_2",
  "content": "Hey, one more thing..."
}
```

### action_data

A list of rules that fire **once** when the current user sends a message
matching certain conditions.

| Field | Type | Description |
|-------|------|-------------|
| `trigger.conversation_id` | string (optional) | Conversation to watch |
| `trigger.keywords` | list | OR-of-ANDs keyword groups |
| `delay_s` | number | Seconds to wait after match |
| `message` | object | Message dict to inject |
| `conversation_id` | string | Where to inject |
| `conversation_type` | string | `"channel"` or `"dm"` |

Keyword matching: `[["model","random forest"],["accuracy"]]` means
`(model AND random forest) OR (accuracy)`.

### Notifications

When a dynamic message is delivered, a notification entry is appended to
`teamchat.notifications[]`.  The frontend polls every 3 seconds and shows
**Slack-style toast notifications** (top-right corner) for any new unread
notifications.  Toasts auto-dismiss after 5 seconds.

### Files changed

| File | Change |
|------|--------|
| `backend/app/dynamic_events.py` | — dynamic events engine |
| `backend/app/state_store.py` | Added `update_state()` method for atomic timer callbacks |
| `backend/app/main.py` | Hooked `extract_dynamic_fields` / `start_dynamic_events` into `put_state`; `check_action_triggers` into `send_message` (REST + MCP) |
| `frontend/src/context/AppContext.jsx` | Added 3-second polling, notification detection, Slack-style toast rendering |
| `frontend/src/App.css` | Added `.notification-toast-*` styles |

## Development tips
- Use `ruff`/`black` (optional) for backend formatting; `eslint`/`prettier` for frontend.
- Keep API shapes in sync with `API.md`; run the app and verify Swagger UI after changes.
- When adding state fields, update the Pydantic models and the frontend preview/editor.

# API Reference

Base path: `/api`

All endpoints assume cookie-based user identification. A new `user_id` cookie is issued on first request. Include credentials on cross-site calls.

## Health
- `GET /health` — simple liveness probe. Response: `{"status":"ok"}`.

## State
- `GET /state` — fetch current state for this cookie.
  - Response `200`: `{ "user_id": "uuid", "state": { "meta": {...}, "data": {...}, "note": "..." } }`
- `PUT /state` — replace the entire state payload.
  - Body: `{ "data": { ... }, "note": "optional string" }`
  - Response: same shape as GET.
- `PATCH /state` — deep-merge into the existing `data` field.
  - Body: `{ "data": { ... }, "note": "optional string" }`
  - Response: merged state.
- `DELETE /state` — reset state to a new blank object and fresh metadata.
  - Response: `{ "user_id": "...", "state": { "meta": {...}, "data": {}, "note": null } }`

Notes:
- `meta.version` increments on patch/merge operations; resets on replace/reset.
- `meta.created_at` and `updated_at` are UTC ISO timestamps.

## Files
- `POST /files` — upload one or more files (multipart/form-data).
  - Form field: `files` (repeatable).
  - Response `200`:
    ```json
    {
      "user_id": "uuid",
      "files": [
        {
          "id": "abc123",
          "name": "design.png",
          "size": "245 KB",
          "type": "image/png",
          "url": "/api/files/abc123__design.png",
          "filename": "abc123__design.png"
        }
      ]
    }
    ```
- `GET /files` — list files for the current user.
- `GET /files/{filename}` — fetch a stored file (scoped to the cookie).

## Info
- `GET /info` — return runtime and request context for debugging.
  - Response example:
    ```json
    {
      "app_name": "Base Experiment Backend",
      "python_version": "3.11.7",
      "env": { "python_version": "3.11.7", "platform": "Linux-...", "env_mode": "dev" },
      "request": { "client": "127.0.0.1", "headers": {...}, "path": "/api/info", "method": "GET", "user_id": "..." }
    }
    ```

## TeamChat (mock)
All TeamChat endpoints are cookie-scoped and return a refreshed `teamchat` payload in the response.

- `GET /teamchat/state` — fetch TeamChat state snapshot.
- `POST /teamchat/message` — send a message (channel or DM).
- `POST /teamchat/thread` — create a thread from a parent message.
- `POST /teamchat/reaction` — toggle a reaction on a message.
- `PUT /teamchat/messages/{message_id}` — edit a message.
- `DELETE /teamchat/messages/{message_id}` — delete a message (body: `{ "conversation_id": "..." }`).
- `POST /teamchat/pin` — toggle pin on a message in a channel.
- `POST /teamchat/channel/star` — toggle star on a channel (query: `channel_id`).
- `POST /teamchat/channel/description` — update a channel description.
- `POST /teamchat/channel` — create a channel.
- `POST /teamchat/channel/member` — invite a member to a channel.
- `DELETE /teamchat/channel/member` — remove a member from a channel.
- `POST /teamchat/dm` — create a DM.
- `POST /teamchat/channel/{channel_id}/join` — join a channel.
- `POST /teamchat/channel/{channel_id}/leave` — leave a channel.
- `POST /teamchat/thread/{thread_id}/follow` — toggle thread follow.
- `POST /teamchat/call/start` — start a call.
- `POST /teamchat/call/end` — end a call.
- `POST /teamchat/profile` — update profile fields.
- `POST /teamchat/settings` — update settings.
- `POST /teamchat/invite` — send a workspace invitation.
- `POST /teamchat/notification` — mark a notification as read.
- `DELETE /teamchat/notification` — clear all notifications.

## Usage examples

`curl` (remember cookies):
```bash
curl -i -c cookies.txt http://localhost:8000/api/state
curl -b cookies.txt -X PATCH http://localhost:8000/api/state \
  -H "Content-Type: application/json" \
  -d '{"data": {"step": 2, "parameters": {"alpha": 0.1}}, "note": "patched via curl"}'
curl -b cookies.txt http://localhost:8000/api/info
```

`httpie`:
```bash
http --print=HBhb GET :8000/api/state
http --print=HBhb PATCH :8000/api/state data:='{"foo": "bar"}'
http DELETE :8000/api/state
```

## Error shape
- HTTP errors return `{ "detail": "message", "request_id": "<uuid>" }`.
- Non-2xx responses keep the `user_id` cookie intact.

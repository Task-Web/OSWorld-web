# MailHub Campus (`mailhub_campus_web`)

Standalone campus/teaching variant of MailHub for university teaching workflows
(such as `task_2_086`), cleanly isolated from canonical `mailhub_web/`.

## Contents

- `backend/`: FastAPI mail backend with `MailRuntime` hooks, outgoing recipient
  validation (`InvalidRecipient`), pluggable `StateDatabase`, offline inline-SVG
  avatars/placeholders, disabled OpenAPI/docs routes, and `/_osworld/healthz`.
- `frontend/`: React/Vite frontend built with `VITE_API_BASE=/api`,
  `VITE_COMPANION_MODE=1`, and `VITE_TEACHER_MODE=1` (preserving failed drafts,
  50 MiB upload boundary, clickable links, and teacher draft editing).
- `teacher/`: Self-contained teacher runtime extension (`app.py`, `runtime.py`,
  `student_recovery.py`, `campus_support.py`, `smtp_delivery.py`) with zero
  cross-directory imports from `moodle_web/`.
- `server.py`: Container entrypoint serving either full teacher mode (when
  `TEACHER_MAILHUB_CONFIG` is set) or standalone offline MailHub Campus + SPA.
- `Dockerfile`: Multi-stage build using locked L0 `node-base` (frontend)
  and `moodle-base` (runtime).

## Build and test

```sh
python3 scripts/build_web.py mailhub-campus
```

```sh
(cd mailhub_campus_web/backend && uv run --frozen --extra dev pytest -q)
npm --prefix mailhub_campus_web/frontend test -- --run
```

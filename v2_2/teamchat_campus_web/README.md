# TeamChat Campus (`teamchat_campus_web`)

Standalone campus/teaching variant of TeamChat for university teaching workflows
(such as `task_2_086`), cleanly isolated from canonical `teamchat_web/`.

## Contents

- `backend/`: FastAPI TeamChat backend with dynamic `FILES_DIR` configuration,
  file visibility hooks, offline inline-SVG avatars/attachments, disabled
  OpenAPI/docs routes, and `/_osworld/healthz`.
- `frontend/`: React/Vite frontend built with `VITE_API_BASE=/api`,
  `VITE_COMPANION_MODE=1`, and `VITE_TEACHER_MODE=1` (teacher activity view,
  scenario-time formatting, 50 MiB upload boundary, `.ppt`/`.pptx`/`.circ`
  attachment support, and zero external font imports).
- `teacher/`: Self-contained teacher runtime extension (`app.py`,
  `durable_store.py`, `seed_workspace.py`, `static_preview.py`,
  `campus_support.py`) with zero cross-directory imports from `moodle_web/`.
- `server.py`: Container entrypoint serving either full teacher mode (when
  `TEACHER_SLACK_SEED` is set) or standalone offline TeamChat Campus + SPA.
- `Dockerfile`: Multi-stage build using locked L0 `node-base` (frontend)
  and `moodle-base` (runtime, pre-baking LibreOffice Impress, Poppler, Pillow,
  lxml, and PHP 8.3 for `static_preview.py` and native integration).

## Build and test

```sh
python3 scripts/build_web.py teamchat-campus
```

```sh
(cd teamchat_campus_web/backend && uv run --frozen --extra dev pytest -q)
npm --prefix teamchat_campus_web/frontend test -- --run
```

# TeamChat Campus teacher extension

`app.py:app` extends the TeamChat Campus routes and service. `durable_store.py`
records native state changes, their original commit timestamps and idempotent
delivery receipts in SQLite transactions. `static_preview.py` produces static
previews of uploaded presentations using LibreOffice Impress and Poppler.
`campus_support.py` makes this site completely standalone with zero
cross-directory imports from `moodle_web/`.

The top-level `teamchat_campus_web/Dockerfile` builds this site directly from
`teamchat_campus_web/` using locked L0 `node-base` (frontend build with
`VITE_API_BASE=/api`, `VITE_COMPANION_MODE=1`, `VITE_TEACHER_MODE=1`) and
`moodle-base` (runtime with LibreOffice Impress, Poppler, Pillow, lxml, and PHP).
The built frontend lives at `/opt/frontends/slack`.

- Teacher/task application module: `teamchat_campus_web.teacher.app:app`
- Standalone/auto-selecting entrypoint: `teamchat_campus_web/server.py` (activates
  full teacher mode automatically when `TEACHER_SLACK_SEED` is set, or serves
  the offline standalone TeamChat Campus app + SPA + `/_osworld/healthz`).

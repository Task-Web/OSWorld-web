# MailHub Campus teacher extension

`app.py:create_app` configures the MailHub Campus backend and its native durable
`StateStore`. `runtime.py` supplies the teacher mail runtime, commit stamps,
authenticated local control API and idempotent incoming deliveries.
`student_recovery.py` consumes the requesting student's privately delivered native
Moodle message through a separate browser session and verifies actual login.
`campus_support.py` and `smtp_delivery.py` make this site completely standalone
with zero cross-directory imports from `moodle_web/`.

The top-level `mailhub_campus_web/Dockerfile` builds this site directly from
`mailhub_campus_web/` using locked L0 `node-base` (frontend build with
`VITE_API_BASE=/api`, `VITE_COMPANION_MODE=1`, `VITE_TEACHER_MODE=1`) and
`moodle-base` (runtime). The built frontend lives at `/opt/frontends/mailhub`.

- Teacher/task application factory: `mailhub_campus_web.teacher.app:create_app`
- Standalone/auto-selecting entrypoint: `mailhub_campus_web/server.py` (activates
  full teacher mode automatically when `TEACHER_MAILHUB_CONFIG` is set, or serves
  the offline standalone MailHub Campus app + SPA + `/_osworld/healthz`).

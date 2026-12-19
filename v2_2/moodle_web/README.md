# Moodle

This site installs the verified official Moodle 4.5.15 source with the native
browser guard, course-audit and teaching-audit plugins and Teaching Boost theme.
MailHub's teacher extension lives in `mailhub_campus_web/teacher/`; TeamChat's lives in
`teamchat_campus_web/teacher/`. Their website source and Dockerfiles belong to their
respective site directories.

## Native behavior

Ordinary Moodle course editing, resources, assignment settings, marking and
forums use the official application. The plugins record actual native writes,
commit times and durable event history. They do not supply expected actions,
membership, marks or evaluation answers. The browser guard checks requests
against the configured application origin. Teaching Boost retains the native
PS05 student rubric-view boundary.

The native account-recovery page uses Moodle's permissions, form and password
APIs. A requesting student's separate browser session can consume their own
native recovery message and verify their resulting login. Passwords and one-time
tokens remain in private runtime files. The SMTP adapter accepts only a loopback
listener and receives an explicit local delivery callback from its caller. The
cron worker runs the official Moodle cron and follows its supplied attempt clock.

`moodle/native_snapshot.php` is a CLI outside Moodle's served application tree.
It reads one repeatable-read database snapshot and returns actual current
entities, access and persisted course/grade observations. `scope=guard` omits
heavyweight resource and rubric inventories. Supply the current
`TEACHING_MOODLE_CONFIG`, `TEACHER_DATABASE` and `TEACHER_PASSWORD_BASELINE`
bindings explicitly. Its `westbridge.moodle-state.v1` response schema is unchanged.

## Site build and helpers

`Dockerfile` builds only this site and its PHP 8.3, PostgreSQL 16 and Python 3.12
runtime on official Ubuntu 24.04. It accepts an immutable `UBUNTU_IMAGE` argument.
Its service account is UID 1000, named `teacher`. The build context is the websites
repository root. It does not build MailHub or TeamChat.

The Moodle-only CLI supports verified source installation and site configuration:

```sh
python -I -B /opt/osworld-dev-web/moodle_web/__main__.py moodle-source --help
python -I -B /opt/osworld-dev-web/moodle_web/__main__.py moodle-config --help
```

`install_source()` verifies the official archive SHA-256 before extracting it and
installs only this site's native plugins, theme and browser guard. `configure()`
requires explicit database, data-directory and public-origin values. Both refuse
to overwrite existing state. PostgreSQL 16 or later is required to restore the
original PG16 dump.

Shared Python helpers in `config.py`, `frontend.py` and `routes.py` provide
explicit website bindings, frontend path confinement and the public-route
predicate used by the teacher extensions. No website imports task deployment
modules.

## Task deployment

Task 2-086 owns the multi-site image assembly, companion configuration, gateways,
fresh native seed restoration, projection, service supervision, ready checks and
private controller transport. The task supplies the attempt's source, asset, material, state and clock paths. The
legacy `university-teacher-web.*` configuration and prepared-state schema strings
remain unchanged for persisted-state compatibility.

Initial databases, teaching files, private role material and evaluator inputs are
external pinned assets. They are not part of this websites repository. See
[SOURCES.md](SOURCES.md) for source provenance.

## Product verification

```sh
python -B -m pytest -q moodle_web/tests
python -B -m pytest -q mailhub_campus_web/backend/tests
python -B -m pytest -q teamchat_campus_web/backend/tests
npm --prefix mailhub_campus_web/frontend test -- --run
npm --prefix teamchat_campus_web/frontend test -- --run
```

The synthetic product probes cover Moodle guards and configuration, native SMTP
and cron, ordinary teacher MailHub and TeamChat operations, durable events,
authorized replies and idempotent delivery. They make no provider or cloud calls.
Task deployment tests and Docker validation are maintained with the task.

## Local build

Build from `v2_2/` on top of
the official pinned `osworld-web/moodle-base` L0 image:

```sh
python3 scripts/build_web.py moodle
```

The default command (`serve`) exposes `/_osworld/healthz` and an offline status
landing page on port `18428` (or proxies to a configured Moodle PHP program when
`MOODLE_PROGRAM_DIR` is mounted). CLI subcommands `moodle-source` and
`moodle-config` remain available directly via the container entrypoint.

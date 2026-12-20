# `python_libreoffice_calc` Runtime

Reusable, offline-ready headless capability runtime combining Python 3.12,
LibreOffice Calc (`soffice --headless`), and an ASGI HTTP stack.

- **GHCR image**: `ghcr.io/task-web/osworld-web/python-libreoffice-calc:20261219`
- **Base image**: locked `osworld-web/python-base` L0 image (`base/base-images.lock.json`)
- **Platform**: single-architecture `linux/amd64`

## Installed Packages

### System (`apt`, `--no-install-recommends`)
- `libreoffice-calc` — provides `soffice` / `libreoffice` for headless `.xlsx` formula recalculation and spreadsheet conversion.

### Python (`uv pip install --system --no-cache`)
- `fastapi==0.115.12`
- `uvicorn==0.34.2`
- `httpx==0.28.1`
- `openpyxl==3.1.5`

## Runtime Environment & Permissions

- **Non-root user**: `app` (`uid=1001`, `gid=1001`)
- **Writable directories**: `/app` (`WORKDIR`), `/data` (both owned by `1001:1001`), and `/tmp`
- **Default environment**:
  - `PYTHONUNBUFFERED=1`
  - `HOST=0.0.0.0`
  - `PORT=8000`
  - `HOME=/tmp` (allows `soffice --headless` to write temporary user profiles/caches cleanly under UID `1001` without requiring a writable home mount)

## Standby Server & Health Check

When booted without overriding `CMD`, the container runs `/app/standby_server.py`,
binding `${HOST:-0.0.0.0}:${PORT:-8000}` and answering:

```http
GET /_osworld/healthz -> 200 OK
{"ok": true, "runtime": "python-libreoffice-calc"}
```

The built-in `HEALTHCHECK` probes `http://127.0.0.1:${PORT:-8000}/_osworld/healthz`
using Python's standard library so the image validates cleanly under `--network=none`.

## Usage

### Mount a custom ASGI application (override `CMD`)

Mount your application package under `/app/<pkg>` and override `CMD` to run
`uvicorn` on `${PORT:-8000}` (ensure your app serves `GET /_osworld/healthz` if
relying on the built-in health check):

```bash
docker run --rm --network=none \
  -v /path/to/pkg:/app/my_pkg:ro \
  -v /path/to/data:/data \
  -e PORT=8000 \
  ghcr.io/task-web/osworld-web/python-libreoffice-calc:20261219 \
  uvicorn my_pkg.app:create_app --factory --host 0.0.0.0 --port 8000
```

### Headless formula recalculation with `soffice`

```bash
soffice -env:UserInstallation=file:///tmp/lo-profile \
  --headless --convert-to xlsx --outdir /tmp/out /tmp/input.xlsx
```

## Local build

Run `python3 scripts/build_web.py python-libreoffice-calc` from `v2_2/`.
See the [release guide](../../docs/web-images.md) for publication.

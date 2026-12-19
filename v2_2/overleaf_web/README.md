# Overleaf CE image

Offline Overleaf CE 6.3.2 image with a complete, pinned TeX Live 2026
distribution (without documentation/source files).

## Build architecture

Run `python3 scripts/build_web.py overleaf` from `v2_2/`. The builder
first prepares `base/overleaf-tex-base/` with TeX Live, then uses that local
image to build the offline web service. The final stage adds the health route
and container health check.

## Runtime dependencies and health check

- Overleaf CE requires MongoDB (replica set) and Redis at startup (see the
  Overleaf Toolkit / task compose configuration).
- `GET /_osworld/healthz` on port `80` proxies to Overleaf's internal
  `http://127.0.0.1:4000/status` endpoint so container health verifies both
  nginx and the Overleaf web application.

Build from this directory with:

```bash
docker build --platform linux/amd64 -t osworld-overleaf .
```

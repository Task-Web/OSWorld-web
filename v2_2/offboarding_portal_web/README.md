# Offboarding Portal Web (`offboarding_portal_web`)

Presentation shells, HTTP adapters, and public-only desktop gateway for the
employee offboarding workflow (011). Four task-authored shells cover
organization storage (`orgdrive`), private storage (`personalvault`), staff
departure services (`exit`), and education verification (`educredit`).

The runner supplies the shared services through separate images (`osworld-web/mailhub-{frontend,backend}`,
`osworld-web/teamchat-{frontend,backend}`,
`osworld-web/vaultbank-{frontend,backend}`).

## Optional assets

[The asset manifest](assets.json) identifies the two runtime archives under
`011/` in the gated dataset `xlangai/osworld_v2_2_assets_gated`. Use the
listed revision and verify the byte counts and SHA-256 values before mounting
the assets. The standalone preview uses bundled fallbacks.

## Python API contract

The HTTP adapter consumes an injected scenario engine; records, personas,
authorization rules, and scoring remain outside this repository:

```python
from offboarding_portal_web.http_ui import create_app

app = create_app(
    engine,
    site,  # "exit" | "orgdrive" | "personalvault" | "educredit"
    ui_root,
    error_class=BusinessError,
    asset_root=asset_root,
    scenario_epoch=scenario_epoch,
    chat_response=chat_response,
    chat_mutate=chat_mutate,
    profile=profile,
)
```

- `engine` provides the scenario's authenticated state, files, and business actions.
- `asset_root/web` and `asset_root/document_assets` hold the optional pinned HF
  binary assets (`assets.json`). When mounted, HF fonts and branding images take
  precedence; when absent (standalone container preview), clean bundled fallback
  branding assets are served and missing binary font stylesheets are omitted so
  offline browsers incur zero HTTP 404s.
- Both `GET /health` and `GET /_osworld/healthz` are exposed by `http_ui.create_app`
  and allowlisted by `offboarding_portal_web.gateway`.
- For the desktop HTTP gateway:
  `python -m offboarding_portal_web.gateway --routes /path/to/routes.json`
  forwards only allowlisted public website paths to explicit companion HTTP origins.

## Standalone Container Image (`osworld-web/offboarding-portal`)

Built from the locked `python-base` L0 image (`Dockerfile`), running as
non-root UID `1000` (`app`), exposing port `8000` (`PORT`), and configured with
a native JSON exec-form `HEALTHCHECK` against `GET /_osworld/healthz`.

Set `OFFBOARDING_SITE` (`exit` default, or `orgdrive`, `personalvault`,
`educredit`) to preview any of the four offboarding shells standalone with zero
external network access.

## Validation

```sh
python3 -m pytest -q offboarding_portal_web/tests
node --check offboarding_portal_web/static/products.js
```

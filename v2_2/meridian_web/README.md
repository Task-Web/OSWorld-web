# Meridian trading workstation

Multi-session service for OSWorld task 3-061, served at `meridian.<suffix>`.
The workstation combines eight-asset execution, investment and risk management.
Each rollout receives independent cash, orders, allocations, news and credentials.

The market overview shows all eight completed-price histories, with an expanded
chart for each asset. Only already available minute closes are plotted. News
notifications alternate between top and bottom positions and cycle through chat,
bulletin and desktop styles independently of sentiment or future returns.

## Runtime

Standard-library Python only. The shared Compose and Caddy deployment supplies
HTTPS and `MERIDIAN_PUBLIC_ORIGIN`. The service answers `/__osworld_version`
from its deployed `OSWORLD_DEV_WEB_COMMIT`, so adding it does not require
restarting existing sites or changing their version markers. No service-wide operator
secret or data download is needed.

Sessions stay in memory, expire after two hours (`MERIDIAN_SESSION_TTL_SECONDS`),
and are limited to 50 (`MERIDIAN_MAX_SESSIONS`). A redeployment loses active
sessions: finish attempts first, or report them incomplete. No market/news
packet, reference path, credential or recorded attempt belongs in this repository.

## Session API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/sessions` | Create from `{packet, calibration, policy_sha256}`; at most 2 MiB |
| POST | `/api/sessions/{id}/stop` | Stop input and freeze the clock; idempotent |
| GET | `/api/sessions/{id}` | Export the frozen engine evidence |
| DELETE | `/api/sessions/{id}` | Release the session |

Creation follows the vaccine site's capability model: the trusted controller
receives a random session ID, operator key and single-use `launch_path`. Subsequent
operator calls require `Authorization: Bearer <operator_key>`. Unknown sessions
and wrong keys both return 404. A failed creation is not automatically retried.
The creation endpoint rejects browser-origin requests; capacity and TTL bound
abandoned sessions. This is a research service, not a public trading platform.

The browser redeems its entry URL within ten minutes for an HttpOnly, SameSite
cookie. It sees `/state`, `/start` and `/action`, never the complete packet,
operator key or private evidence. Availability timestamps gate news. POST actions
require the configured origin; a stopped session rejects further mutations.

The task uses the shared runner's normal tools and desktop permissions. Private
market data and operator credentials remain outside the creator desktop.

## Source and tests

`engine.py`, `packet.py` and `correspondence.py` are byte-identical to the task's
evaluator modules. Keep them synchronized when changing trading rules; the
service and task also check policy, packet and calibration bindings at creation.
`index.html` implements the browser UI; `server.py` implements hosting.

From `v2_2/`:

```bash
python -m pytest -q meridian_web/tests
```

Tests use synthetic data and real loopback HTTP to check isolation, one-use entry,
causal visibility, operator authorization, freeze/export/release, expiry and
capacity. Deploy the website change first, then update OSWorld's `websites/` pin
and run the task smoke against that exact deployed commit.

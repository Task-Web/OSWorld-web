# Injected product service

Each application exports `create_app(backend)` and accepts a normal ASGI callable.
The product owns frontend files and the public routing contract. The caller owns
account initialization, durable state, action semantics, uploads, clock and
lifecycle. ASGI lifespan and accepted HTTP requests are forwarded without changing
body, query, headers or streaming responses. No private controller path is forwarded.

| Product | Package | Public API |
|---|---|---|
| StreamView | `streamview_web` | config, state, actions, uploads, subtitles, YouTube analytics |
| Instagram | `instagram_web` | config, state, actions, uploads, analytics |
| Review | `frame_review_web` | suite configuration, state, actions, uploads, source/review shares, comments CSV, deliveries |
| Ads Manager | `ads_manager_web` | `/api/ads/state`, content, action, reports and receipt downloads |

State/action/upload API shapes are preserved by the frontend clients. Account,
workspace and review display data is injected through `/api/config` and
`/api/suite`; the applications contain no real customer or benchmark seed.
Read-only `/assets/`, `/uploads/`, `/materials/`, `/resources/` requests go to the
service, which must validate paths and enforce access. Mutations require same
origin. The caller must authorize actions and reject writes after session close.

StreamView: `cd streamview_web/frontend && npm ci && npm run build`; the other
three products use directly served checked-in JavaScript/CSS and require no build.
Shared form/date/media accessibility helpers are served from `/product-common/`.

Review suite configuration accepts `workspace_name`, `workspace_initials`,
`user_name`, `review_collection_names`, `review_delivery_destinations`, and
`review_delivery_recipients` (`[{id,name}]`). These are display/selection data;
the injected backend still validates recipient and version access.

This interface also supports a synthetic standalone ASGI service for tests.
A full deployment must supply its own service; these packages never import a task.

# Frame Review Web

An independent product frontend with a public HTTP boundary. `create_app(backend)` accepts a caller-owned ASGI service implementing the documented product API; no scenario, account seed, NPC or evaluator is included.

See [the API and runtime contract](../web_common/PRODUCT_RUNTIME.md). The caller owns deployment, lifecycle, assets and business authority. This application serves only its own frontend and allowlisted public requests.

Runtime: Python 3.12 and `pip install -r web_common/requirements.txt` from the
repository root. Import this application's `create_app` and pass the ASGI
business service. MailHub, TeamChat and VaultBank are reused from their existing
applications; none of their frontends is copied into this product.

Render regression: `node frame_review_web/tests/render.cjs` from repository root.

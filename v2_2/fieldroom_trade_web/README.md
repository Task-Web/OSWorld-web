# Fieldroom trading workspace

Fieldroom has five independent browser origins for supplier offers, trade
opportunities, retail listings, customs declarations and fulfilment. Each
origin exposes its own records and business actions. The applications share
inventory, commitments and settlement state. TeamChat and MailHub provide
native chat and mail through their existing exchange APIs.

An ERP can handle internal purchasing, sales and inventory. Fieldroom also
models separate supplier, wholesale and retail counterparties with different
information boundaries, simulated carrier services and a linked customs
exercise. The standalone service supplies those external markets. The
operator supplies its own fictional scenario. The website can run with its
built-in review fixture and has no task repository dependency.

## Start a local review workspace

Use Python 3.12 and Node 22. Build the messaging frontends from the web
repository root.

```sh
(cd teamchat_web/frontend && npm ci && VITE_API_BASE=/api npm run build)
(cd mailhub_web/frontend && npm ci && VITE_API_BASE=/api npm run build)
python3 -m venv .venv
.venv/bin/pip install -r teamchat_web/backend/requirements.txt \
  -r mailhub_web/backend/requirements.txt
review_dir=$(mktemp -d)
.venv/bin/python -m fieldroom_trade_web.platforms --preview --port 8870 \
  --state "$review_dir/desk.json" --native-python "$(pwd)/.venv/bin/python"
```

The preview binds to loopback. Ports 8870 to 8876 serve SupplySquare,
TradeBoard, RetailLane, Customs Gateway, WorkDesk, TeamChat and MailHub in
that order. WorkDesk can advance the preview clock. The native browser
actions are the same as in an ordinary-clock workspace.

For model-backed correspondence, load the runner's companion
`client.env` into the Fieldroom process. It supplies
`OSWORLD_NPC_ENDPOINT` and `OSWORLD_NPC_TOKEN`. Fieldroom calls the
local runtime's compatibility API; the runner selects the NPC model and auth.
The runtime owns inference retries. The Web client allows 390 seconds for one
loopback request, including the runtime's retry attempts and backoff.

## Run isolated workspaces

Build from `v2_2/` with
`docker build -f fieldroom_trade_web/Dockerfile -t fieldroom-web .`.
The existing Companion runner starts the managed service with the public
origins and a separate loopback operator port. To start that service directly,
provide a JSON map containing `supply`, `trade`, `retail`, `customs`, `work`,
`slack` and `mail` URLs under a common cookie domain. Put
`FIELDROOM_WEB_OPERATOR_KEY` in a private environment file.

```sh
docker run --rm --network host --entrypoint python \
  --env-file "$npc_client_env" --env-file "$fieldroom_env" \
  --mount "type=bind,source=$fieldroom_origins,target=/etc/fieldroom-origins.json,readonly" \
  fieldroom-web -m fieldroom_trade_web.sessions \
  --bind "$fieldroom_bind" --port "$fieldroom_port" --operator-port "$operator_port" \
  --origins /etc/fieldroom-origins.json --cookie-domain "$fieldroom_domain"
```

The operator API listens on loopback. The public listener serves the
seven browser sites and their native workflows.

The operator creates a workspace with `POST /operator/sessions` and a
scenario object. The response returns browser join URLs and a private
workspace operator credential. Use that credential on
`POST /operator/sessions/<id>/start`, `/seal` or `/close`. Join URLs
activate only the browser workspace. Each workspace has separate workers,
state and messaging identities. Browser projections exclude future events,
unreleased evidence and private commercial terms.

Sealing closes the business window immediately and waits up to 800 seconds
for accepted NPC requests to finish. No later reply can revise a deal or
release new evidence. The sealed ledger records failed and timed-out replies
explicitly. Allow at least 820 seconds for the operator's seal request.

Buyer conversations retain that buyer's accepted contracts and current
fulfilment status after the original offer expires. Contract knowledge is
read-only: it does not reopen an offer, permit a contract amendment, reveal
another customer's orders, or expose future orders or warehouse allocations.

See [catalogue artwork provenance](platform_ui/media/README.md).

## Tests

```sh
python3 -m unittest fieldroom_trade_web.test_platforms \
  fieldroom_trade_web.test_market_workflows
node --check fieldroom_trade_web/platform_ui/market.js
```

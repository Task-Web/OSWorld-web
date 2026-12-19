# FolioWorks

FolioWorks is the album design and client proofing application. Its photo
library, layouts, exports and proof versions live in a separate database
from Studio and Client Gallery.

Build the frontend with Node 20.19+ or 22.12+. Install the backend dependencies
and run the service from this directory in the website checkout.

```sh
(cd frontend && npm ci && npm run build)
python -m pip install -r requirements.txt
FOLIO_DATA=/var/lib/folio FOLIO_ADMIN_KEY=/run/secrets/folio-admin.key python server/folio_app.py
```

The default listener is `127.0.0.1:8048`. Set `HOST` or `PORT` to override it.
Album text rendering uses DejaVu Serif and Sans from the host's
`fonts-dejavu-core` package. Keep the data directory writable only by the
service account. The operator state API requires an admin key file, and new
workspaces start empty.

Configure Studio's public FolioWorks URL in Studio's workspace state. An
album link preserves the active workspace and the selected album. The editor
and client proof routes load from FolioWorks' own build.

# Studio Manager and Client Gallery

Studio covers projects, contacts, messages, invoices, calendars, booking
session types, questionnaires, galleries, sharing, and marketing. Album
design runs in the independent [FolioWorks](../folioworks_web/) application.

Build the Studio frontend with Node 20.19+ or 22.12+.

```sh
(cd frontend && npm ci && npm run build)
```

From the website checkout, install the dependencies and start the application
from this directory.

```sh
python -m pip install -r requirements.txt
STUDIO_DATA=/var/lib/studio STUDIO_ADMIN_KEY=/run/secrets/studio-admin.key python server/app.py
```

Use `PORT` to select the listener. Data directories contain SQLite state and
uploaded/generated media. Keep source and dependencies read-only and use a
dedicated service UID. New Studio workspaces are empty unless the operator
supplies `seed.json`. Task data, private feedback rules and evaluation code
stay outside the website repository.

The operator-only `/api/state` endpoint requires `X-Admin-Token`. Configure
public suite URLs (`folio_url`, `mailhub_url`, `teamchat_url`, `vaultbank_url`) in
workspace state. Links preserve the native workspace identity. Use HTTPS for
normal browser APIs such as clipboard access and `crypto.randomUUID`.

Studio runs standalone. Without a MailHub connection, automatic mail sync and
mail dispatch stay idle. Actions requiring mail delivery return a service-unavailable
response. For native MailHub integration, set `MAILHUB_ORIGIN` to its service origin. Studio
sends and replies through MailHub's ordinary mail API and delivers contact-form
and owner-activity notifications with `POST /api/mail/deliver`
(`mailhub_web/EXCHANGE.md`). New mail in conversations already in the Studio
Inbox is projected there from the mailbox state. Public document links
use `STUDIO_PUBLIC_ORIGIN` and explicitly configured trusted origins.

`node --test frontend/tests/*.test.mjs` checks configured suite routing. Native
browser QA should also cover gallery upload/download, client password access,
photo comments, booking creation, questionnaire invitations, and links to
configured FolioWorks albums.

# Private Slides service

A standalone shared-presentation viewer with workspace membership, login,
image/text/notes access and durable storage. It has no task or ReviewSphere
imports, bundled research presentation, HF account token or document renderer.
It starts with an empty presentation library.

Build with `docker build slides_web` or use the research Compose service. Set
`SLIDES_OPERATOR_TOKEN`, `SLIDES_PUBLIC_ORIGIN`, `SLIDES_DATA` and
`OSWORLD_DEV_WEB_COMMIT` through private operator configuration. Dependencies are
pinned in `requirements.lock`. Run one service process with its data volume.

## Operator API

All operator requests use `Authorization: Bearer <operator token>`.

- `POST /api/operator/workspaces`: `{id,members}` provisions the website-defined
  accounts. It returns `{id,presentations:[]}` for a new workspace.
- `POST /api/operator/workspaces/{id}/presentations`: `{key,source}` imports a
  presentation. `source` supplies `{url,bytes,sha256}` for one exact HF file,
  normally a short-lived CDN capability signed by the task's controller.
  Only HTTPS HF/HF-CDN hosts are allowed; redirects are not followed. The server
  downloads directly, checks the declared size/digest, validates the ZIP and
  stores it durably. HF downloads honor operator-configured `HTTP_PROXY` and
  `HTTPS_PROXY`; TLS verification remains enabled. No HF account token is accepted or required. Transient URLs
  are not retained in the database or returned to viewers.
- `GET /api/operator/workspaces/{id}` lists that workspace's stored presentations.

For offline deployments, set `SLIDES_ARCHIVE_DIRECTORY` to a read-only mount.
Import an exact `{bytes,sha256}` pin for `<sha256>.zip` in that directory.
This mode rejects URL imports and verifies the archive before publishing it.

A presentation ZIP contains `document.json` with a `title` and `slides` list.
Each slide has `page` (one-based, consecutive), `title`, `semantic_text`, `note`
and `image_file` naming its PNG inside the ZIP. There are no unrelated files,
links or traversal paths. The archive ceiling is 20 MB, 50 MB expanded, with up
to 100 pages and 102 ZIP entries. A rejected import publishes no partial deck.
Repeating the same key/digest reuses the stored presentation; another digest at
that key returns 409. A restart needs neither the original URL nor HF access.

Members open `/presentation/d/{workspace}.{key}/edit` and sign in using the
existing laboratory account. Metadata and page images enforce workspace
membership. The service simulates private shared viewing; Google Drive sync and
slide authoring are outside this interface. ReviewSphere may coordinate native
provisioning but hosts no presentation pages or image endpoints.

Tests: `python -m pytest -q slides_web/test_app.py`. Tests generate small generic
bundles; actual task decks and restored-asset evidence live outside this repo.

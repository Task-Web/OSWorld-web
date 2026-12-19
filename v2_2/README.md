# OSWorld websites

This directory contains the mock websites, shared runtimes and Docker
builds used by OSWorld. You can pull a released image, build a component
from source, or transfer images to a machine without registry access.
The harness selects components for each task and supplies runtime data,
routing and NPC configuration.

## Pull a release

Use a Linux amd64 Docker host. Run all commands from `v2_2/`.
Listing the [20261219 release](docs/releases/20261219.json) needs only
Python 3.10+. Its 69 components share one date tag. For example, the Meridian
image is `ghcr.io/xlang-ai/osworld-web/meridian:20261219`.

```sh
python3 scripts/web_images.py list --all
docker login ghcr.io
python3 scripts/web_images.py pull --image meridian --image nginx-base --version 20261219
```

The preview packages are private. Use an account with package read access.
The CLI defaults to the newest dated manifest in this checkout. It verifies
image identity against that manifest. To choose images by task ID, use the
task runner's CLI.

See [deployment and release instructions](docs/web-images.md) for offline
export and import, private registry mirrors and publishing a new date.

## Build locally

Use Python 3.12+ and Docker Buildx with the default local builder. A source archive of this directory is sufficient. The builder prepares base images locally and needs
no AWS credentials or access to the task repository. A cold build needs
network access to upstream registries and package servers.

```sh
python3 scripts/build_web.py --list
python3 scripts/build_web.py --dry-run workplace-products
python3 scripts/build_web.py mailhub-frontend mailhub-backend
docker image inspect osworld-web-local/mailhub-backend:dev
```

The first command lists each component, its directory and its direct base
dependencies. The builder builds shared dependencies once per invocation.
Choose a different local tag with `--tag NAME`. Direct Dockerfile builds
can require private GHCR access. Use the builder for Overleaf and the
localized wedding frontend so their build-only parents are available.

| What you need | Where to look |
| --- | --- |
| Site and runtime build directories | [Component index](scripts/site_builds.json) and `build_web.py --list` |
| Base images and build-only parents | [Base lockfile](base/base-images.lock.json) |
| Third-party services such as GitLab and Caddy | [Upstream images](scripts/upstream_images.json) |
| Published component names and tags | [Release manifests](docs/releases/) |

### Build the full release locally

```sh
python3 scripts/build_web.py --all --dry-run
python3 scripts/build_web.py --all --inputs "$INPUTS"
python3 scripts/build_web.py --all --inputs "$INPUTS" --tag 20270115
```

Only `--push-ghcr OWNER` enables uploads. A date alone simply sets the local
tag. Without `--tag`, the output is `osworld-web-local/<name>:dev`.
Local builds leave the release manifests unchanged.

The release currently includes 52 source-built images, five pinned upstream
images and twelve Rental services. The builder resolves dependencies, lets
BuildKit reuse cached layers, fetches missing upstream images and prepares
Rental services automatically. Build-only parents stay local. The source
inventory shown by `--list` also includes individual development targets.

For a fresh machine, set `INPUTS` to a directory containing the four site
snapshots below and the [four Rental image bundles](rental_workplace_suite/README.md).
The builder skips the bundle import when Docker already has all the verified
Rental inputs. Use a dedicated daemon if imported tags would conflict with
your own images. Allow space for large images such as GitLab and OnlyOffice.

To upload, follow the [single-command release guide](docs/web-images.md#publish-a-date-tag).

### Builds that need gated data

Four components use approved snapshots from the gated Hugging Face dataset
`xlangai/osworld_v2_2_assets_gated`. Follow each guide for the dataset
revision and filename. Keep downloads outside this tree and keep the
derived images private. The Concert snapshot includes role prompts.

| Component | Build inputs |
| --- | --- |
| `concert-marketplaces` | [Concert sites](concert_marketplaces_suite/README.md) |
| `rental-workplace` | [Rental application and twelve auxiliary services](rental_workplace_suite/README.md) |
| `researchdesk-funding`, `researchdesk-external` | [ResearchDesk sites](researchdesk_suite/README.md) |

Set `INPUTS` to the directory containing the archives. The builder checks
the selected archives and creates temporary Docker contexts.

```sh
python3 scripts/build_web.py --inputs "$INPUTS" rental-workplace
python3 scripts/build_web.py --inputs "$INPUTS" researchdesk-funding researchdesk-external
python3 scripts/build_web.py --inputs "$INPUTS" concert-marketplaces
```

Use `python3 scripts/build_web.py --all --dry-run` to inspect the release
source build plan. Running it without `--dry-run` requires `--inputs` and
enough disk space for large builds such as OnlyOffice.

## Check a change

```sh
python3 scripts/audit_websites.py --all
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Set `OSWORLD_WEB_INPUTS` to the archive directory to include the independent
source preparation test. Build each changed component and check it with
the runtime inputs it needs before [publishing](docs/web-images.md#publish-a-date-tag).

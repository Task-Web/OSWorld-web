# OSWorld websites

This directory contains the mock websites, shared runtimes and Docker
builds used by OSWorld. You can pull a released image, build a component
from source, or transfer images to a machine without registry access.
The harness selects components for each task and supplies runtime data,
routing and NPC configuration.

## Public image distribution

We plan to publish all 70 images in the 20261219 release under
`ghcr.io/task-web/osworld-web/` for anonymous pulls. This includes images
built from gated Hugging Face snapshots. Anyone who pulls an image will
also have access to the files in its layers.

## Pull the current preview

Use a Linux amd64 Docker host. Run all commands from `v2_2/`.
Listing the [20261219 release](docs/releases/20261219.json) needs only
Python 3.10+. Its 70 components share one date tag. For example, the Meridian
image is `ghcr.io/xlang-ai/osworld-web/meridian:20261219`.

```sh
python3 scripts/web_images.py list --all
docker login ghcr.io
python3 scripts/web_images.py pull --image meridian --image nginx-base --version 20261219
```

The current manifest still points to the xlang-ai preview. Use an account
with package read access until the public packages are available.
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
can require private GHCR access. Use the builder for the localized wedding
frontend so its build-only parent is available.

| What you need | Where to look |
| --- | --- |
| Site and runtime build directories | [Component index](scripts/site_builds.json) and `build_web.py --list` |
| Base images and build-only parents | [Base lockfile](base/base-images.lock.json) |
| Third-party services such as GitLab and Caddy | [Upstream images](scripts/upstream_images.json) |
| Published component names and tags | [Release manifests](docs/releases/) |

### Build the full release locally

Request access to the [gated Hugging Face dataset](https://huggingface.co/datasets/xlangai/osworld_v2_2_assets_gated)
and sign in once with the approved account. Use the same Python environment
for the CLI and the builder.

```sh
python3 -m pip install "huggingface_hub>=0.34"
hf auth login
python3 scripts/build_web.py --all
```

The builder downloads missing snapshots, verifies SHA-256 checksums and
reuses valid files under `$XDG_CACHE_HOME/osworld-web/inputs` (by default
`~/.cache/osworld-web/inputs`). A fresh build needs up to 2.26 GB of gated
archives. The builder skips the four Rental bundles if Docker already has
the verified service images. Ordinary sites such as `ads-manager` need no
Hugging Face login or Python client.

```sh
python3 scripts/build_web.py --all --dry-run
python3 scripts/build_web.py --all --tag 20270115
```

Only `--push-ghcr OWNER` enables uploads. A date alone simply sets the local
tag. Without `--tag`, the output is `osworld-web-local/<name>:dev`.
Local builds leave the release manifests unchanged.

The release currently includes 52 source-built images, five pinned upstream
images and twelve Rental services. The builder resolves dependencies, lets
BuildKit reuse cached layers, fetches missing upstream images and prepares
Rental services automatically. Build-only parents stay local. The source
inventory shown by `--list` also includes individual development targets.

Use a dedicated Docker daemon if imported Rental tags would conflict with
your own images. Allow space for large images such as GitLab and OnlyOffice.

To upload, follow the [single-command release guide](docs/web-images.md#publish-a-date-tag).

### Builds that need gated data

Four components use approved snapshots from the gated Hugging Face dataset
`xlangai/osworld_v2_2_assets_gated`. Follow each guide for the dataset
revision and filename. Keep downloaded archives outside this tree. The gated download
requires approval only when fetching build inputs. The Concert image includes
the archived catalog and role prompts.

| Component | Build inputs |
| --- | --- |
| `concert-marketplaces` | [Concert sites](concert_marketplaces_suite/README.md) |
| `rental-workplace` | [Rental application and twelve auxiliary services](rental_workplace_suite/README.md) |
| `researchdesk-funding`, `researchdesk-external` | [ResearchDesk sites](researchdesk_suite/README.md) |

To use local archives exclusively, set `INPUTS` to a directory containing
the required snapshots and, for a full build on a fresh machine, the
[four Rental bundles](rental_workplace_suite/README.md). With `--inputs`,
missing or corrupt archives stop the build. Docker may still need network
access for upstream images and packages.

```sh
python3 scripts/build_web.py --all --inputs "$INPUTS"
python3 scripts/build_web.py --inputs "$INPUTS" rental-workplace
```

To inspect the build plan without downloading archives or running Docker,
use `python3 scripts/build_web.py --all --dry-run`. For a full build, omit
`--inputs` to let the builder fetch missing archives from Hugging Face.

## Check a change

```sh
python3 scripts/audit_websites.py --all
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Set `OSWORLD_WEB_INPUTS` to the archive directory to include the independent
source preparation test. Build each changed component and check it with
the runtime inputs it needs before [publishing](docs/web-images.md#publish-a-date-tag).

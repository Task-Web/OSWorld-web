# Website image reference

Run the commands below from `v2_2/`. See the [quick start](../README.md)
for local builds or [publish to your own GHCR namespace and configure
the runner](publish-ghcr.md).

## Build inputs

A full build downloads up to 2.26 GB of gated archives in addition to Docker
layers. The builder checks SHA-256 values and reuses files in
`$XDG_CACHE_HOME/osworld-web/inputs` (default `~/.cache/osworld-web/inputs`).
Allow additional disk space for GitLab and ONLYOFFICE.

| Component | Build inputs |
| --- | --- |
| `concert-marketplaces` | [Concert sites](../concert_marketplaces_suite/README.md) |
| `rental-workplace` | [Rental application and twelve auxiliary services](../rental_workplace_suite/README.md) |
| `researchdesk-funding`, `researchdesk-external` | [ResearchDesk sites](../researchdesk_suite/README.md) |

To use local archives exclusively, set `INPUTS` to a directory containing
the required snapshots and, for a full build on a fresh machine, the
[four Rental bundles](../rental_workplace_suite/README.md). With `--inputs`,
missing or corrupt archives stop the build. Docker may still need network
access for upstream images and packages.

```sh
python3 scripts/build_web.py --all --inputs "$INPUTS"
python3 scripts/build_web.py --inputs "$INPUTS" rental-workplace
```

## Deploy prebuilt images

| Machine with package access | How the companion gets images |
| --- | --- |
| Companion | Log in and run `pull` on the companion. |
| Controller | Enable the Harness relay. The companion downloads missing dated images. |
| Separate download host | Run `export` there, then `import` on the offline companion. |

## Choose images

```bash
python3 scripts/web_images.py list --image meridian --image nginx-base
python3 scripts/web_images.py list --image meridian --image nginx-base --version 20261219
python3 scripts/web_images.py list --all
```

The default is the newest valid YYYYMMDD filename directly under
`docs/releases/` in this checkout. The CLI does not query GitHub for newer
releases. Pass `--version YYYYMMDD` to select a local release or
`--manifest PATH` to select a specific manifest. Use repeated `--image NAME`
flags for a subset. Only dated release manifests (schema 2) are supported.

The selected manifest supplies both the organization and the date.
For example, the bundled `20261219` manifest resolves `meridian` to
`ghcr.io/xlang-ai/osworld-web/meridian:20261219`. Logging in only
authenticates the pull. To pull from another organization, pass its
generated manifest explicitly:

```bash
python3 scripts/web_images.py pull --manifest docs/releases/20270115.json --image meridian
```

For task-based selection, use the [OSWorld-V2 runner CLI](publish-ghcr.md#4-check-the-runner-and-restart-the-relay).

## Pull on a connected machine

For private packages, sign in with an account that has package read access.
Skip login for public packages.

```bash
docker login ghcr.io
python3 scripts/web_images.py pull --image meridian --image nginx-base
```

Run this on the machine whose Docker daemon will start the websites. A pull on a laptop leaves a remote companion unchanged. For isolated companions, follow the next section or use the optional Harness relay.

## Transfer to an offline machine

Export checks each tagged image against the release, then saves a Docker
archive and a checksum file for each component. Offline tags keep the date
with the `osworld-web/` prefix. Each archive includes its dependencies, so
reserve room for shared layers to appear more than once.

```bash
python3 scripts/web_images.py export --image meridian --image nginx-base --dir ./bundle
```

Copy the bundle, this checkout's scripts directory and its matching manifest over a trusted channel. Keep the same directory layout or supply `--manifest`. Checksums detect accidental damage. Only load archives from a trusted producer. Never copy the Docker login configuration.

On the destination, point Docker at the companion's daemon and run

```bash
python3 scripts/web_images.py import --image meridian --image nginx-base --dir ./bundle
```

The import reads local files only. It checks each archive's checksum, tag and pinned configuration before loading, then checks the platform and image identity in Docker. A failed command exits nonzero. Earlier successful images remain available. Replace damaged files and repeat the command. Always use the same manifest on both sides.

## Mirror to a registry

Use Skopeo with read access to the source and write access to the destination.
Replace `lab` with the destination project. The destination must preserve
the original manifest digests.

```bash
python3 scripts/web_images.py mirror --all --to harbor.example/lab/osworld-web
```

The command copies images and verifies matching tags. It leaves the source
manifest and runner configuration unchanged. For a runner using
`runner/web_release.json`, set `registry` to the destination prefix without
a URL scheme and keep the original `version`. Restart the Host Artifact Relay
with the same settings. Its `--oci_upstream_url` option selects a backup.

## Verify a release

Use the date you published or pass the publisher's JSON file with
`--manifest PATH` instead of `--version`. Verification needs Skopeo.

```bash
python3 scripts/web_images.py verify --all --version "$VERSION"
```

Share the generated manifest with users. It records the source commit,
registry, version, image digests and configuration IDs. Rebuilding may
change the digests. For a public release, test a pull on a clean machine
without a registry login.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| A preview pull is denied | Check package read access or [build locally](../README.md#build-locally). |
| A build input is missing | Check dataset approval and the active Python environment. With `--inputs`, provide every required archive. |
| The release file already exists | Choose an unused date. The publisher will not overwrite an existing manifest. |
| An upload stops partway through | Retry with the same date, inputs and build cache. Matching tags are reused. Investigate conflicting tags before publishing again. |
| A companion still uses an older image | Check the release date on both the runner and the relay, then test with a fresh companion and an empty relay cache. |

## Check source changes

```bash
python3 scripts/audit_websites.py --all
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Set `OSWORLD_WEB_INPUTS` to your archive directory to include the independent
source preparation test.

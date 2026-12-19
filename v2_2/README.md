# OSWorld Web V2.2

Build individual website components or publish the full set of Docker images
to your own GitHub Container Registry (GHCR). The OSWorld runner starts the
services and supplies each task's data and routing.

## Build locally

Use Linux amd64, Python 3.12+ and Docker Engine with Buildx. From the
repository root, build a sample component without signing in:

```bash
cd v2_2
python3 scripts/build_web.py ads-manager
```

The image is now available locally as `osworld-web-local/ads-manager:dev`.
Run `python3 scripts/build_web.py --list` to find other component names.
Run all remaining commands from `v2_2/`.

## Build all images

Request access to the [Hugging Face build inputs](https://huggingface.co/datasets/xlangai/osworld_v2_2_assets_gated).
In a Python virtual environment, sign in once with the approved account:

```bash
python3 -m pip install 'huggingface_hub>=0.34'
hf auth login
```

For a local build, run the following command. To publish directly, skip
to the next section.

```bash
python3 scripts/build_web.py --all
```

## Build and publish to GHCR

See [Publish to your organization and configure OSWorld-V2](docs/publish-ghcr.md)
for a worked example. After publishing, set `registry` and `version` in
the OSWorld-V2 runner's `runner/web_release.json` and restart the Host
Artifact Relay.

Install Skopeo and use Docker with support for `--platform` on both
`docker image inspect` and `docker push`. Sign in with package read and
write access. Use your lowercase GitHub username or organization name
and an unused release date in `YYYYMMDD` format.

```bash
docker login ghcr.io
skopeo login ghcr.io
OWNER=example-org
VERSION=20270115
python3 scripts/build_web.py --all --tag "$VERSION" --push-ghcr "$OWNER"
```

This command prepares all 70 images, uploads them to
`ghcr.io/<owner>/osworld-web`, verifies the uploads and writes
`docs/releases/<date>.json`. Add `--dry-run` to preview the targets.

Check redistribution rights before sharing images. Anyone who can pull an
image can extract its files, including gated data. The script leaves package
visibility unchanged.

## Use prebuilt images

The [20261219 preview](docs/releases/20261219.json) requires package read
access. You can list its images without signing in:

```bash
python3 scripts/web_images.py list --all --version 20261219
```

See the [image reference](docs/web-images.md) for build inputs, downloads,
offline transfer, registry mirrors, verification and troubleshooting.

# OSWorld Web V2.2

## Pull a website image

All 70 Linux amd64 images in the [20261219 release](docs/releases/20261219.json)
are public. Pull a component without a GitHub account or Hugging Face token.

```bash
docker pull ghcr.io/task-web/osworld-web/meridian:20261219
```

The OSWorld runner starts the services and supplies task data and routing.
To list the release and download multiple components from the repository root:

```bash
cd v2_2
python3 scripts/web_images.py list --all
python3 scripts/web_images.py pull --image meridian --image nginx-base
```

See the [image reference](docs/web-images.md) for offline transfer, mirrors
and verification. Run the remaining commands from `v2_2/`.

## Build locally

Use Linux amd64, Python 3.12+ and Docker Engine with Buildx. Build a sample component without signing in:

```bash
python3 scripts/build_web.py ads-manager
```

The image is now available locally as `osworld-web-local/ads-manager:dev`.
Run `python3 scripts/build_web.py --list` to find other component names.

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

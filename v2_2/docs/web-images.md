# Deploy website images without AWS

The [private 20261219 preview](releases/20261219.json) includes all eight Web Companion bases. Its 70 packages have one release tag each.
The Eventix entry records its own `source_commit` because it joined the preview after the original build.
The source baseline is recorded separately from the release tooling. Existing images were promoted without rebuilding. The seven shared
components use one version each. Rental uses twelve `rental-*` auxiliary
images. Harbor uses `harbor-gitlab` and `harbor-gateway`.

Use a Linux amd64 Docker host with Python 3.10+ and Docker Engine with Compose v2. Run these examples from `v2_2/`. Listing needs only Python.

Choose a deployment path based on which machine can reach GHCR.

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

For selection by finalized task ID, use the task runner CLI.

## Pull on a connected machine

Ask the package owner for read access to the private packages on GHCR. Use your GitHub username and a token with `read:packages`. Supply the token at Docker's password prompt. Use a credential helper or a temporary Docker configuration on shared hosts.

```bash
docker login ghcr.io -u YOUR_GITHUB_USERNAME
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
docker logout ghcr.io
```

Copy the bundle, this checkout's scripts directory and its matching manifest over a trusted channel. Keep the same directory layout or supply `--manifest`. Checksums detect accidental damage. Only load archives from a trusted producer. Never copy the Docker login configuration.

On the destination, point Docker at the companion's daemon and run

```bash
python3 scripts/web_images.py import --image meridian --image nginx-base --dir ./bundle
```

The import reads local files only. It checks each archive's checksum, tag and pinned configuration before loading, then checks the platform and image identity in Docker. A failed command exits nonzero. Earlier successful images remain available. Replace damaged files and repeat the command. Always use the same manifest on both sides.

## Mirror to a registry

Sign in to both endpoints with Skopeo. Use an existing private project.
Replace `lab` with the Harbor project name. On the controller select
`--oci_upstream_url https://harbor.example/lab --oci_auth_mode none` for a
network-local mirror with anonymous reads. For a private mirror requiring
authentication, use an authenticated download host and the offline import
path above. Do not put credentials in the URL.

```bash
python3 scripts/web_images.py mirror --all --to harbor.example/lab/osworld-web
```

Use `--image meridian --image nginx-base` in place of `--all` for these two components. Repeated runs verify
matching tags and refuse conflicting content. The target must support the
original OCI manifest format.

## Publish a date tag

Run these commands from `v2_2/`. Start from a clean source commit on a Linux amd64 build host. Follow the
[Hugging Face setup instructions](../README.md#build-the-full-release-locally). Use Docker with
Buildx and support for `docker image inspect --platform` and
`docker push --platform`. Install Skopeo and sign in to GHCR with permission
to read and write the target packages. Use a single publisher per date.

```sh
docker login ghcr.io
skopeo login ghcr.io
version=20270115  # example only
python3 scripts/build_web.py --all --tag "$version" --push-ghcr xlang-ai
```

Add `--dry-run` to print the build and upload plan without contacting Docker,
Hugging Face or GHCR. Use `--inputs DIR` to supply local archives and skip
Hugging Face downloads. Omit `--push-ghcr xlang-ai` for a local build with the same tag.

The command prepares all components before uploading any of them. It pushes
only the Linux amd64 images under the requested date and reads back each
manifest. An existing remote tag must match the local image. A failed upload
can leave some remote tags in place. Retry with the same build cache and
inputs to reuse identical images. If a tag differs, investigate before
choosing a new date.

After every image passes verification, the command writes
`docs/releases/YYYYMMDD.json`. The manifest records the source commit and
the actual registry digests. An existing release file is never overwritten.
For a source archive without Git metadata, supply `--source-commit` with the
original 40-character commit ID. The command does not create a Git tag,
change package visibility or switch the task runner to a new version.

To repeat the checks and exercise the shared services, run

```sh
python3 scripts/web_images.py verify --all --version "$version"
bash scripts/check_shared_web.sh "$version"
```

Review and commit the generated manifest before updating the task runner.
For individual development uploads, select explicit components and a
non-default tag. These uploads do not create a release manifest.

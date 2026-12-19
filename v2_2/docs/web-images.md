# Deploy website images without AWS

The [private 20261219 preview](releases/20261219.json) includes all eight Web Companion bases. Its 69 packages have one release tag each.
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
`--manifest PATH` to select a dated candidate. Use repeated `--image NAME`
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

Use one publisher at a time. Start from a clean website source commit.
When preparing a release from a source archive, pass the full commit ID
of that archive to `prepare_web_release.py --source-commit`. A Git checkout
defaults to its own HEAD. Building and downloading images never require Git.
Run the following commands from `v2_2/`. A new version reuses all unchanged
images. Stage changed images first and review package ownership and visibility.
The scripts never change repository or package visibility.

```bash
set -e
version=20261220   # example for the next release
skopeo login ghcr.io
docker login ghcr.io
python3 scripts/build_web.py --push-ghcr xlang-ai --tag candidate-$version teamchat-backend
manifest=$(python3 scripts/prepare_web_release.py --version "$version" --update "teamchat-backend=candidate-$version")
python3 scripts/web_images.py publish --all --manifest "$manifest"
python3 scripts/web_images.py verify --all --manifest "$manifest"
bash scripts/check_shared_web.sh "$version"
mv -n "$manifest" "docs/releases/$version.json"
```

Repeat `--update NAME=TAG` for each changed or new component. By default
the previous release is the newest local dated manifest. Use `--previous PATH`
to choose a different starting point. The candidate stays in
`docs/releases/candidates/` until verification succeeds. If publication
fails, reuse that candidate for the retry. Check the final file before
committing it and tagging the reviewed website commit with the same date.
A registry administrator can move tags, so keep published tags protected.

The source commit identifies the website checkout used to prepare the
release. Each unchanged image keeps its original content. The runner can
adopt the date later, independently of publication.

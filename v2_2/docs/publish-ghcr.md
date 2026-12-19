# Publish website images to your organization and use them in OSWorld V2.2

This example publishes the website images to `ghcr.io/example-org/osworld-web`
with the tag `20270115`. Replace `example-org` with your organization's
lowercase GitHub name and choose an unused date in `YYYYMMDD` format.

You will work in two checkouts. Publishing in the first does not change
the runner in the second.

| Where | File | Purpose |
| --- | --- | --- |
| OSWorld-web | `v2_2/docs/releases/20270115.json` | The publisher generates this manifest. It tells the download and verification tools where to find each image and which digests to expect. |
| OSWorld-V2 | [`runner/web_release.json`](https://github.com/xlang-ai/OSWorld-V2/blob/dd22699b1d42d09f4269371550e0efb13f079c63/runner/web_release.json) | You set the global registry and version here. The V2.2 runner and Host Artifact Relay read this file. |

If someone else has published the images, get their release manifest and
start at [step 2](#2-verify-the-release).

## 1. Build and publish from OSWorld-web

Start in `OSWorld-web/v2_2` on a Linux amd64 build host. Follow the
[build input setup](../README.md#build-all-images) to sign in to Hugging
Face. Install Skopeo and use a Docker version that supports `--platform`
for both `docker image inspect` and `docker push`. Your account needs
permission to create packages in the destination organization and read
and write the target packages. Check redistribution rights for bundled
data before sharing the images.

Use a clean source checkout. The publisher records the Git commit and
refuses to overwrite an existing release manifest, including the bundled
`20261219` preview. Run the following in Bash:

```bash
OWNER=example-org
VERSION=20270115
docker login ghcr.io
skopeo login ghcr.io
python3 scripts/build_web.py --all --tag "$VERSION" --push-ghcr "$OWNER"
```

This one command builds or prepares the full image set, pushes it and
checks the uploaded images. Add `--dry-run` to preview the destinations
before uploading. For this example, expect a release manifest at
`docs/releases/20270115.json` and image references such as
`ghcr.io/example-org/osworld-web/nginx-base:20270115`.

Publishing does not change package visibility. For anonymous downloads,
a package administrator must make each intended package public. Review
all retained versions first. [GitHub does not let you make a public
package private again](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).

## 2. Verify the release

Still in `OSWorld-web/v2_2`, use the generated manifest. If you received
it separately, point `MANIFEST` at that file.

```bash
MANIFEST=docs/releases/20270115.json
python3 scripts/web_images.py list --manifest "$MANIFEST" --image nginx-base
python3 scripts/web_images.py verify --manifest "$MANIFEST" --all
```

Check that the first command prints your organization's image reference.
The second checks every remote manifest and configuration ID against the
file. For public releases, also test a pull on a machine without GHCR
credentials. Share the generated JSON file with users who need to verify
or download the images.

## 3. Point OSWorld-V2 at your registry

Switch to the **OSWorld-V2** checkout used to launch the benchmark.
These instructions target the staged runner in
[OSWorld-V2 PR #518](https://github.com/xlang-ai/OSWorld-V2/pull/518).
If your checkout lacks the configuration file, use a revision containing
the V2.2 runner.

Edit [`runner/web_release.json`](https://github.com/xlang-ai/OSWorld-V2/blob/dd22699b1d42d09f4269371550e0efb13f079c63/runner/web_release.json).
Copy just the two top-level fields `registry` and `version` from the
verified release manifest. For this example the complete file is:

```json
{
  "registry": "ghcr.io/example-org/osworld-web",
  "version": "20270115"
}
```

Keep the `/osworld-web` suffix, omit `https://` and quote the date.
This setting applies to every website task using this checkout. Each
task's `web_images.json` already identifies the components it needs.
Leave those files unchanged.

## 4. Check the runner and restart the relay

From the **OSWorld-V2 repository root**, use the runner's task-based
image tool. Set `TASKS_DIR` to the directory containing your downloaded
task folders and `TASK_ID` to a website task folder with `web_images.json`.

```bash
TASKS_DIR=/path/to/osworld_v2_2_tasks
TASK_ID=your-task-folder
uv run --frozen python scripts/web_images.py list \
  --tasks_dir "$TASKS_DIR" --task "$TASK_ID"
```

Every line should begin with `ghcr.io/example-org/osworld-web/` and end
in `:20270115`. This checks address resolution without starting a VM.
The two repositories both provide a script named `web_images.py`.
If the CLI asks for `--image` or `--all`, you are still in OSWorld-web.

If the Host Artifact Relay runs from another checkout, update its copy
of `runner/web_release.json` too. Restart the relay using your existing
controller settings and the [V2.2 runner quick start](https://github.com/xlang-ai/OSWorld-V2/blob/dd22699b1d42d09f4269371550e0efb13f079c63/docs/QUICKSTART_V2_2.md).

| GHCR access | Relay options in PR #518 |
| --- | --- |
| Public | Use `--oci_auth_mode ghcr`. Omit the GHCR username and token file, including any values supplied through environment variables. |
| Private | Use `--oci_auth_mode ghcr --oci_ghcr_user USER --oci_ghcr_token_file PATH`. Keep the token file on the controller and use an account with package read access. |

In GHCR mode, `--oci_upstream_url` sets a backup for missing images.
Use the global JSON file to select the primary registry. A Docker login
on the build host does not authenticate a separate relay.

Finally, start a website task with a fresh companion and an empty test
relay cache. Confirm that setup pulls a missing component from the new
release and starts the site. A successful local build or image listing
alone does not test the relay's access.

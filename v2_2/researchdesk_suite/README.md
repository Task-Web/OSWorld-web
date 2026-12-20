# ResearchDesk

The funding and external services have separate image names. Both use the
same ResearchDesk snapshot, TeamChat backend and [local client](frontend/).
The runner provides the task adapter, state and NPC settings at launch.

Download the following files from the gated dataset
`xlangai/osworld_v2_2_assets_gated` at revision
`61a0eda5197deb9760e1fac4519eeb5c332d9f93`. Save the files outside this
repository under the names shown. Only the requested image needs its input.

| Dataset path | Filename under $INPUTS |
| --- | --- |
| `081/sites.tar.gz` | `researchdesk-funding.tar.gz` |
| `082/sites.tar.gz` | `researchdesk-external.tar.gz` |

From `v2_2/`, use Python 3.12+ and Docker with BuildKit.

```sh
python3 scripts/build_web.py --inputs "$INPUTS" researchdesk-funding researchdesk-external
```

The builder checks the archive SHA-256 before extracting the two sites.
It substitutes [offline images](offline_images.py) for remote placeholders.
The Node stage runs the client tests and compiles the frontend. All client
changes are already in the source tree. A source archive works without Git.
The public release will include both ResearchDesk images. Pulling them
will not require access to the gated dataset.

# Rental Workplace

The application combines [the shared site](../rental_suite/), [the server](server/)
and the web files in the runtime archive. The server and [phone handler](voice/agi.py)
are included here from revision `2c46c51149c705fc4a7d3826f753ce00d3035d9e` of
the task repository. Build directly from this source tree with Python 3.12+ and Docker.

## Inputs

Download the required archives from `xlangai/osworld_v2_2_assets_gated`,
revision `e98fd463a7f4c6ec9a2f2ca23c70c6f810193bae`. Verify each checksum before use.
Keep downloaded archives outside the checkout. The public release will
include the application image and all twelve auxiliary service images.

| Dataset path | Bytes | SHA-256 |
| --- | ---: | --- |
| `026/cfe33dedefab7238/runtime.tar.gz` | 28812300 | `cfe33dedefab7238389e5d7d8747d04be411b876021be8f725aea598e2055a4e` |
| `026/runtime/offline-20261206/cc470794f2fe1d21/images-core.tar.gz` | 214402862 | `cc470794f2fe1d214794171707a635518a7d711cfb3862551e7366bb42081d95` |
| `026/runtime/offline-20261206/67a2fd3638876909/images-cloud.tar.gz` | 642360983 | `67a2fd3638876909fe6b41eb70c690baa6858df21bac1bb3cd37eccbef5730ec` |
| `026/runtime/offline-20261206/4d9024772fbc38a0/images-market.tar.gz` | 452985372 | `4d9024772fbc38a0e7f5d7def22889736685279a553e490363055c79d301ef3d` |
| `026/runtime/offline-20261206/5383fdf7a1579631/images-comms.tar.gz` | 830687373 | `5383fdf7a1579631574171f4a1f375cd0cf8ae22258e2fa04bea922646227c1c` |

## Application

Save the runtime archive as `$INPUTS/rental-workplace.tar.gz` outside the
checkout. Run from `v2_2/`.

```sh
python3 scripts/build_web.py --inputs "$INPUTS" rental-workplace
```

## Twelve auxiliary services

Skip this step when using the dated auxiliary images. To prepare them locally,
save the four image archives under their original filenames in `$INPUTS`.
Use an isolated Docker daemon if the imported tags conflict with local work.

```sh
set -e
for group in core cloud market comms; do
  docker load --input "$INPUTS/images-$group.tar.gz"
done
python3 scripts/rental_images.py --tag dev
```

The script verifies the imported amd64 images against
[the accepted IDs](../scripts/rental_images.json), tags eleven services
and builds `rental-phone` with the included IVR handler and networking disabled.
Use the same `--tag` on both commands to change the default local tag.

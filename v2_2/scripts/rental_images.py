"""Verify the local Rental release bundle and assemble the offline voice service."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


VOICE = Path(__file__).resolve().parents[1] / "rental_workplace_suite/voice"


BUNDLES = {
    "images-core.tar.gz": "cc470794f2fe1d214794171707a635518a7d711cfb3862551e7366bb42081d95",
    "images-cloud.tar.gz": "67a2fd3638876909fe6b41eb70c690baa6858df21bac1bb3cd37eccbef5730ec",
    "images-market.tar.gz": "4d9024772fbc38a0e7f5d7def22889736685279a553e490363055c79d301ef3d",
    "images-comms.tar.gz": "5383fdf7a1579631574171f4a1f375cd0cf8ae22258e2fa04bea922646227c1c"
}
IMAGES = json.loads(Path(__file__).with_suffix(".json").read_text())
TARGETS = {
    "rental-" + ref.split("/")[-1].split(":")[0].replace("voice-base", "phone"): ref
    for ref in IMAGES
}


def ready():
    for ref, accepted in IMAGES.items():
        result = subprocess.run(["docker", "image", "inspect", ref], capture_output=True)
        if result.returncode:
            return False
        image = json.loads(result.stdout)[0]
        if (image["Id"] not in accepted or image["Architecture"] != "amd64"
                or image["Os"] != "linux"):
            return False
    return True


def load_bundles(inputs):
    paths = []
    for name, digest in BUNDLES.items():
        path = inputs / name
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(chunk)
        if sha.hexdigest() != digest:
            raise ValueError(f"Incorrect Rental bundle: {path}")
        paths.append(path)
    for path in paths:
        subprocess.run(["docker", "load", "--input", str(path)], check=True)


def prepare(tag, inputs=None):
    if not ready():
        if inputs is None:
            raise ValueError("Load the Rental bundles first or provide --inputs")
        load_bundles(inputs)
        if not ready():
            raise ValueError("Imported Rental images do not match the approved amd64 images")
    for name, ref in TARGETS.items():
        if name == "rental-phone":
            subprocess.run([
                "docker", "build", "--network=none", "--platform=linux/amd64",
                "--provenance=false", "-t", f"osworld-web-local/rental-phone:{tag}",
                "-f", "-", str(VOICE),
            ], input=f"""FROM {ref}
COPY agi.py /usr/local/bin/rental-ivr
RUN chmod 755 /usr/local/bin/rental-ivr
CMD ["asterisk","-f","-g","-vv"]
""", text=True, check=True)
        else:
            subprocess.run(["docker", "tag", ref, f"osworld-web-local/{name}:{tag}"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="dev", help="Local tag for all twelve auxiliary images")
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    prepare(args.tag, args.inputs)

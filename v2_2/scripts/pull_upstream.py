"""Fetch third-party linux/amd64 images by exact manifest, without AWS."""
import argparse
import json
from pathlib import Path
import subprocess

IMAGES = json.loads(Path(__file__).with_name("upstream_images.json").read_text())

ALIASES = {"gitlab": "harbor-gitlab", "caddy": "harbor-gateway"}
TARGETS = {ALIASES.get(name, name): name for name in IMAGES}


def pull(name, execute, tag="upstream"):
    spec = IMAGES[name]
    source = spec["source"]
    print(name, source, flush=True)
    if execute:
        cached = subprocess.run(["docker", "image", "inspect", source], capture_output=True)
        if cached.returncode:
            subprocess.run(["docker", "pull", "--platform", "linux/amd64", source], check=True)
        actual = json.loads(subprocess.check_output(["docker", "image", "inspect", source]))[0]
        if (actual["Os"], actual["Architecture"]) != ("linux", "amd64"):
            raise ValueError(f"Unexpected platform for {name}")
        if actual["Id"] not in (spec["config_id"], source.split("@")[1]) and actual.get("Descriptor", {}).get(
            "annotations", {}
        ).get("config.digest") != spec["config_id"]:
            raise ValueError(f"Unexpected config for {name}")
        target = ALIASES.get(name, name)
        subprocess.run(["docker", "tag", source, f"osworld-web-local/{target}:{tag}"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    if set(args.names) - IMAGES.keys():
        parser.error("Unknown upstream image")
    for name in args.names or IMAGES:
        pull(name, args.execute)

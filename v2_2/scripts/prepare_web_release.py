"""Create a website release manifest, reusing unchanged images from the previous release."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from dated_release import NAME, REGISTRY, manifest_path, select, valid_date


def candidate(name, tag):
    if not NAME.fullmatch(name) or not re.fullmatch(
        r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag
    ):
        raise ValueError(f"Invalid component or tag: {name}")
    ref = f"docker://{REGISTRY}/{name}:{tag}"
    raw = subprocess.check_output(["skopeo", "inspect", "--raw", ref])
    manifest = json.loads(raw)
    if "config" not in manifest or "layers" not in manifest:
        raise ValueError(f"Expected a single-platform candidate for {name}")
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    config = json.loads(
        subprocess.check_output(
            ["skopeo", "inspect", "--config", ref.rsplit(":", 1)[0] + "@" + digest]
        )
    )
    if (config["os"], config["architecture"]) != ("linux", "amd64"):
        raise ValueError(f"Wrong platform for {name}")
    return {"digest": digest, "config_id": manifest["config"]["digest"]}


def prepare(version, previous, changes, source):
    if not valid_date(version):
        raise ValueError("Expected a valid YYYYMMDD release date")
    base = json.loads(previous.read_text())
    select(base)
    images = base["images"]
    for spec in changes:
        name, tag = spec.split("=", 1)
        images[name] = candidate(name, tag)
    data = dict(
        schema=2,
        registry=REGISTRY,
        version=version,
        websites_commit=source,
        images=images,
    )
    select(data)
    # A candidate must not become the default until the maintainer publishes it.
    target = previous.parent / "candidates" / (version + ".json")
    if previous.with_name(target.name).exists():
        raise FileExistsError("Release already exists: " + version)
    target.parent.mkdir(exist_ok=True)
    with target.open("x") as output:
        json.dump(data, output, sort_keys=True, indent=2)
        output.write("\n")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, metavar="YYYYMMDD")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--source-commit", help="Full website commit ID for a source archive without .git")
    parser.add_argument(
        "--update", action="append", default=[], metavar="NAME=STAGING_TAG"
    )
    args = parser.parse_args()
    if args.source_commit and not re.fullmatch("[0-9a-f]{40}", args.source_commit):
        parser.error("--source-commit must be a full 40-character Git commit ID")
    source = args.source_commit or subprocess.check_output(
        ["git", "-C", str(Path(__file__).resolve().parents[1]), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    print(prepare(args.version, args.previous or manifest_path(), args.update, source))

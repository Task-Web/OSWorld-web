"""Download, transfer and publish dated OSWorld website images."""

import argparse
import dated_release
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from dated_release import REGISTRY


def check_local(item, ref):
    info = json.loads(subprocess.check_output(["docker", "image", "inspect", ref]))[0]
    if info["Os"] + "/" + info["Architecture"] != item["platform"] or (
        not any(
            r.endswith("@" + item["digest"]) for r in (info.get("RepoDigests") or [])
        )
        and info["Id"] not in (item["digest"], item["config_id"])
    ):
        raise ValueError(f"Docker image does not match {item['pull']}")


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_archive(path, item, tag):
    with tarfile.open(path) as archive:
        entries = json.load(archive.extractfile("manifest.json"))
        if len(entries) != 1 or entries[0]["RepoTags"] != [tag]:
            raise ValueError(f"Unexpected Docker tags in {path}")
        config = archive.extractfile(entries[0]["Config"]).read()
        if "sha256:" + hashlib.sha256(config).hexdigest() != item["config_id"]:
            raise ValueError(f"Incorrect Docker config in {path}")


def transfer(command, item, directory):
    ref = item["pull"]
    if command == "list":
        print(ref)
        return
    if command != "import":
        subprocess.run(
            ["docker", "pull", "--platform", item["platform"], ref], check=True
        )
        check_local(item, ref)
        if command == "pull":
            return
    version = item["version"]
    tag = item["repository"] + ":" + version
    path = directory / (item["repository"].split("/")[1] + "-" + version + ".tar")
    sidecar = path.with_suffix(".sha256")
    if command == "export":
        directory.mkdir(parents=True, exist_ok=True)
        subprocess.run(["docker", "tag", ref, tag], check=True)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            staging = Path(tmp) / path.name
            subprocess.run(["docker", "save", "-o", staging, tag], check=True)
            check_archive(staging, item, tag)
            staging.replace(path)
        sidecar.write_text(checksum(path) + "\n")
    else:
        if checksum(path) != sidecar.read_text().strip():
            raise ValueError(f"Checksum mismatch for {path}")
        check_archive(path, item, tag)
        subprocess.run(["docker", "load", "-i", path], check=True)
        check_local(item, tag)
    print(f"{command} {tag}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["list", "pull", "export", "import", "publish", "mirror", "verify"],
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--manifest", type=Path)
    source.add_argument(
        "--version", metavar="YYYYMMDD", help="Default: newest local dated manifest"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--image", action="append", metavar="NAME")
    group.add_argument("--all", action="store_true")
    parser.add_argument("--dir", type=Path, help="Directory of per-image archives")
    parser.add_argument("--to", help="Mirror destination HOST/PROJECT/osworld-web")
    args = parser.parse_args()
    if (args.command == "mirror") != bool(args.to):
        parser.error("--to is required only for mirror")
    if args.command == "publish" and not args.all:
        parser.error("Publish requires --all")
    if (args.command in ("import", "export")) != bool(args.dir):
        parser.error("--dir is required only for export and import")
    try:
        path = args.manifest or dated_release.manifest_path(args.version)
        data = json.loads(path.read_text())
        if dated_release.valid_date(path.stem) and path.stem != data.get("version"):
            raise ValueError("Manifest date does not match filename")
        for item in dated_release.select(data, args.image):
            if args.command == "verify":
                dated_release.verify(item["pull"], item)
            elif args.command in {"mirror", "publish"}:
                dated_release.copy(
                    item, args.to or REGISTRY, publish=args.command == "publish"
                )
            else:
                transfer(args.command, item, args.dir)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        tarfile.TarError,
        subprocess.CalledProcessError,
    ) as error:
        sys.exit(f"web_images: {error}")


if __name__ == "__main__":
    main()

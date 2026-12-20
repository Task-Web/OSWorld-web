"""Select, verify and copy website images by release date."""

import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

REGISTRY = "ghcr.io/task-web/osworld-web"
NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")
SHA = re.compile(r"sha256:[a-f0-9]{64}")


RELEASES = Path(__file__).resolve().parents[1] / "docs/releases"


def valid_date(value):
    if not re.fullmatch(r"[0-9]{8}", value):
        return False
    try:
        datetime.datetime.strptime(value, "%Y%m%d")
    except ValueError:
        return False
    return True


def manifest_path(version=None):
    if version is not None:
        if not valid_date(version):
            raise ValueError("Expected a valid YYYYMMDD release date")
        return RELEASES / (version + ".json")
    candidates = [
        p for p in RELEASES.glob("*.json") if p.is_file() and valid_date(p.stem)
    ]
    if not candidates:
        raise ValueError("No dated website releases found")
    return max(candidates)


def select(data, names=None):
    if data.get("schema") != 2:
        raise ValueError("Expected a dated website release (schema 2)")
    version = data["version"]
    registry = data["registry"]
    if not re.fullmatch(r"ghcr\.io/[a-z0-9][a-z0-9-]*/osworld-web", registry) or not valid_date(version):
        raise ValueError("Invalid release")
    chosen = set(names or data["images"])
    if not chosen or chosen - data["images"].keys():
        raise ValueError("Empty release or unknown image name")
    items = []
    for name in sorted(chosen):
        entry = data["images"][name]
        if not NAME.fullmatch(name) or not all(
            SHA.fullmatch(entry[k]) for k in ("digest", "config_id")
        ):
            raise ValueError("Invalid component " + name)
        items.append(
            dict(
                repository="osworld-web/" + name,
                platform="linux/amd64",
                digest=entry["digest"],
                config_id=entry["config_id"],
                pull=f"{registry}/{name}:{version}",
                version=version,
            )
        )
    return items


def local(ref):
    return ref.split("/")[0].split(":")[0] in {"localhost", "127.0.0.1"}


def inspect_remote(ref, *, missing_ok=False):
    result = subprocess.run(
        [
            "skopeo",
            "inspect",
            "--raw",
            *(["--tls-verify=false"] if local(ref) else []),
            "docker://" + ref,
        ],
        capture_output=True,
    )
    if result.returncode:
        if missing_ok and any(err in result.stderr.lower() for err in (b"manifest unknown", b"name unknown")):
            return None
        result.check_returncode()
    manifest = json.loads(result.stdout)
    config_id = manifest.get("config", {}).get("digest", "")
    if not SHA.fullmatch(config_id) or "layers" not in manifest:
        raise ValueError("Refusing mismatched tag " + ref)
    return {"digest": "sha256:" + hashlib.sha256(result.stdout).hexdigest(),
            "config_id": config_id}


def verify(ref, item, *, missing_ok=False):
    actual = inspect_remote(ref, missing_ok=missing_ok)
    if actual is None:
        return False
    if any(item[k] != v for k, v in actual.items()):
        raise ValueError("Refusing mismatched tag " + ref)
    return True


def check_destination(tag, registry, targets, full):
    if not valid_date(tag):
        return
    path = manifest_path(tag)
    if path.exists():
        release = json.loads(path.read_text())
        if full or (registry == release["registry"] and set(targets) & release["images"].keys()):
            raise FileExistsError(f"Release already exists: {path}. Use a new date.")


def push(source, dest):
    """Publish a single amd64 image. A retry can reuse an identical tag."""
    info = json.loads(subprocess.check_output(
        ["docker", "image", "inspect", "--platform", "linux/amd64", source]
    ))[0]
    if (info["Os"], info["Architecture"]) != ("linux", "amd64"):
        raise ValueError("Unexpected platform for " + source)
    entry = inspect_remote(dest, missing_ok=True)
    if entry is None:
        print(f"Push {dest}", flush=True)
        subprocess.run(["docker", "tag", source, dest], check=True)
        subprocess.run(["docker", "push", "--platform", "linux/amd64", dest], check=True)
        entry = inspect_remote(dest)
    if info["Id"] not in (entry["digest"], entry["config_id"]):
        raise ValueError("Refusing mismatched tag " + dest)
    return entry


def publish(targets, namespace, registry, version, source):
    check_destination(version, registry, targets, True)
    path = manifest_path(version)
    images = {}
    for name in targets:
        images[name] = push(f"{namespace}/{name}:{version}", f"{registry}/{name}:{version}")
    data = dict(schema=2, registry=registry, version=version, images=images,
                websites_commit=source)
    for item in select(data):
        verify(item["pull"], item)
    # Only complete, verified manifests may become the CLI default.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
        path.hardlink_to(staged)
    print(f"Verified {len(images)} images. Wrote {path}", flush=True)


def copy(item, target):
    """Mirror a verified release tag."""
    prefix = target.rstrip("/")
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?(?:/[a-z0-9._-]+)+", prefix):
        raise ValueError("Expected HOST/NAMESPACE without credentials")
    name = item["repository"].split("/")[1]
    dest = f"{prefix}/{name}:" + item["version"]
    src = item["pull"]
    verify(src, item)
    if not verify(dest, item, missing_ok=True):
        subprocess.run(
            [
                "skopeo",
                "copy",
                "--preserve-digests",
                *(["--dest-tls-verify=false"] if local(dest) else []),
                "docker://" + src,
                "docker://" + dest,
            ],
            check=True,
        )
        verify(dest, item)
    print(dest, flush=True)

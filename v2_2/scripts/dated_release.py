"""Select, verify and copy website images by release date."""

import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess

REGISTRY = "ghcr.io/xlang-ai/osworld-web"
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
    if data["registry"] != REGISTRY or not valid_date(version):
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
                pull=f"{REGISTRY}/{name}:{version}",
                version=version,
            )
        )
    return items


def local(ref):
    return ref.split("/")[0].split(":")[0] in {"localhost", "127.0.0.1"}


def verify(ref, item, *, missing_ok=False):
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
        if missing_ok and b"manifest unknown" in result.stderr.lower():
            return False
        result.check_returncode()
    if (
        "sha256:" + hashlib.sha256(result.stdout).hexdigest() != item["digest"]
        or json.loads(result.stdout)["config"]["digest"] != item["config_id"]
    ):
        raise ValueError("Refusing mismatched tag " + ref)
    return True


def copy(item, target, *, publish=False):
    """Use a staged digest for promotion, or a verified release tag for mirroring."""
    prefix = target.rstrip("/")
    if not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?(?:/[a-z0-9._-]+)+", prefix):
        raise ValueError("Expected HOST/NAMESPACE without credentials")
    name = item["repository"].split("/")[1]
    dest = f"{prefix}/{name}:" + item["version"]
    src = f"{prefix}/{name}@" + item["digest"] if publish else item["pull"]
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

#!/usr/bin/env python3
"""Build website images from source with Docker's local BuildKit driver."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from contextlib import ExitStack

import dated_release
import pull_upstream
import rental_images

ROOT = Path(__file__).resolve().parents[1]
SITES = json.loads((ROOT / "scripts/site_builds.json").read_text())
LOCK = json.loads((ROOT / "base/base-images.lock.json").read_text())
BASES = {item["name"]: item for item in LOCK["images"] + LOCK["mirrors"]}
LOCAL = "osworld-web-local"
REFS = {
    f"{LOCK['registry']}/{item['repository']}@{item['digest']}": name
    for name, item in BASES.items()
}
# Build-only dependencies are always produced locally, even for a GHCR push.
REFS.update({f"{LOCAL}/{item['name']}:dev": item["name"] for item in LOCK["mirrors"]})
# These source directories arrive independently in the migration PRs.
# Keep the published repository spelling, including underscores.
MIGRATED_SITES = {
    "interfacinglinux-21-050": "interfacinglinux_21_050",
    "mailhub_21_102": "mailhub_21_102",
    "streamview-21-050": "streamview_21_050",
    "streamview-21-058": "streamview_21_058",
}
SITES.update({name: path for name, path in MIGRATED_SITES.items()
              if (ROOT / path).is_dir()})

STAGED = {
    "concert-marketplaces": "concert_marketplaces_suite",
    "rental-workplace": "rental_workplace_suite",
    "researchdesk-external": "researchdesk_suite",
    "researchdesk-funding": "researchdesk_suite",
}
SITES.update(STAGED)


def prepared_context(name, inputs, stack):
    if name not in STAGED:
        return context(name)
    if inputs is None:
        raise ValueError(f"{name} requires --inputs containing {name}.tar.gz")
    out = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "context"
    cmd = [sys.executable, str(ROOT / STAGED[name] / "prepare.py"),
           str(inputs / (name + ".tar.gz")), str(out)]
    subprocess.run(cmd, check=True)
    return out


def context(name):
    if name in SITES:
        return ROOT / SITES[name]
    recipe = ROOT / "base" / name
    return recipe if recipe.is_dir() else ROOT / "base/mirrors" / name


def resolve(recipe, tag):
    """Replace only exact locked references, including literal FROM instructions."""
    deps = []

    def replace(match):
        ref = match.group()
        if ref not in REFS:
            raise ValueError(f"Unknown base pin: {ref}")
        name = REFS[ref]
        if name not in deps:
            deps.append(name)
        return f"{LOCAL}/{name}:{tag}"

    recipe = re.sub(
        rf"{re.escape(LOCK['registry'])}/[\w./-]+@sha256:[0-9a-f]+|{LOCAL}/[\w.-]+:[\w.-]+",
        replace, recipe,
    )
    if ".amazonaws.com" in recipe:
        raise ValueError("Unresolved AWS dependency in Dockerfile")
    return deps, recipe


def plan(targets, tag):
    builds = {}
    pending = set()

    def visit(name):
        if name in builds:
            return
        if name in pending:
            raise ValueError(f"Circular base dependency: {name}")
        pending.add(name)
        deps, recipe = resolve((context(name) / "Dockerfile").read_text(), tag)
        for dep in deps:
            visit(dep)
        pending.remove(name)
        builds[name] = (deps, recipe)

    for target in targets:
        visit(target)
    return builds


# These sites are available for individual builds but are outside the release.
LOCAL_ONLY = {
    "eventix-backend", "eventix-frontend", "facebook-marketplace", "overleaf",
    "rental-suite", "researchdesk", "reviewsphere", "slides", "xiaohongshu",
}


def release_sources():
    return sorted((SITES.keys() - LOCAL_ONLY) | {b["name"] for b in LOCK["images"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", help="component names from --list")
    parser.add_argument("--list", action="store_true", help="show contexts and bases")
    parser.add_argument("--all", action="store_true", help="prepare the complete release, including upstream and Rental services")
    parser.add_argument("--dry-run", action="store_true", help="print plan without Docker")
    parser.add_argument("--inputs", type=Path, help="verified source archives, named <component>.tar.gz")
    parser.add_argument("--tag", default="dev")
    parser.add_argument("--push-ghcr", metavar="OWNER",
                        help="upload to ghcr.io/OWNER/osworld-web (default: local only)")
    parser.add_argument("--source-commit", help="full Git commit for a source archive without .git")
    args = parser.parse_args()
    names = sorted(BASES.keys() | SITES.keys())
    if args.list:
        for name, (deps, _) in plan(names, "dev").items():
            print(name, context(name).relative_to(ROOT), ",".join(deps) or "upstream", sep="\t")
        return
    if args.all and args.targets:
        parser.error("--all cannot be combined with explicit targets")
    targets = release_sources() if args.all else list(dict.fromkeys(args.targets))
    if not targets or set(targets) - set(names):
        parser.error("select known components from --list or use --all")
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", args.tag):
        parser.error("invalid image tag")
    if args.push_ghcr is not None and (
        not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.push_ghcr) or args.tag == "dev"
    ):
        parser.error("publishing requires a lowercase GitHub owner and a non-dev --tag")

    publish = args.push_ghcr is not None
    if publish and args.all and not dated_release.valid_date(args.tag):
        parser.error("full publication requires --tag YYYYMMDD")
    if args.source_commit is not None and not re.fullmatch("[a-f0-9]{40}", args.source_commit):
        parser.error("--source-commit requires a full commit ID")
    builds = plan(targets, args.tag)
    if args.all:
        targets.extend(pull_upstream.TARGETS)
        targets.extend(rental_images.TARGETS)
        if len(set(targets)) != len(targets):
            parser.error("duplicate release component")
    if publish:
        registry = f"ghcr.io/{args.push_ghcr}/osworld-web"
        if not args.dry_run:
            dated_release.check_destination(args.tag, registry, targets, args.all)
            if args.all:
                source = args.source_commit or subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
                ).strip()
    if not args.dry_run:
        for name in builds.keys() & STAGED.keys():
            if not args.inputs or not (args.inputs / (name + ".tar.gz")).is_file():
                parser.error(f"{name} requires --inputs containing {name}.tar.gz")
    build_local(args, builds)
    if not publish:
        return
    if args.dry_run:
        for name in targets:
            print(f"Push {registry}/{name}:{args.tag}")
    elif args.all:
        dated_release.publish(targets, LOCAL, registry, args.tag, source)
    else:
        for name in targets:
            dated_release.push(f"{LOCAL}/{name}:{args.tag}", f"{registry}/{name}:{args.tag}")


def build_local(args, builds):
    if args.all:
        for name in rental_images.TARGETS:
            print(f"Prepare {LOCAL}/{name}:{args.tag}", flush=True)
        if not args.dry_run:
            rental_images.prepare(args.tag, args.inputs)
        for name, upstream in pull_upstream.TARGETS.items():
            print(f"Prepare {LOCAL}/{name}:{args.tag}", flush=True)
            pull_upstream.pull(upstream, not args.dry_run, args.tag)

    for name, (deps, recipe) in builds.items():
        image = f"{LOCAL}/{name}:{args.tag}"
        print(f"Build {image} from {context(name).relative_to(ROOT)} ({', '.join(deps) or 'upstream'})",
              flush=True)
        if not args.dry_run:
            with ExitStack() as stack:
                src = prepared_context(name, args.inputs, stack)
                subprocess.run([
                    "docker", "buildx", "build", "--builder", "default", "--load",
                    "--platform", "linux/amd64", "--provenance=false", "--sbom=false",
                    "-t", image, "-f", "-", str(src),
                ], input=recipe, text=True, check=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))

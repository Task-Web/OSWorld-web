#!/usr/bin/env python3
"""Static guardrails for OSWorld Web V2.2 (Python 3.12 stdlib only)."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

MAX_FILE_BYTES = 2 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", ".venv", ".pytest_cache"}
INFRA_TOP_DIRS = {
    ".github",
    ".agents",
    "scripts",
    "base",
    "docs",
    "runtimes",
    "web_common",
    "group_market",
}
FORBIDDEN_TOP_DIRS = {"shared", "tasks"}
FORBIDDEN_TOP_RE = re.compile(r"^task_?\d+_\d+")
FORBIDDEN_SUBDIRS = {"research", "evaluator", "reference-assets"}
ROOT_PID1_BASES = {"nginx-base", "overleaf-tex-base"}
SHARED_SITES = {
    "mailhub_web",
    "teamchat_web",
    "vaultbank_web",
    "calendar_web",
    "group_market",
    "web_common",
}
SHARED_DOWNSTREAM: dict[str, list[str]] = {
    "group_market": ["hilton_mock_web", "stayatlas_web", "travelhub_ad_web"],
    "web_common": [
        "ads_manager_web",
        "folioworks_web",
        "frame_review_web",
        "instagram_web",
        "streamview_web",
        "studio_web",
    ],
}
LOCKFILES = {"package-lock.json", "uv.lock", "yarn.lock", "pnpm-lock.yaml"}
URL_EXCLUDED_NAMES = {
    n.lower()
    for n in LOCKFILES | {"README.md", "SOURCES.md", "DM_SIMULATOR.md", "STATE.md", "photo-credits.html"}
}
URL_EXCLUDED_PATHS = {"scripts/audit_websites.py", "scripts/test_audit_websites.py"}
URL_EXCLUDED_DIRS = {"tests", "__tests__", ".agents"}
TEXT_EXTS = {
    ".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss",
    ".sass", ".less", ".svg", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".env", ".sh", ".bash", ".sql", ".xml", ".txt", ".md", ".php", ".jinja", ".jinja2", ".j2",
}
BINARY_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
PROVENANCE_FILENAMES = {"sources.md", "photo-credits.html"}
PROVENANCE_HEADING_RE = re.compile(
    r"(?im)^#+\s*.*\b(?:provenance|attribution|credits?|licen[cs]es?|sources|(?:image|media|asset|photo|font)s?\s+source)\b"
)
VENDOR_PARITY_IGNORE_NAMES = {"sources.md", "readme.md", "license", "license.txt", "license.md"}
BANNED_DOMAINS = (
    "images.unsplash.com", "fonts.googleapis.com", "fonts.gstatic.com", "picsum.photos",
    "ui-avatars.com", "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com",
    "huggingface.co/datasets/adlsdztony/osworld-v2", "drive.google.com",
    "amazon-berkeley-objects.s3", "m.media-amazon.com", "cf.bstatic.com", "upload.wikimedia.org",
)
HEX_QUOTE_RE = re.compile(r"\\x(?:27|22)", re.IGNORECASE)
INSTALL_RE = re.compile(r"\b(?:npm\s+ci|pip3?\s+install|uv\s+sync|uv\s+pip\s+install)\b")
ARG_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-(.*?))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")
PYTHON_EXE_RE = re.compile(r"^python(\d+(\.\d+)?)?$")


def is_dockerfile(path: Path) -> bool:
    n = path.name
    return not n.endswith(".dockerignore") and (
        n == "Dockerfile" or n.startswith("Dockerfile.") or n.endswith(".Dockerfile")
    )


def split_image_ref(ref: str) -> tuple[str, str]:
    name_tag, digest = (ref.split("@", 1)[0], ref.split("@", 1)[1].lower()) if "@" in ref else (ref, "")
    colon = name_tag.find(":", name_tag.rfind("/") + 1)
    return (name_tag[:colon] if colon != -1 else name_tag), digest


def strip_registry(repo: str) -> str:
    head, sep, tail = repo.partition("/")
    if sep and ("." in head or ":" in head):
        return tail
    return repo


def load_l0_lock_details(lock_path: Path) -> tuple[set[tuple[str, str]], list[tuple[str, str, str]]]:
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    allowed: set[tuple[str, str]] = set()
    entries: list[tuple[str, str, str]] = []
    reg = data.get("registry", "") if isinstance(data, dict) else ""

    def add_pair(repo: str, digest: str) -> str:
        r, d = split_image_ref(repo)[0], digest.lower()
        if not (r and d.startswith("sha256:")):
            return ""
        allowed.add((r, d))
        stripped = strip_registry(r)
        if stripped != r:
            allowed.add((stripped, d))
        elif reg:
            allowed.add((f"{reg}/{r}", d))
        return stripped

    def record_entry(section: str, name: str, obj: dict[str, object]) -> None:
        norm_repo = ""
        refs = [
            v
            for k in ("ref", "image", "full_ref", "uri")
            if isinstance((v := obj.get(k)), str) and "@sha256:" in v
        ]
        for v in refs:
            r = add_pair(*split_image_ref(v))
            norm_repo = norm_repo or r
        repo = obj.get("repository") or obj.get("repo")
        if isinstance(obj.get("digest"), str) and isinstance(repo, str):
            r = add_pair(repo, obj["digest"])
            norm_repo = norm_repo or r
        if section in {"images", "mirrors"} and (name or norm_repo):
            entries.append((section, name, norm_repo))
            if section == "mirrors" and name and norm_repo:
                allowed.add((f"osworld-web-local/{name}:dev", ""))

    def walk(obj: object, section: str = "") -> None:
        if isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    nm = item.get("name") if isinstance(item.get("name"), str) else ""
                    if section in {"images", "mirrors"}:
                        record_entry(section, nm, item)
                    else:
                        walk(item, section)
                else:
                    walk(item, section)
        elif isinstance(obj, dict):
            has_ref = any(
                isinstance(obj.get(k), str) and "@sha256:" in str(obj.get(k))
                for k in ("ref", "image", "full_ref", "uri")
            )
            has_rd = isinstance(obj.get("digest"), str) and isinstance(
                obj.get("repository") or obj.get("repo"), str
            )
            if has_ref or has_rd:
                nm = obj.get("name") if isinstance(obj.get("name"), str) else ""
                record_entry(section, nm, obj)
                return
            for key in ("images", "mirrors", "bases"):
                if key in obj:
                    val = obj[key]
                    if isinstance(val, dict):
                        for k, sub in val.items():
                            if isinstance(sub, dict):
                                nm = sub.get("name") if isinstance(sub.get("name"), str) else str(k)
                                record_entry(key, nm, sub)
                    else:
                        walk(val, key)
            if not any(k in obj for k in ("images", "mirrors", "bases")):
                for v in obj.values():
                    if isinstance(v, (dict, list)):
                        walk(v, section)

    walk(data)
    return allowed, entries


def load_l0_lock(lock_path: Path) -> set[tuple[str, str]]:
    return load_l0_lock_details(lock_path)[0]


def expand_args(expr: str, args: dict[str, str]) -> str:
    return ARG_VAR_RE.sub(
        lambda m: args.get(m.group(1) or m.group(3)) or (m.group(2) if m.group(2) is not None else m.group(0)), expr
    )


def parse_dockerfile(text: str) -> list[tuple[int, str, str]]:
    out, buf, start = [], [], 0
    for lineno, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not buf and (not s or s.startswith("#")):
            continue
        if buf and s.startswith("#"):
            continue
        start = start if buf else lineno
        if s.endswith("\\"):
            buf.append(s[:-1].rstrip())
            continue
        buf.append(s)
        parts = " ".join(p for p in buf if p).split(None, 1)
        buf = []
        if parts:
            out.append((start, parts[0].upper(), parts[1] if len(parts) > 1 else ""))
    if buf and (parts := " ".join(p for p in buf if p).split(None, 1)):
        out.append((start, parts[0].upper(), parts[1] if len(parts) > 1 else ""))
    return out


def is_broad_copy(rest: str) -> bool:
    s = rest.strip()
    while s.startswith("--"):
        flag, *tail = s.split(None, 1)
        if flag.lower().startswith("--from="):
            return False
        s = tail[0].lstrip() if tail else ""
    try:
        args = [str(x) for x in json.loads(s)] if s.startswith("[") else s.split()
    except (json.JSONDecodeError, TypeError):
        return False
    return isinstance(args, list) and len(args) >= 2 and any(src in {".", "./"} for src in args[:-1])


def is_root_user(user_spec: str | None) -> bool:
    if not user_spec or not user_spec.strip():
        return True
    uid = user_spec.strip().split(":", 1)[0].strip().lower()
    return uid in {"root", "0", ""}


def check_healthcheck(
    rel: str, lineno: int, rest: str, errors: list[str], *, require_osworld_healthz: bool = True
) -> None:
    s = rest.strip()
    while s.startswith("--"):
        s = (s.split(None, 1)[1:] or [""])[0].lstrip()
    m = re.match(r"^CMD\s+(\[.*)$", s, re.IGNORECASE)
    if not m:
        errors.append(f"{rel}:{lineno}: HEALTHCHECK must use JSON exec-form CMD [...]")
        return
    try:
        argv = json.loads(m.group(1).strip())
    except json.JSONDecodeError as exc:
        errors.append(f"{rel}:{lineno}: HEALTHCHECK CMD invalid JSON: {exc.msg}")
        return
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
        errors.append(f"{rel}:{lineno}: HEALTHCHECK CMD must be a non-empty JSON string array")
        return
    if require_osworld_healthz and not any("/_osworld/healthz" in tok for tok in argv):
        errors.append(f"{rel}:{lineno}: HEALTHCHECK must probe '/_osworld/healthz'")
    if PYTHON_EXE_RE.match(Path(argv[0]).name) and "-c" in argv[1:]:
        idx = argv.index("-c", 1)
        if idx + 1 >= len(argv):
            errors.append(f"{rel}:{lineno}: HEALTHCHECK python -c missing code string")
        else:
            try:
                ast.parse(argv[idx + 1])
            except SyntaxError as exc:
                errors.append(f"{rel}:{lineno}: HEALTHCHECK python -c syntax error: {exc.msg}")


def check_dockerfile(path: Path, rel: Path, l0: set[tuple[str, str]] | None, errors: list[str]) -> None:
    rel_s, in_base, raw = rel.as_posix(), (len(rel.parts) >= 2 and rel.parts[0] == "base"), path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{rel_s}: Dockerfile contains UTF-8 BOM")
    text = raw.decode("utf-8-sig", errors="replace")
    if HEX_QUOTE_RE.search(text):
        errors.append(f"{rel_s}: Dockerfile contains literal \\x27/\\x22 hex escape")
    if not (path.parent / ".dockerignore").is_file():
        misnamed = next((p.name for p in sorted(path.parent.glob("*.dockerignore")) if p.name != ".dockerignore"), None)
        errors.append(f"{rel_s}: missing companion .dockerignore" + (f" (found {misnamed})" if misnamed else ""))

    gargs: dict[str, str] = {}
    sargs: dict[str, str] = {}
    aliases: set[str] = set()
    stage_origin: dict[str, str] = {}
    stage_user: dict[str, str | None] = {}
    seen_from = False
    copy_dot: int | None = None
    hcs: list[tuple[int, str]] = []
    cur_origin = ""
    cur_user: str | None = None
    cur_alias: str | None = None

    for lineno, kw, rest in parse_dockerfile(text):
        if kw == "ARG":
            try:
                toks = shlex.split(rest)
            except ValueError:
                toks = rest.split()
            target_args = sargs if seen_from else gargs
            for tok in toks:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    target_args[k] = expand_args(v, target_args)
                elif seen_from and tok in gargs and tok not in sargs:
                    sargs[tok] = gargs[tok]
        elif kw == "FROM":
            seen_from, copy_dot = True, None
            sargs = {}
            toks = [t for t in rest.split() if not t.startswith("--")]
            if not toks:
                errors.append(f"{rel_s}:{lineno}: malformed FROM instruction")
                continue
            resolved = expand_args(toks[0], gargs)
            alias = toks[2].lower() if len(toks) >= 3 and toks[1].upper() == "AS" else None
            if resolved.lower() in aliases:
                cur_origin = stage_origin.get(resolved.lower(), resolved)
                cur_user = stage_user.get(resolved.lower())
            else:
                cur_origin = resolved
                cur_user = None
                if l0 is not None and not in_base:
                    repo, digest = split_image_ref(resolved)
                    if "$" in resolved:
                        errors.append(f"{rel_s}:{lineno}: FROM '{toks[0]}' has unresolved ARG (must default to locked L0)")
                    elif resolved.startswith("osworld-web-local/") and (resolved, "") in l0:
                        # build_web.py builds this locked mirror recipe before the site.
                        pass
                    elif not digest or not any(d == digest and (repo == r or repo.endswith("/" + r)) for r, d in l0):
                        errors.append(f"{rel_s}:{lineno}: FROM '{resolved}' is not in base/base-images.lock.json")
            cur_alias = alias
            if alias:
                aliases.add(alias)
                stage_origin[alias] = cur_origin
                stage_user[alias] = cur_user
        elif kw == "USER" and seen_from:
            cur_user = expand_args(rest.strip(), {**gargs, **sargs})
            if cur_alias:
                stage_user[cur_alias] = cur_user
        elif kw in {"COPY", "ADD"} and is_broad_copy(rest):
            copy_dot = copy_dot or lineno
        elif kw == "RUN" and copy_dot is not None and (m := INSTALL_RE.search(rest)):
            errors.append(f"{rel_s}:{lineno}: '{m.group(0)}' appears after 'COPY .' on line {copy_dot}")
        elif kw == "HEALTHCHECK":
            hcs.append((lineno, rest))

    if not in_base and len(hcs) != 1:
        errors.append(f"{rel_s}: expected exactly 1 HEALTHCHECK, found {len(hcs)}")
    for lineno, rest in hcs:
        check_healthcheck(rel_s, lineno, rest, errors, require_osworld_healthz=not in_base)

    if not in_base and cur_origin:
        base_short = split_image_ref(cur_origin)[0].rsplit("/", 1)[-1].lower()
        if base_short not in ROOT_PID1_BASES and is_root_user(cur_user):
            errors.append(
                f"{rel_s}: final stage must run as a non-root USER "
                f"(found {cur_user or 'none'}; exempt bases: {', '.join(sorted(ROOT_PID1_BASES))})"
            )


def should_scan_urls(rel: Path) -> bool:
    name = rel.name
    if rel.as_posix() in URL_EXCLUDED_PATHS or name.lower() in URL_EXCLUDED_NAMES:
        return False
    if any(p in URL_EXCLUDED_DIRS for p in rel.parts[:-1]):
        return False
    if ".test." in name or ".spec." in name or name.endswith("_test.py") or (name.startswith("test_") and name.endswith(".py")):
        return False
    return is_dockerfile(rel) or name.startswith(".env") or rel.suffix.lower() in TEXT_EXTS


def dir_has_dockerfile(directory: Path) -> bool:
    for cur, subs, fnames in os.walk(directory):
        subs[:] = sorted(d for d in subs if d not in SKIP_DIRS)
        cp = Path(cur)
        for fn in fnames:
            p = cp / fn
            if not p.is_symlink() and is_dockerfile(p):
                return True
    return False


def is_forbidden_top(top: str) -> bool:
    return top in FORBIDDEN_TOP_DIRS or bool(FORBIDDEN_TOP_RE.match(top))


def check_lockfile_integrity(
    root: Path, entries: list[tuple[str, str, str]], errors: list[str]
) -> None:
    seen_repos: dict[str, str] = {}
    for section, name, repo in entries:
        if name:
            p1 = root / "base" / name / "Dockerfile"
            p2 = root / "base" / "mirrors" / name / "Dockerfile"
            if not (p1.is_file() or p2.is_file()):
                errors.append(
                    f"base/base-images.lock.json: {section} entry '{name}' is missing recipe "
                    f"(expected base/{name}/Dockerfile or base/mirrors/{name}/Dockerfile)"
                )
        if repo:
            if repo in seen_repos:
                errors.append(
                    f"base/base-images.lock.json: duplicate repository '{repo}' "
                    f"(entries '{seen_repos[repo]}' and '{name or section}')"
                )
            else:
                seen_repos[repo] = name or section


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_vendor_parity(root: Path, files: list[Path], errors: list[str]) -> None:
    """Enforce byte-parity only for vendored copies of repo-root shared libraries (e.g. group_market/)."""
    canon_hashes: dict[str, str] = {}
    for rel in files:
        if rel.parts[0] in INFRA_TOP_DIRS:
            continue
        if "vendor" not in rel.parts[:-1]:
            continue
        if rel.name.lower() in VENDOR_PARITY_IGNORE_NAMES:
            continue
        idx = rel.parts.index("vendor")
        after_parts = rel.parts[idx + 1 :]
        if len(after_parts) < 2 or after_parts[0] not in INFRA_TOP_DIRS:
            continue
        after = Path(*after_parts).as_posix()
        root_canon = root / after
        if not root_canon.is_file() or root_canon.is_symlink():
            continue
        canon_hash = canon_hashes.get(after)
        if canon_hash is None:
            canon_hash = sha256_file(root_canon)
            canon_hashes[after] = canon_hash
        if sha256_file(root / rel) != canon_hash:
            errors.append(
                f"{rel.as_posix()}: vendored file diverges from canonical '{after}' (keep byte-identical)"
            )


def site_has_provenance(site_dir: Path) -> bool:
    for cur, subs, fnames in os.walk(site_dir):
        subs[:] = sorted(d for d in subs if d not in SKIP_DIRS)
        for fn in fnames:
            if fn.lower() in PROVENANCE_FILENAMES:
                return True
    readme = site_dir / "README.md"
    if readme.is_file():
        text = readme.read_text(encoding="utf-8", errors="replace")
        if PROVENANCE_HEADING_RE.search(text):
            return True
    return False


def git_changed_files(root: Path, diff_base: str) -> tuple[list[Path], list[Path], str | None]:
    """Return (added_or_modified, all_touched, error_message) relative to diff_base."""
    verify = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", diff_base],
        capture_output=True,
        text=True,
    )
    if verify.returncode != 0:
        return [], [], f"--diff-base '{diff_base}': unknown git ref ({verify.stderr.strip()})"

    mb = subprocess.run(
        ["git", "-C", str(root), "merge-base", diff_base, "HEAD"],
        capture_output=True,
        text=True,
    )
    base_ref = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else diff_base

    diff_amr = subprocess.run(
        ["git", "-C", str(root), "diff", "--relative", "--name-status", "--diff-filter=AMR", base_ref],
        capture_output=True,
        text=True,
    )
    if diff_amr.returncode != 0:
        return [], [], f"--diff-base '{diff_base}': git diff failed ({diff_amr.stderr.strip()})"

    diff_all = subprocess.run(
        ["git", "-C", str(root), "diff", "--relative", "--name-only", base_ref],
        capture_output=True,
        text=True,
    )
    untracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
    )

    def _keep(rel_str: str) -> Path | None:
        rel_str = rel_str.strip()
        if not rel_str:
            return None
        p = Path(rel_str)
        if any(part in SKIP_DIRS for part in p.parts):
            return None
        return p

    amr_set: set[Path] = set()
    for line in diff_amr.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        target = parts[2] if parts[0].startswith("R") and len(parts) >= 3 else parts[1]
        if (p := _keep(target)) is not None:
            amr_set.add(p)

    all_set: set[Path] = set(amr_set)
    for line in diff_all.stdout.splitlines():
        if (p := _keep(line)) is not None:
            all_set.add(p)
    for line in untracked.stdout.splitlines():
        if (p := _keep(line)) is not None:
            amr_set.add(p)
            all_set.add(p)

    return sorted(amr_set), sorted(all_set), None


def check_diff_base(
    root: Path,
    diff_base: str,
    errors: list[str],
    notices: list[str],
) -> None:
    amr_paths, all_touched, git_err = git_changed_files(root, diff_base)
    if git_err:
        errors.append(git_err)
        return

    images_by_site: dict[str, list[Path]] = {}
    for rel in amr_paths:
        full = root / rel
        if not full.is_file() or full.is_symlink():
            continue
        # Hard check: UTF-8 BOM on added/modified non-Dockerfile text files (Dockerfiles checked globally)
        if not is_dockerfile(rel) and (rel.name.startswith(".env") or rel.suffix.lower() in TEXT_EXTS):
            raw = full.read_bytes()
            if b"\x00" not in raw and raw.startswith(b"\xef\xbb\xbf"):
                errors.append(f"{rel.as_posix()}: added/modified text file contains UTF-8 BOM")
        # Advisory provenance notice for binary images inside site directories
        if len(rel.parts) >= 2 and rel.parts[0] not in INFRA_TOP_DIRS and rel.suffix.lower() in BINARY_IMAGE_EXTS:
            images_by_site.setdefault(rel.parts[0], []).append(rel)

    for top, imgs in sorted(images_by_site.items()):
        if not site_has_provenance(root / top):
            sample = ", ".join(p.as_posix() for p in imgs[:3])
            if len(imgs) > 3:
                sample += f" (+{len(imgs) - 3} more)"
            notices.append(
                f"{top}/ added/modified binary image(s) ({sample}) without {top}/SOURCES.md "
                f"(advisory: confirm assets are synthetic or document third-party licenses)"
            )

    # Non-blocking PR Impact Notice
    touched_tops = sorted({p.parts[0] for p in all_touched if len(p.parts) >= 2})
    touched_shared = sorted(t for t in touched_tops if t in SHARED_SITES)
    if touched_shared:
        notices.append(
            "Shared site(s) modified: "
            + ", ".join(f"{s}/" for s in touched_shared)
            + " (verify downstream tasks & run consumer unit tests; see .agents/skills/osworld-web/references/templates.md)"
        )
    if any(p.as_posix() == "base/base-images.lock.json" or p.parts[0] == "base" for p in all_touched):
        notices.append("base/ or base/base-images.lock.json modified (verify AMI L0 alignment & rebuild affected images)")

    affected_dirs: set[str] = {t for t in touched_tops if t not in INFRA_TOP_DIRS}
    for p in all_touched:
        if len(p.parts) >= 3 and p.parts[0] == "runtimes":
            affected_dirs.add(f"runtimes/{p.parts[1]}")
    for shared in touched_shared:
        affected_dirs.update(SHARED_DOWNSTREAM.get(shared, []))
    if affected_dirs:
        notices.append(
            "Review affected build targets with python3 scripts/build_web.py --list: "
            + ", ".join(f"{d}/" for d in sorted(affected_dirs))
        )


def collect_targets(root: Path, paths: list[str], scan_all: bool) -> tuple[list[Path], list[Path]]:
    files, dirs = set(), set()
    roots = [root] if scan_all else [Path(os.path.normpath(p if Path(p).is_absolute() else root / p)) for p in paths]
    for t in roots:
        if not t.exists() or t.is_symlink() or not t.is_relative_to(root):
            continue
        if t.is_dir():
            for cur, subs, fnames in os.walk(t):
                subs[:] = sorted(d for d in subs if d not in SKIP_DIRS)
                cp = Path(cur)
                if cp != root:
                    dirs.add(cp.relative_to(root))
                files.update((cp / fn).relative_to(root) for fn in fnames if not (cp / fn).is_symlink())
        elif t.is_file():
            rel = t.relative_to(root)
            files.add(rel)
            dirs.update(p for p in rel.parents if p != Path("."))
    return sorted(files), sorted(dirs)


def audit(
    root: Path,
    paths: list[str],
    scan_all: bool,
    *,
    diff_base: str | None = None,
    notices: list[str] | None = None,
) -> tuple[int, list[str]]:
    files, dirs = collect_targets(root, paths, scan_all)
    files_set = set(files)
    errors: list[str] = []
    bad_layout: set[str] = set()

    for d in dirs:
        top = d.parts[0]
        if is_forbidden_top(top):
            bad_layout.add(f"{top}/: forbidden top-level directory (use flat product-named dir)")
        elif top not in INFRA_TOP_DIRS:
            for i, part in enumerate(d.parts[1:], 1):
                if part in FORBIDDEN_SUBDIRS:
                    bad_layout.add(f"{Path(*d.parts[: i + 1]).as_posix()}/: forbidden '{part}/' inside website")
    errors.extend(sorted(bad_layout))

    # Every non-infra top-level site dir and every runtimes/<subdir> must contain at least one Dockerfile
    site_dirs_to_check: set[Path] = set()
    if scan_all:
        for d in dirs:
            if len(d.parts) == 1 and d.parts[0] not in INFRA_TOP_DIRS and not is_forbidden_top(d.parts[0]):
                site_dirs_to_check.add(d)
            elif len(d.parts) == 2 and d.parts[0] == "runtimes":
                site_dirs_to_check.add(d)
    else:
        for raw_p in paths:
            t = Path(os.path.normpath(raw_p if Path(raw_p).is_absolute() else root / raw_p))
            if t.is_dir() and not t.is_symlink() and t.is_relative_to(root) and t != root:
                rel_t = t.relative_to(root)
                if len(rel_t.parts) == 1 and rel_t.parts[0] not in INFRA_TOP_DIRS and not is_forbidden_top(rel_t.parts[0]):
                    site_dirs_to_check.add(rel_t)
                elif len(rel_t.parts) == 2 and rel_t.parts[0] == "runtimes":
                    site_dirs_to_check.add(rel_t)
    for site_rel in sorted(site_dirs_to_check):
        if not dir_has_dockerfile(root / site_rel):
            errors.append(
                f"{site_rel.as_posix()}/: missing Dockerfile (every website/runtime must define a container build)"
            )

    lock = root / "base" / "base-images.lock.json"
    l0: set[tuple[str, str]] | None = None
    lock_entries: list[tuple[str, str, str]] = []
    if lock.is_file():
        try:
            l0, lock_entries = load_l0_lock_details(lock)
        except Exception as exc:
            errors.append(f"base/base-images.lock.json: invalid lockfile: {exc}")
        else:
            if scan_all or Path("base/base-images.lock.json") in files_set:
                check_lockfile_integrity(root, lock_entries, errors)

    for rel in files:
        full, rel_s = root / rel, rel.as_posix()
        size = full.stat().st_size
        if rel.name not in LOCKFILES and size > MAX_FILE_BYTES:
            errors.append(f"{rel_s}: size {size} bytes ({size / (1024 * 1024):.2f} MiB) exceeds 2 MiB limit")
        if rel.name.endswith(".dockerignore") and rel.name != ".dockerignore" and not (full.parent / ".dockerignore").is_file():
            errors.append(f"{rel_s}: misnamed dockerignore; use .dockerignore")
        if is_dockerfile(rel):
            check_dockerfile(full, rel, l0, errors)
        if should_scan_urls(rel) and b"\x00" not in (raw := full.read_bytes()):
            hits: dict[str, tuple[int, int]] = {}
            for lineno, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
                low = line.lower()
                for dom in BANNED_DOMAINS:
                    if dom in low:
                        first, cnt = hits.get(dom, (lineno, 0))
                        hits[dom] = (first, cnt + 1)
            for dom, (first, cnt) in hits.items():
                errors.append(
                    f"{rel_s}:{first}: banned external runtime domain '{dom}'" + (f" ({cnt}x)" if cnt > 1 else "")
                )

    check_vendor_parity(root, files, errors)

    if diff_base:
        notice_out = notices if notices is not None else []
        check_diff_base(root, diff_base, errors, notice_out)

    return len(files), errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Static guardrails for OSWorld Web V2.2.")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--all", action="store_true", help="Audit the entire repository.")
    ap.add_argument("--paths", nargs="*", help="Audit specific files/directories relative to --root.")
    ap.add_argument(
        "--diff-base",
        default=None,
        help="Git ref (e.g. origin/master) for PR-aware BOM checks and advisory impact notices.",
    )
    args = ap.parse_args(argv)
    if not args.all and args.paths is None:
        ap.error("specify --all or --paths ...")
    notices: list[str] = []
    checked, errors = audit(
        args.root.resolve(),
        args.paths or [],
        args.all,
        diff_base=args.diff_base,
        notices=notices,
    )
    for note in notices:
        print(f"NOTICE: {note}")
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        print(f"Audit failed: {len(errors)} issue(s) across {checked} file(s).", file=sys.stderr)
        return 1
    print(f"OK: {checked} file(s) audited, 0 issues.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

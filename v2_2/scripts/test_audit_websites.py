#!/usr/bin/env python3
"""Offline unit tests for scripts/audit_websites.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_websites as aw

REGISTRY = "registry.example.org"
PY_DIGEST = "sha256:" + "a" * 64
NODE_DIGEST = "sha256:" + "b" * 64
NGINX_DIGEST = "sha256:" + "c" * 64
OVERLEAF_DIGEST = "sha256:" + "d" * 64
PY_REF = f"{REGISTRY}/osworld-web/python-base@{PY_DIGEST}"
NODE_REF = f"{REGISTRY}/osworld-web/node-base@{NODE_DIGEST}"
NGINX_REF = f"{REGISTRY}/osworld-web/nginx-base@{NGINX_DIGEST}"
OVERLEAF_REF = f"{REGISTRY}/osworld-web/overleaf-tex-base@{OVERLEAF_DIGEST}"

LOCK_DATA = {
    "schema_version": 1,
    "registry": REGISTRY,
    "images": [
        {"name": "python-base", "repository": "osworld-web/python-base", "tag": "v1", "digest": PY_DIGEST},
        {"name": "node-base", "repository": "osworld-web/node-base", "tag": "v1", "digest": NODE_DIGEST},
        {"name": "nginx-base", "repository": "osworld-web/nginx-base", "tag": "v1", "digest": NGINX_DIGEST},
    ],
    "mirrors": [
        {"name": "overleaf-tex-base", "repository": "osworld-web/overleaf-tex-base", "tag": "v1", "digest": OVERLEAF_DIGEST},
    ],
}

CLEAN_PY_DOCKERFILE = f"""ARG PYTHON_BASE_IMAGE={PY_REF}
FROM ${{PYTHON_BASE_IMAGE}}
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY . .
USER app
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \\
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
"""


class AuditWebsitesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, content: str | bytes) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
        return p

    def write_lock(self, data: dict | None = None, *, with_recipes: bool = False) -> None:
        self.write("base/base-images.lock.json", json.dumps(data or LOCK_DATA))
        if with_recipes:
            self.write("base/python-base/Dockerfile", "FROM docker.io/library/python:3.12-slim-bookworm\n")
            self.write("base/python-base/.dockerignore", "*.pyc\n")
            self.write("base/mirrors/node-base/Dockerfile", "FROM docker.io/library/node:22-bookworm-slim\n")
            self.write("base/mirrors/node-base/.dockerignore", "*.log\n")
            self.write("base/mirrors/nginx-base/Dockerfile", "FROM docker.io/library/nginx:1.27-alpine\n")
            self.write("base/mirrors/nginx-base/.dockerignore", "*.log\n")
            self.write("base/overleaf-tex-base/Dockerfile", "FROM sharelatex/sharelatex:6.3.2\n")
            self.write("base/overleaf-tex-base/.dockerignore", "*.log\n")

    def init_git(self) -> None:
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "Test User"], check=True)

    def git_commit_all(self, msg: str) -> None:
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-q", "-m", msg], check=True)

    def test_clean_l0_python_and_multistage_pass(self) -> None:
        self.write_lock(with_recipes=True)
        self.write("demo_web/backend/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("demo_web/backend/.dockerignore", ".venv\n__pycache__\n")
        self.write("demo_web/backend/app.py", "HEALTH = '/_osworld/healthz'\n")
        self.write(
            "demo_web/frontend/Dockerfile",
            f"""ARG NODE_BASE_IMAGE={NODE_REF}
ARG NGINX_BASE_IMAGE={NGINX_REF}
FROM ${{NODE_BASE_IMAGE}} AS base
FROM base AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build
FROM ${{NGINX_BASE_IMAGE}}
COPY --from=build /app/dist /usr/share/nginx/html
HEALTHCHECK --interval=5s CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:80/_osworld/healthz"]
CMD ["nginx", "-g", "daemon off;"]
""",
        )
        self.write("demo_web/frontend/.dockerignore", "node_modules\n")
        # Excluded docs/tests/lockfiles/skills with banned domains must not false-fail
        self.write("demo_web/README.md", "Reference: https://images.unsplash.com/photo-1\n")
        self.write("demo_web/SOURCES.md", "https://fonts.googleapis.com/css2\n")
        self.write("demo_web/photo-credits.html", "https://upload.wikimedia.org/a.jpg\n")
        self.write("demo_web/tests/test_app.py", "URL = 'https://picsum.photos/200'\n")
        self.write("demo_web/app.test.ts", "const u = 'https://cdn.jsdelivr.net/x';\n")
        self.write("demo_web/package-lock.json", '{"url": "https://unpkg.com/foo"}\n')
        self.write(".agents/skills/osworld-web/SKILL.md", "Ban fonts.googleapis.com in runtime code.\n")

        _, errors = aw.audit(self.root, [], scan_all=True)
        self.assertEqual(errors, [])

    def test_local_mirror_must_be_declared_and_use_the_builder_tag(self) -> None:
        self.write_lock()
        self.write("demo_web/.dockerignore", "__pycache__\n")
        for ref, ok in [("overleaf-tex-base:dev", True), ("overleaf-tex-base:latest", False),
                        ("unknown:dev", False), ("python-base:dev", False)]:
            with self.subTest(ref=ref):
                recipe = CLEAN_PY_DOCKERFILE.replace(PY_REF, "osworld-web-local/" + ref)
                self.write("demo_web/Dockerfile", recipe)
                _, errors = aw.audit(self.root, ["demo_web"], scan_all=False)
                self.assertEqual(not errors, ok, errors)

    def test_dict_lockfile_and_staging_registry_pass(self) -> None:
        self.write_lock(
            {
                "images": {
                    "python-base": {"ref": PY_REF},
                },
                "mirrors": {
                    "nginx-base": {"repository": "osworld-web/nginx-base", "digest": NGINX_DIGEST},
                },
            }
        )
        self.write(
            "demo_web/Dockerfile",
            CLEAN_PY_DOCKERFILE.replace(REGISTRY, "127.0.0.1:5000"),
        )
        self.write("demo_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["demo_web"], scan_all=False)
        self.assertEqual(errors, [])

    def test_reject_banned_external_url(self) -> None:
        self.write("demo_web/index.html", '<link href="https://fonts.googleapis.com/css2?family=Inter">\n')
        self.write("demo_web/data.json", '{"img": "https://images.unsplash.com/photo-123"}\n')
        _, errors = aw.audit(self.root, ["demo_web"], scan_all=False)
        self.assertTrue(any("fonts.googleapis.com" in e for e in errors), errors)
        self.assertTrue(any("images.unsplash.com" in e for e in errors), errors)

    def test_reject_file_over_2_mib(self) -> None:
        self.write("demo_web/huge.png", b"\x89PNG" + b"\x00" * (2 * 1024 * 1024))
        _, errors = aw.audit(self.root, ["demo_web"], scan_all=False)
        self.assertTrue(any("exceeds 2 MiB limit" in e for e in errors), errors)

    def test_reject_utf8_bom_in_dockerfile(self) -> None:
        self.write("demo_web/Dockerfile", b"\xef\xbb\xbf" + CLEAN_PY_DOCKERFILE.encode("utf-8"))
        self.write("demo_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["demo_web"], scan_all=False)
        self.assertTrue(any("UTF-8 BOM" in e for e in errors), errors)

    def test_reject_shell_form_missing_and_wrong_path_healthcheck(self) -> None:
        self.write(
            "demo_web/Dockerfile",
            "FROM python:3.12-slim\nUSER app\nHEALTHCHECK CMD curl -f http://127.0.0.1:8000/_osworld/healthz || exit 1\n",
        )
        self.write("demo_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["demo_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("JSON exec-form" in e for e in errors), errors)

        self.write("nohc_web/Dockerfile", 'FROM python:3.12-slim\nUSER app\nCMD ["python", "app.py"]\n')
        self.write("nohc_web/.dockerignore", "__pycache__\n")
        _, errors2 = aw.audit(self.root, ["nohc_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("expected exactly 1 HEALTHCHECK" in e for e in errors2), errors2)

        self.write(
            "wronghc_web/Dockerfile",
            'FROM python:3.12-slim\nUSER app\nHEALTHCHECK CMD ["python", "-c", "import urllib.request; urllib.request.urlopen(\'http://127.0.0.1:8000/health\')"]\n',
        )
        self.write("wronghc_web/.dockerignore", "__pycache__\n")
        _, errors3 = aw.audit(self.root, ["wronghc_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("/_osworld/healthz" in e for e in errors3), errors3)

    def test_reject_missing_or_root_user_and_allow_exempt_bases(self) -> None:
        self.write_lock()
        # Missing USER on python-base fails
        self.write(
            "nouser_web/Dockerfile",
            f'FROM {PY_REF}\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("nouser_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["nouser_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("non-root USER" in e for e in errors), errors)

        # USER root fails
        self.write(
            "rootuser_web/Dockerfile",
            f'FROM {PY_REF}\nUSER app\nUSER root\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("rootuser_web/.dockerignore", "__pycache__\n")
        _, errors2 = aw.audit(self.root, ["rootuser_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("non-root USER" in e for e in errors2), errors2)

        # USER 0:0 fails
        self.write(
            "zero_web/Dockerfile",
            f'FROM {PY_REF}\nUSER 0:0\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("zero_web/.dockerignore", "__pycache__\n")
        _, errors3 = aw.audit(self.root, ["zero_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("non-root USER" in e for e in errors3), errors3)

        # Numeric non-root USER 65534:65534 passes
        self.write(
            "nobody_web/Dockerfile",
            f'FROM {PY_REF}\nUSER 65534:65534\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("nobody_web/.dockerignore", "__pycache__\n")
        _, errors4 = aw.audit(self.root, ["nobody_web/Dockerfile"], scan_all=False)
        self.assertEqual(errors4, [])

        # Exempt bases nginx-base and overleaf-tex-base pass without USER
        self.write(
            "static_web/Dockerfile",
            f'FROM {NGINX_REF}\nHEALTHCHECK CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:80/_osworld/healthz"]\n',
        )
        self.write("static_web/.dockerignore", "*.log\n")
        self.write(
            "overleaf_web/Dockerfile",
            f'FROM {OVERLEAF_REF}\nHEALTHCHECK CMD ["curl", "-fsS", "http://127.0.0.1:80/_osworld/healthz"]\n',
        )
        self.write("overleaf_web/.dockerignore", "*.log\n")
        _, errors5 = aw.audit(
            self.root, ["static_web/Dockerfile", "overleaf_web/Dockerfile"], scan_all=False
        )
        self.assertEqual(errors5, [])

    def test_reject_hex_escape_and_python_syntax_error(self) -> None:
        self.write(
            "hex_web/Dockerfile",
            'FROM python:3.12-slim\nUSER app\nHEALTHCHECK CMD ["python", "-c", "print(\\x27/_osworld/healthz\\x27)"]\n',
        )
        self.write("hex_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["hex_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("\\x27/\\x22" in e for e in errors), errors)

        self.write(
            "syn_web/Dockerfile",
            'FROM python:3.12-slim\nUSER app\nHEALTHCHECK CMD ["python3", "-c", "import os; if True # /_osworld/healthz"]\n',
        )
        self.write("syn_web/.dockerignore", "__pycache__\n")
        _, errors2 = aw.audit(self.root, ["syn_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("python -c syntax error" in e for e in errors2), errors2)

    def test_reject_copy_dot_before_dependency_install(self) -> None:
        self.write(
            "badcache_web/Dockerfile",
            """FROM node:22-bookworm-slim
WORKDIR /app
COPY . .
RUN npm ci
USER node
HEALTHCHECK CMD ["node", "-e", "fetch('http://127.0.0.1:3000/_osworld/healthz')"]
""",
        )
        self.write("badcache_web/.dockerignore", "node_modules\n")
        _, errors = aw.audit(self.root, ["badcache_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("npm ci" in e and "COPY ." in e for e in errors), errors)

        # COPY requirements.txt . (dest is '.') must NOT trigger false positive
        self.write(
            "goodcache_web/Dockerfile",
            """FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
USER app
HEALTHCHECK CMD ["python", "-c", "print('/_osworld/healthz')"]
""",
        )
        self.write("goodcache_web/.dockerignore", "__pycache__\n")
        _, errors2 = aw.audit(self.root, ["goodcache_web/Dockerfile"], scan_all=False)
        self.assertEqual(errors2, [])

    def test_reject_forbidden_layout_and_subdirs(self) -> None:
        self.write_lock(with_recipes=True)
        self.write("tasks/task_1_001/index.html", "<h1>hi</h1>\n")
        self.write("shared/mailhub_web/app.py", "x = 1\n")
        self.write("task_3_099/app.py", "x = 1\n")
        self.write("good_web/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("good_web/.dockerignore", "__pycache__\n")
        self.write("good_web/research/notes.json", "{}\n")
        self.write("good_web/evaluator/grade.py", "x = 1\n")
        self.write("good_web/public/reference-assets/hotel.webp", b"RIFF")
        # Regular test files are not blocked by filename regex
        self.write("good_web/tests/test_task2021_storefront.py", "def test_ok(): pass\n")
        _, errors = aw.audit(self.root, [], scan_all=True)
        joined = "\n".join(errors)
        for expected in (
            "tasks/",
            "shared/",
            "task_3_099/",
            "good_web/research/",
            "good_web/evaluator/",
            "good_web/public/reference-assets/",
        ):
            self.assertIn(expected, joined)
        self.assertNotIn("test_task2021_storefront.py", joined)

    def test_site_and_runtime_dockerfile_presence_without_suffix_policing(self) -> None:
        self.write_lock(with_recipes=True)
        # Non-_web top-level dir WITH Dockerfile passes cleanly
        self.write("libre_wedding_planner/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("libre_wedding_planner/.dockerignore", "__pycache__\n")
        _, errors_ok = aw.audit(self.root, [], scan_all=True)
        self.assertEqual(errors_ok, [])

        # Non-infra top-level dirs and runtimes/<cap> WITHOUT Dockerfile fail
        self.write("schedule_management_web/server.py", "print('ok')\n")
        self.write("bare_portal/app.py", "print('ok')\n")
        self.write("runtimes/python_calc/server.py", "print('ok')\n")
        _, errors = aw.audit(self.root, [], scan_all=True)
        joined = "\n".join(errors)
        self.assertIn("schedule_management_web/: missing Dockerfile", joined)
        self.assertIn("bare_portal/: missing Dockerfile", joined)
        self.assertIn("runtimes/python_calc/: missing Dockerfile", joined)

    def test_reject_lockfile_entry_without_base_recipe_or_duplicate_repo(self) -> None:
        self.write_lock(with_recipes=False)
        _, errors = aw.audit(self.root, [], scan_all=True)
        joined = "\n".join(errors)
        self.assertIn("missing recipe", joined)
        self.assertIn("overleaf-tex-base", joined)

        dup_lock = {
            "schema_version": 1,
            "registry": REGISTRY,
            "images": [
                {"name": "python-base", "repository": "osworld-web/python-base", "tag": "v1", "digest": PY_DIGEST},
            ],
            "mirrors": [
                {"name": "node-base", "repository": "osworld-web/python-base", "tag": "v1", "digest": NODE_DIGEST},
            ],
        }
        self.write_lock(dup_lock, with_recipes=True)
        _, errors_dup = aw.audit(self.root, [], scan_all=True)
        self.assertTrue(any("duplicate repository 'osworld-web/python-base'" in e for e in errors_dup), errors_dup)

    def test_vendor_parity_enforces_root_shared_libs_only(self) -> None:
        self.write_lock(with_recipes=True)
        for site in ("hilton_mock_web", "stayatlas_web", "travelhub_ad_web"):
            self.write(f"{site}/Dockerfile", CLEAN_PY_DOCKERFILE)
            self.write(f"{site}/.dockerignore", "__pycache__\n")
        # Repo-root shared library (group_market/engine.mjs) must stay byte-identical
        self.write("group_market/engine.mjs", "export const v = 2;\n")
        self.write("hilton_mock_web/src/lib/vendor/group_market/engine.mjs", "export const v = 2;\n")
        self.write("stayatlas_web/src/lib/vendor/group_market/engine.mjs", "export const v = 1;\n")
        # Divergent site-specific UI components & static vendor assets must NOT hard-fail
        self.write("hilton_mock_web/src/components/MarketPanel.tsx", "export default function M() { return 2; }\n")
        self.write("stayatlas_web/src/components/vendor/MarketPanel.tsx", "export default function M() { return 2; }\n")
        self.write("travelhub_ad_web/src/components/vendor/MarketPanel.tsx", "export default function M() { return 1; }\n")
        self.write("hilton_mock_web/static/vendor/fonts/fonts.css", "@font-face { font-family: A; }\n")
        self.write("stayatlas_web/static/vendor/fonts/fonts.css", "@font-face { font-family: B; }\n")

        _, errors = aw.audit(self.root, [], scan_all=True)
        self.assertEqual(
            errors,
            [
                "stayatlas_web/src/lib/vendor/group_market/engine.mjs: "
                "vendored file diverges from canonical 'group_market/engine.mjs' (keep byte-identical)"
            ],
        )

        # Sync group_market/engine.mjs -> 0 errors even with customized UI components
        self.write("stayatlas_web/src/lib/vendor/group_market/engine.mjs", "export const v = 2;\n")
        _, errors2 = aw.audit(self.root, [], scan_all=True)
        self.assertEqual(errors2, [])

    def test_diff_base_bom_advisory_image_provenance_and_impact_notices(self) -> None:
        self.init_git()
        self.write_lock(with_recipes=True)
        self.write("mailhub_web/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("mailhub_web/.dockerignore", "__pycache__\n")
        self.write("mailhub_web/legacy.txt", b"\xef\xbb\xbfpre-existing bom untouched\n")
        self.write("travel_web/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("travel_web/.dockerignore", "__pycache__\n")
        self.git_commit_all("base")

        # Add BOM text file (hard error), binary image without SOURCES.md (advisory notice only), touch shared site
        self.write("mailhub_web/new_file.py", b"\xef\xbb\xbfx = 1\n")
        self.write("travel_web/public/photo.jpg", b"\xff\xd8\xff\xe0fakejpg")
        self.write("travel_web/public/favicon.ico", b"\x00\x00\x01\x00")

        notices: list[str] = []
        _, errors = aw.audit(self.root, [], scan_all=True, diff_base="HEAD", notices=notices)
        joined_err = "\n".join(errors)
        joined_notices = "\n".join(notices)

        self.assertIn("mailhub_web/new_file.py: added/modified text file contains UTF-8 BOM", joined_err)
        self.assertNotIn("legacy.txt", joined_err)
        # Missing SOURCES.md is advisory NOTICE, NOT a hard error
        self.assertNotIn("photo.jpg", joined_err)
        self.assertIn("travel_web/ added/modified binary image(s) (travel_web/public/photo.jpg) without travel_web/SOURCES.md", joined_notices)
        self.assertNotIn("favicon.ico", joined_notices)
        self.assertIn("Shared site(s) modified: mailhub_web/", joined_notices)
        self.assertIn("mailhub_web/", joined_notices)
        self.assertIn("travel_web/", joined_notices)

        # Fix BOM -> 0 errors even without SOURCES.md; unrelated README headings still emit provenance NOTICE
        self.write("mailhub_web/new_file.py", "x = 1\n")
        self.write(
            "travel_web/README.md",
            "# Travel\n\n## Resources and state\nSee docs.\n\n## Source and tests\nRun pytest.\n",
        )
        notices_unrelated: list[str] = []
        _, errors_clean = aw.audit(self.root, [], scan_all=True, diff_base="HEAD", notices=notices_unrelated)
        self.assertEqual(errors_clean, [])
        self.assertTrue(
            any("without travel_web/SOURCES.md" in n for n in notices_unrelated),
            notices_unrelated,
        )

        # Adding SOURCES.md or explicit provenance heading clears the advisory notice
        self.write("travel_web/SOURCES.md", "# Image Sources\nphoto.jpg: CC0 synthetic\n")
        notices_with_sources: list[str] = []
        _, errors_sources = aw.audit(self.root, [], scan_all=True, diff_base="HEAD", notices=notices_with_sources)
        self.assertEqual(errors_sources, [])
        self.assertFalse(any("SOURCES.md" in n for n in notices_with_sources), notices_with_sources)

        (self.root / "travel_web/SOURCES.md").unlink()
        self.write("travel_web/README.md", "# Travel\n\n## Image Attribution\nphoto.jpg: CC0 synthetic\n")
        notices_readme: list[str] = []
        _, errors_readme = aw.audit(self.root, [], scan_all=True, diff_base="HEAD", notices=notices_readme)
        self.assertEqual(errors_readme, [])
        self.assertFalse(any("SOURCES.md" in n for n in notices_readme), notices_readme)

        # Invalid diff-base ref fails closed
        _, errors3 = aw.audit(self.root, [], scan_all=True, diff_base="nonexistent-ref-xyz")
        self.assertTrue(any("unknown git ref" in e for e in errors3), errors3)

    def test_reject_missing_and_misnamed_dockerignore(self) -> None:
        self.write("noign_web/Dockerfile", CLEAN_PY_DOCKERFILE)
        self.write("noign_web/Dockerfile.dockerignore", "node_modules\n")
        _, errors = aw.audit(self.root, ["noign_web"], scan_all=False)
        self.assertTrue(any("missing companion .dockerignore" in e for e in errors), errors)
        self.assertTrue(any("misnamed dockerignore" in e for e in errors), errors)

    def test_reject_non_l0_and_unresolved_arg_from(self) -> None:
        self.write_lock()
        self.write(
            "badfrom_web/Dockerfile",
            'FROM python:3.12-slim\nUSER app\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("badfrom_web/.dockerignore", "__pycache__\n")
        _, errors = aw.audit(self.root, ["badfrom_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("not in base/base-images.lock.json" in e for e in errors), errors)

        self.write(
            "unres_web/Dockerfile",
            'ARG PYTHON_BASE_IMAGE\nFROM ${PYTHON_BASE_IMAGE}\nUSER app\nHEALTHCHECK CMD ["python", "-c", "print(\'/_osworld/healthz\')"]\n',
        )
        self.write("unres_web/.dockerignore", "__pycache__\n")
        _, errors2 = aw.audit(self.root, ["unres_web/Dockerfile"], scan_all=False)
        self.assertTrue(any("unresolved ARG" in e for e in errors2), errors2)


if __name__ == "__main__":
    unittest.main()

import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import build_web
import pull_upstream
from contextlib import ExitStack


class DirectTests(unittest.TestCase):
    def test_staged_cleanup(self):
        with patch.object(build_web.subprocess, "run") as run:
            with ExitStack() as stack:
                path = build_web.prepared_context(
                    "rental-workplace", Path("inputs"), stack
                )
                self.assertTrue(path.parent.exists())
                self.assertEqual(
                    run.call_args.args[0][-2:],
                    ["inputs/rental-workplace.tar.gz", str(path)],
                )
            self.assertFalse(path.parent.exists())

    @unittest.skipUnless(os.environ.get("OSWORLD_WEB_INPUTS"), "requires gated site archives")
    def test_prepare_from_source_archive(self):
        inputs = Path(os.environ["OSWORLD_WEB_INPUTS"]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for directory in set(build_web.STAGED.values()) | {"rental_suite"}:
                shutil.copytree(build_web.ROOT / directory, root / directory)
            with patch.object(build_web, "ROOT", root), patch.dict(
                os.environ, {"GIT_DIR": str(root / "missing-git-dir")}
            ):
                self.assertTrue((root / "rental_workplace_suite/voice/agi.py").is_file())
                for name in build_web.STAGED:
                    with self.subTest(name=name), ExitStack() as stack:
                        context = build_web.prepared_context(name, inputs, stack)
                        self.assertTrue((context / "Dockerfile").is_file())
                        if name == "rental-workplace":
                            self.assertTrue((context / "server/app.py").is_file())
                        if name.startswith("researchdesk-"):
                            self.assertTrue((context / "frontend/package-lock.json").is_file())
                            service = context / "sites/teamchat/backend/app/teamchat_service.py"
                            self.assertIn("data:image/", service.read_text())

    def test_upstream_digest_only(self):
        for spec in pull_upstream.IMAGES.values():
            self.assertRegex(spec["source"], r"@sha256:[0-9a-f]{64}$")

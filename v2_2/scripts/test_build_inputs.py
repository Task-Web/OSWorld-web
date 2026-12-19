from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import build_web
import pull_upstream
import rental_images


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

    @patch("pull_upstream.subprocess.run")
    def test_upstream_cached_and_missing(self, run):
        entry = pull_upstream.IMAGES["caddy"]
        good = json.dumps([dict(Id=entry["config_id"], Os="linux", Architecture="amd64")])
        for missing in (True, False):
            run.reset_mock()
            run.return_value = subprocess.CompletedProcess([], int(missing), stdout=good)
            with patch("pull_upstream.subprocess.check_output", return_value=good):
                pull_upstream.pull("caddy", True, "20270115")
            cmds = [c.args[0] for c in run.call_args_list]
            self.assertEqual(sum(c[1] == "pull" for c in cmds), int(missing))
            self.assertEqual(cmds[-1][-1], "osworld-web-local/harbor-gateway:20270115")

    @patch("rental_images.subprocess.run")
    def test_check_all_rental_bundles_before_loading(self, run):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundles = {name: hashlib.sha256(name.encode()).hexdigest()
                       for name in rental_images.BUNDLES}
            for name in bundles:
                (root / name).write_text(name)
            with patch.object(rental_images, "BUNDLES", bundles):
                last = list(bundles)[-1]
                (root / last).write_text("damaged")
                with self.assertRaisesRegex(ValueError, "Incorrect Rental bundle"):
                    rental_images.load_bundles(root)
                run.assert_not_called()
                (root / last).write_text(last)
                rental_images.load_bundles(root)
                self.assertEqual(run.call_count, 4)

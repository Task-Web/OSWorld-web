import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dated_release as release
import prepare_web_release


class DatedTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(release.manifest_path("20261219").read_text())

    def test_all_and_dedup(self):
        images = release.select(self.data, None)
        self.assertEqual(len(images), 69)
        self.assertEqual(len({i["repository"] for i in images}), 69)
        self.assertNotIn("tasks", self.data)
        self.assertNotIn("main", self.data)
        self.assertEqual(len(release.select(self.data, ["meridian", "meridian"])), 1)
        self.assertTrue(all(i["pull"].endswith(":20261219") for i in images))
        self.assertIn("harbor-gitlab", self.data["images"])
        self.assertIn("rental-wordpress-cli", self.data["images"])

    def test_reject_invalid(self):
        for name in ["bad", "../../outside", "osworld-web/meridian:latest"]:
            with self.assertRaises(ValueError):
                release.select(self.data, [name])

    @patch("dated_release.subprocess.run")
    def test_no_overwrite(self, run):
        image = release.select(self.data, ["meridian"])[0]
        run.return_value = subprocess.CompletedProcess([], 0, stdout=b"{}")
        with self.assertRaisesRegex(ValueError, "mismatched"):
            release.verify(image["pull"], image, missing_ok=True)
        run.return_value = subprocess.CompletedProcess([], 1, stderr=b"denied")
        with self.assertRaises(subprocess.CalledProcessError):
            release.verify(image["pull"], image, missing_ok=True)

    @patch("dated_release.subprocess.run")
    @patch("dated_release.verify", side_effect=[True, False, True])
    def test_mirror(self, verify, run):
        item = release.select(self.data, ["meridian"])[0]
        release.copy(item, "harbor.example/lab/osworld-web")
        self.assertIn("--preserve-digests", run.call_args.args[0])
        self.assertTrue(
            run.call_args.args[0][-1].startswith(
                "docker://harbor.example/lab/osworld-web/"
            )
        )
        self.assertEqual(verify.call_count, 3)

    def test_date_change(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            release, "RELEASES", Path(tmp)
        ):
            previous = Path(tmp) / "20261219.json"
            previous.write_text(json.dumps(self.data))
            for other in ("v2.2-preview", "20261232", "20261301"):
                (Path(tmp) / (other + ".json")).write_text("{}")
            target = prepare_web_release.prepare("20261220", previous, [], "a" * 40)
            self.assertEqual(release.manifest_path(), previous)
            new = json.loads(target.read_text())
            self.assertEqual(new["images"], self.data["images"])
            self.assertEqual(new["version"], "20261220")
            self.assertEqual(
                set(new), {"schema", "registry", "version", "images", "websites_commit"}
            )
            target.rename(Path(tmp) / target.name)
            self.assertEqual(release.manifest_path().stem, "20261220")
            self.assertEqual(release.manifest_path("20261219"), previous)
            with self.assertRaises(FileExistsError):
                prepare_web_release.prepare("20261220", previous, [], "a" * 40)
            with self.assertRaises(ValueError):
                release.manifest_path("../20261219")

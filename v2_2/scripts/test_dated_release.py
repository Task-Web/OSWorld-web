import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dated_release as release


class DatedTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(release.manifest_path("20261219").read_text())

    def test_all_and_dedup(self):
        images = release.select(self.data, None)
        self.assertEqual(len(images), 70)
        self.assertEqual(len({i["repository"] for i in images}), 70)
        self.assertNotIn("tasks", self.data)
        self.assertNotIn("main", self.data)
        self.assertEqual(len(release.select(self.data, ["meridian", "meridian"])), 1)
        self.assertTrue(all(i["pull"].endswith(":20261219") for i in images))
        self.assertIn("harbor-gitlab", self.data["images"])
        self.assertIn("eventix_21_021", self.data["images"])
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
        ), patch.object(release, "push") as push, patch.object(release, "verify") as verify:
            previous = Path(tmp) / "20261219.json"
            previous.write_text(json.dumps(self.data))
            for other in ("v2.2-preview", "20261232", "20261301"):
                (Path(tmp) / (other + ".json")).write_text("{}")
            args = (["meridian"], "local", "ghcr.io/example/osworld-web", "20261220", "a" * 40)
            push.return_value = self.data["images"]["meridian"]
            verify.side_effect = ValueError("mismatch")
            with self.assertRaises(ValueError):
                release.publish(*args)
            self.assertEqual(release.manifest_path(), previous)
            verify.side_effect = None
            release.publish(*args)
            new = json.loads(release.manifest_path().read_text())
            self.assertEqual(list(new["images"]), ["meridian"])
            self.assertEqual(new["websites_commit"], "a" * 40)
            self.assertEqual(release.select(new)[0]["pull"], "ghcr.io/example/osworld-web/meridian:20261220")
            with self.assertRaises(FileExistsError):
                release.publish(*args)
            self.assertEqual(push.call_count, 2)
            with self.assertRaises(ValueError):
                release.manifest_path("../20261219")

    @patch("dated_release.subprocess.check_output")
    @patch("dated_release.inspect_remote")
    @patch("dated_release.subprocess.run")
    def test_push_retry_and_conflict(self, run, inspect, local):
        item = self.data["images"]["meridian"]
        local.return_value = json.dumps([dict(Os="linux", Architecture="amd64", Id=item["config_id"])])
        inspect.side_effect = [None, item, item, dict(item, config_id="sha256:" + "0"*64)]
        self.assertEqual(release.push("local", "remote"), item)
        self.assertEqual(run.call_args.args[0], ["docker", "push", "--platform", "linux/amd64", "remote"])
        run.reset_mock()
        self.assertEqual(release.push("local", "remote"), item)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            release.push("local", "remote")
        run.assert_not_called()

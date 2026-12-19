import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import web_images as cli
from dated_release import select, manifest_path


class DatedImages(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(
            manifest_path("20261219").read_text()
        )
        self.item = select(self.data, ["meridian"])[0]

    def test_duplicate_names(self):
        selected = select(self.data, ["meridian", "meridian"])
        self.assertEqual(len(selected), 1)
        self.assertEqual(len(select(self.data)), len(self.data["images"]))

    def test_unknown_image_or_inconsistent_release(self):
        with self.assertRaises(ValueError):
            select(self.data, ["missing-image"])
        with self.assertRaisesRegex(ValueError, "schema 2"):
            select({"schema": 1, "components": {}})
        with self.assertRaises(ValueError):
            select(dict(self.data, registry="example.org/untrusted"))
        for field, value in [("digest", "latest"), ("config_id", "")]:
            data = copy.deepcopy(self.data)
            data["images"]["meridian"][field] = value
            with self.assertRaises(ValueError):
                select(data, ["meridian"])

    @patch("web_images.check_local")
    @patch("web_images.check_archive")
    @patch("web_images.subprocess.run")
    def test_shared_digest_preserves_both_repositories(self, run, check, local):
        def docker(command, **kwargs):
            if command[1] == "save":
                command[3].write_bytes(command[4].encode())

        run.side_effect = docker
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            items = select(
                self.data, ["researchdesk-funding", "researchdesk-external"]
            )
            for item in items:
                cli.transfer("export", item, directory)
            self.assertEqual(len(list(directory.glob("*.tar"))), 2)
            run.reset_mock()
            for item in items:
                cli.transfer("import", item, directory)
            self.assertEqual(
                [c.args[0][1] for c in run.call_args_list], ["load", "load"]
            )
            run.reset_mock()
            for path in directory.glob("*.tar"):
                path.write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                cli.transfer("import", items[0], directory)
            run.assert_not_called()

    @patch("web_images.subprocess.check_output")
    def test_classic_and_containerd_local_ids(self, inspect):
        info = {"Os": "linux", "Architecture": "amd64"}
        for identity in ["digest", "config_id"]:
            inspect.return_value = json.dumps([{**info, "Id": self.item[identity]}])
            cli.check_local(self.item, "local")
        inspect.return_value = json.dumps([{**info, "Id": "wrong"}])
        with self.assertRaises(ValueError):
            cli.check_local(self.item, "local")

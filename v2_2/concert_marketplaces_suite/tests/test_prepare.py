"""Check the private site build context without downloading the release."""

import io
from pathlib import Path
import runpy
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


PREPARE = Path(__file__).resolve().parents[1] / "prepare.py"


class TestSiteContext(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.archive = Path(temp.name) / "bundle.tar.gz"
        self.dest = Path(temp.name) / "context"

    def prepare(self):
        with patch.object(
            sys, "argv", [str(PREPARE), str(self.archive), str(self.dest)]
        ):
            runpy.run_path(str(PREPARE), run_name="__main__")

    def test_unapproved_snapshot_is_rejected_before_extraction(self):
        self.archive.write_bytes(b"unapproved")
        with self.assertRaisesRegex(SystemExit, "Wrong input archive"):
            self.prepare()
        self.assertFalse(self.dest.exists())

    def prepare_fixture(self):
        # Only substitute the digest for synthetic archives. Use the real tar reader.
        with patch("hashlib.sha256") as sha:
            sha.return_value.hexdigest.return_value = (
                "d5ec825d52da2b2c262b0b81747fd8a57ec2422363334891aaa2c495e7ce54e0"
            )
            self.prepare()

    def test_only_regular_site_files_and_private_inputs_are_staged(self):
        files = {
            "inputs/catalog.json": b"catalog",
            "inputs/prompts/friend.txt": b"private",
            "websites/chat/index.html": b"public",
            "backend-requirements.txt": b"deps",
        }
        excluded = {
            "code/evil.py": b"code",
            "wheels/example.whl": b"wheel",
            str(self.dest.parent / "absolute"): b"absolute",
            "../escape": b"relative",
        }
        with tarfile.open(self.archive, "w:gz") as bundle:
            for name, data in (files | excluded).items():
                item = tarfile.TarInfo(name)
                item.size = len(data)
                bundle.addfile(item, io.BytesIO(data))
            link = tarfile.TarInfo("websites/chat/link")
            link.type = tarfile.SYMTYPE
            link.linkname = "../../inputs/catalog.json"
            bundle.addfile(link)
        self.prepare_fixture()
        sites = self.dest / "sites"
        actual = {
            p.relative_to(sites).as_posix(): p.read_bytes()
            for p in sites.rglob("*")
            if p.is_file() or p.is_symlink()
        }
        self.assertEqual(actual, files)
        self.assertFalse((self.dest.parent / "absolute").exists())
        self.assertFalse((self.dest / "escape").exists())

    def test_traversal_within_allowed_prefix_is_rejected(self):
        with tarfile.open(self.archive, "w:gz") as bundle:
            bundle.addfile(tarfile.TarInfo("websites/../../escape"))
        with self.assertRaises(tarfile.OutsideDestinationError):
            self.prepare_fixture()
        self.assertFalse((self.dest / "escape").exists())

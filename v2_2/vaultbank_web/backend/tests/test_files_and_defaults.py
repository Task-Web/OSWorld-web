from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from fastapi import HTTPException, UploadFile
from app.file_store import FileStore

class BankingFilesTest(unittest.TestCase):
    def test_upload_and_download_are_workspace_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            files=FileStore(directory,'/api')
            saved=files.save_upload(UploadFile(filename='proof.txt',file=BytesIO(b'example')),'one')
            self.assertEqual(files.get_file_path('one',saved.filename).read_bytes(),b'example')
            self.assertIsNone(files.get_file_path('two',saved.filename))
            self.assertIsNone(files.get_file_path('one','../secret'))
            with self.assertRaises(HTTPException):files.list_files('../outside')
    def test_workspace_or_download_symlink_cannot_escape_root(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as external:
            files=FileStore(directory,'/api');outside=Path(external)/'secret';outside.write_text('private')
            (Path(directory)/'linked').symlink_to(external,target_is_directory=True)
            with self.assertRaises(HTTPException):files.list_files('linked')
            own=Path(directory)/'one';own.mkdir();(own/'secret').symlink_to(outside)
            self.assertIsNone(files.get_file_path('one','secret'))
            self.assertEqual(files.list_files('one'),[])
if __name__=='__main__':unittest.main()

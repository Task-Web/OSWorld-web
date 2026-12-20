from io import BytesIO

from fastapi import UploadFile
from app import file_store


def test_upload_download_and_listing_use_configured_files_directory(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    metadata = file_store.save_upload(
        "current-user",
        UploadFile(filename="lecture.pptx", file=BytesIO(b"native upload")),
    )
    path = file_store.resolve_user_file("current-user", metadata["filename"])
    assert path is not None and path.is_relative_to(tmp_path)
    assert path.read_bytes() == b"native upload"
    assert file_store.list_user_files("current-user") == [path]
    assert file_store.resolve_user_file("other-user", metadata["filename"]) is None

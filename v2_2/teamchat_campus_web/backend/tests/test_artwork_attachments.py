"""Download-only attachments survive upload, message storage and a fresh read."""

import hashlib
import io
import zipfile

import pytest

from app import file_store


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["svg", "zip"])
async def test_artwork_bytes_round_trip_without_cross_workspace_access(
    async_client, tmp_path, monkeypatch, kind
):
    monkeypatch.setattr(file_store, "_files_root", lambda: tmp_path)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="4" height="4"/></svg>'
    if kind == "zip":
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("art.svg", svg)
        content, mime = output.getvalue(), "application/zip"
    else:
        content, mime = svg, "image/svg+xml"
    cookie = "artwork-" + kind
    uploaded = await async_client.post(
        "/api/files",
        params={"cookie": cookie},
        files={"files": ("art." + kind, content, mime)},
    )
    assert uploaded.status_code == 200
    metadata = uploaded.json()["files"][0]
    attachment = {
        **metadata,
        "type": "file",
        "mimeType": metadata["type"],
    }
    posted = await async_client.post(
        "/api/teamchat/message",
        params={"cookie": cookie},
        json={
            "conversation_id": "general",
            "conversation_type": "channel",
            "content": "Artwork for review",
            "attachments": [attachment],
        },
    )
    assert posted.status_code == 200
    message_id = posted.json()["message"]["messageId"]
    workspace = await async_client.get(
        "/api/teamchat/workspace", params={"cookie": cookie}
    )
    message = next(
        row
        for row in workspace.json()["teamchat"]["messages"]["general"]
        if row["messageId"] == message_id
    )
    assert message["attachments"] == [attachment]
    downloaded = await async_client.get(metadata["url"], params={"cookie": cookie})
    assert downloaded.status_code == 200
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert (
        hashlib.sha256(downloaded.content).digest() == hashlib.sha256(content).digest()
    )
    inaccessible = await async_client.get(
        metadata["url"], params={"cookie": "another-workspace"}
    )
    assert inaccessible.status_code == 404

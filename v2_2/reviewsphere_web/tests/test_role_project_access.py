from contextlib import nullcontext
import io
import json
from types import SimpleNamespace
import zipfile

import httpx
import pytest

from reviewsphere_web.native import NativeServices
from reviewsphere_web.config import Settings
from reviewsphere_web.persona_tools import RoleTools
from reviewsphere_web.store import Store


def test_push_context_tracks_the_real_branch_and_rejects_foreign_project(tmp_path):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    folder = tmp_path / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(json.dumps({"project": {"id": 2}}))
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    push = {"project_id": 2, "ref": "refs/heads/study", "after": "b" * 40}
    assert native.record_push(sid, push)
    assert native.latest_push(sid) == {"ref": push["ref"], "commit": push["after"]}
    with pytest.raises(ValueError, match="this code workspace"):
        native.record_push(sid, {**push, "project_id": 9})
    assert not native.record_push(sid, {**push, "after": "0" * 40})
    assert native.latest_push(sid)["commit"] == "b" * 40


def test_merge_request_link_reads_the_shared_branch_instead_of_default_main(
    tmp_path, monkeypatch
):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    folder = tmp_path / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(
        json.dumps(
            {
                "accounts": {"collaborator": {}},
                "project": {"id": 2, "default_branch": "main"},
                "lab_project": {"id": 1},
                "gitlab_ids": {"collaborator": 7},
            }
        )
    )
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("shared-study/experiment.py", "print('branch fixture')")
    requests = []

    def transport(request):
        path = request.url.path
        if path.endswith("/repository/archive.zip"):
            requests.append(request.url.params["sha"])
            return httpx.Response(200, content=data.getvalue())
        if path.endswith("/merge_requests/3"):
            return httpx.Response(200, json={"sha": "b" * 40, "source_project_id": 2})
        if "/members/all/" in path:
            return httpx.Response(200, json={"access_level": 30})
        return httpx.Response(200, json={"id": 2, "default_branch": "main"})

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(transport)
    )
    monkeypatch.setattr(
        native,
        "config",
        lambda: {
            "gitlab": {
                "origin": "https://git.example",
                "internal_url": "https://git.example",
                "admin_token": "fixture-only",
            }
        },
    )
    tools = RoleTools(native, None)
    with tools.project_archive(
        sid,
        "collaborator",
        "code",
        None,
        "https://git.example/lab/project/-/merge_requests/3",
    ) as archive:
        assert "shared-study/experiment.py" in archive.namelist()
    assert requests == ["b" * 40]


@pytest.mark.parametrize("frozen", [False, True])
def test_only_the_recipients_delivered_invitation_for_the_requested_project_is_used(
    tmp_path, frozen
):
    store = Store(tmp_path)
    created = store.create("Lab", {})
    sid = created["id"]
    project = "a" * 24
    own = "https://editor.example/project/" + project + "/invite/token/own-token"
    other = "https://editor.example/project/" + project + "/invite/token/someone-else"
    with store.connect() as db:
        db.execute(
            "INSERT INTO native_inbox(id,recipient,subject,body) VALUES(?,?,?,?)",
            ("own", created["accounts"]["collaborator"]["email"], "Invitation", own),
        )
        db.execute(
            "INSERT INTO native_inbox(id,recipient,subject,body) VALUES(?,?,?,?)",
            ("other", created["accounts"]["advisor"]["email"], "Invitation", other),
        )
        if frozen:
            db.execute("UPDATE sessions SET frozen=1 WHERE id=?", (sid,))
    accepted = []
    native = SimpleNamespace(
        store=store,
        config=lambda: {"overleaf": {"origin": "https://editor.example"}},
        accept_invitation=lambda *args: accepted.append(args),
    )
    tools = RoleTools(native, SimpleNamespace(request_lock=lambda *args: nullcontext()))
    assert tools.accept_delivered_invitation(sid, "collaborator", project) is not frozen
    assert accepted == ([] if frozen else [(sid, "collaborator", own)])
    assert tools.accept_delivered_invitation(sid, "collaborator_2", project) is False

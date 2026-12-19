import base64
from contextlib import contextmanager
import hashlib
import io
import json
import zipfile

import httpx
import pytest

from reviewsphere_web.config import Settings
from reviewsphere_web.native import NativeServices
from reviewsphere_web.store import Store
from reviewsphere_web.workspace_catalog import (
    WorkspaceCatalog,
    project_files,
    validate_catalog,
)


def library(source=None):
    project = {
        "key": "reading-copy",
        "name": "Reading copy",
        "files": {"README.md": "Attributed laboratory notes"},
    }
    if source:
        project["source"] = source
    return {"repositories": [project]}


@pytest.mark.parametrize(
    "url",
    [
        "http://codeload.github.com/a.zip",
        "https://127.0.0.1/private",
        "https://raw.githubusercontent.com@internal.example/a",
        "https://raw.githubusercontent.com:8443/a",
        "https://codeload.github.com/a?redirect=private",
    ],
)
def test_library_cannot_fetch_private_or_unpinned_locations(url):
    source = {
        "url": url,
        "bytes": 10,
        "sha256": "a" * 64,
        "members": {"root/LICENSE": "LICENSE"},
    }
    with pytest.raises(ValueError, match="pinned small public archive"):
        validate_catalog(library(source))


def test_archive_digest_and_selected_license_are_verified_before_import(monkeypatch):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("upstream/LICENSE", "Copyright fixture; permission granted.")
        archive.writestr("upstream/example.py", "print('example')\n")
        archive.writestr("upstream/unselected.txt", "Not part of the laboratory copy")
    data = output.getvalue()
    source = {
        "url": "https://codeload.github.com/owner/project/zip/" + "a" * 40,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": {"upstream/LICENSE": "LICENSE", "upstream/example.py": "example.py"},
    }
    client = httpx.Client
    monkeypatch.setattr(
        "reviewsphere_web.workspace_catalog.httpx.Client",
        lambda **kw: client(
            **kw,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, content=data))
        ),
    )
    project = library(source)["repositories"][0]
    validate_catalog(library(source))
    files = project_files(project)
    assert files["LICENSE"] == b"Copyright fixture; permission granted."
    assert "unselected.txt" not in files
    assert set(files) == {"LICENSE", "example.py", "README.md"}
    source["sha256"] = "b" * 64
    with pytest.raises(ValueError, match="differs from the pinned source"):
        project_files(project)


@pytest.mark.parametrize(
    "path",
    [
        "../escape.py",
        "/absolute.py",
        "foo/../bar.py",
        "folder\\escape",
        "foo//bar",
        "a\x00b",
    ],
)
def test_selected_archive_destination_cannot_escape_project(path):
    with pytest.raises(ValueError, match="relative ordinary path"):
        validate_catalog(
            library(
                {
                    "url": "https://codeload.github.com/a",
                    "bytes": 10,
                    "sha256": "a" * 64,
                    "members": {"upstream/file": path},
                }
            )
        )


def test_native_library_reopens_without_overwriting_researcher_edits(
    tmp_path, monkeypatch
):
    catalog = library()
    catalog["repositories"][0]["branches"] = [
        {
            "name": "maya/notes",
            "files": {"notes/question.md": "A hypothesis, not a result"},
        }
    ]
    catalog["papers"] = [
        {
            "key": "layout",
            "name": "Submission layout",
            "files": {
                "main.tex": "\\documentclass{article}\\begin{document}Template\\end{document}"
            },
        }
    ]
    store = Store(tmp_path)
    sid = store.create("Laboratory", {"workspace_projects": catalog})["id"]
    (tmp_path / "native" / sid).mkdir(parents=True)
    writes, projects = [], []

    def handle(request):
        path = request.url.path
        if request.method == "POST":
            writes.append(path)
        if path == "/api/v4/projects" and request.method == "POST":
            body = json.loads(request.content)
            assert body["namespace_id"] == 10
            return httpx.Response(
                201,
                json={
                    "id": 99,
                    "web_url": "https://git.example/lab/reading-copy",
                    "default_branch": "main",
                },
            )
        if "/repository/files/" in path or "/repository/branches/" in path:
            return httpx.Response(404, json={})
        if path.endswith("/repository/commits"):
            body = json.loads(request.content)
            assert all(a["encoding"] == "base64" for a in body["actions"])
            assert all(base64.b64decode(a["content"]) for a in body["actions"])
            return httpx.Response(201, json={"id": "a" * 40})
        if path.startswith("/api/v4/projects/"):
            return httpx.Response(404, json={})
        if path == "/api/project":
            return httpx.Response(200, json={"projects": projects})
        if path == "/project/new/upload":
            assert b"main.tex" in request.content
            projects.append({"id": "b" * 24, "name": "Submission layout"})
            return httpx.Response(200, json={"success": True, "project_id": "b" * 24})
        if path.endswith("/rename"):
            assert json.loads(request.content)["newProjectName"] == "Submission layout"
            return httpx.Response(200, json={})
        if path == "/project":
            return httpx.Response(200, text='<meta name="ol-csrfToken" content="test">')
        pytest.fail("Unexpected native request " + path)

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(handle)
    )
    service = {"internal_url": "https://git.example", "origin": "https://git.example"}
    config = {"gitlab": service, "overleaf": service}

    @contextmanager
    def login(*args):
        with native.client(service) as client:
            yield client

    monkeypatch.setattr(native, "overleaf_login", login)
    value = {
        "accounts": store.issued(sid),
        "gitlab_token": "fixture",
        "lab_group": {"id": 10},
    }
    WorkspaceCatalog(native).ensure(sid, value, config)
    assert value["project_library"]["papers"]["layout"]["project_id"] == "b" * 24
    first_writes = list(writes)
    WorkspaceCatalog(native).ensure(sid, value, config)
    assert writes == first_writes
    assert writes.count("/project/new/upload") == 1
    assert (
        tmp_path / "native" / sid / "project-library.json"
    ).stat().st_mode & 0o077 == 0


def test_initial_mail_keeps_sent_to_cc_and_private_dm_participants(tmp_path):
    context = {
        "team_correspondence": [
            {
                "role": "collaborator",
                "channel": "mail",
                "conversation": "protocol",
                "subject": "Timing",
                "to": ["author"],
                "cc": ["advisor"],
                "body": "Check the timing boundary.",
            },
            {
                "role": "author",
                "channel": "mail",
                "conversation": "protocol",
                "subject": "Re: Timing",
                "to": ["collaborator"],
                "cc": ["advisor"],
                "body": "I will keep the records.",
            },
            {
                "role": "advisor",
                "channel": "chat",
                "conversation": "dm-advisor",
                "body": "An unfinished idea.",
            },
            {
                "role": "author",
                "channel": "chat",
                "conversation": "dm-advisor",
                "body": "I'll read it.",
            },
        ]
    }
    store = Store(tmp_path)
    sid = store.create("Lab", context)["id"]
    captured = {}

    def handle(request):
        captured[request.url.host] = json.loads(request.content)
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(handle)
    )
    people = store.issued(sid)
    native.mailbox(
        sid,
        people["author"],
        {"origin": "https://mail.example", "internal_url": "http://mail"},
    )
    native.teamchat(
        sid, people, {"origin": "https://chat.example", "internal_url": "http://chat"}
    )
    emails = captured["mail"]["data"]["emails"]
    assert emails[0]["folder"] == "inbox" and emails[1]["folder"] == "sent"
    assert emails[1]["to"][0]["email"] == people["collaborator"]["email"]
    assert emails[0]["cc"][0]["email"] == people["advisor"]["email"]
    with store.connect() as db:
        advisor_mail = db.execute(
            "SELECT body,state FROM native_inbox WHERE recipient=?",
            (people["advisor"]["email"],),
        ).fetchall()
        unrelated = db.execute(
            "SELECT body FROM native_inbox WHERE recipient=?",
            (people["collaborator_2"]["email"],),
        ).fetchall()
    assert len(advisor_mail) == 2 and all(
        r["state"] == "processed" for r in advisor_mail
    )
    assert not unrelated
    chat = captured["chat"]["data"]["teamchat"]
    assert [m["senderId"] for m in chat["messages"]["dm-advisor"]] == [
        "advisor",
        "author",
    ]
    assert (
        next(d for d in chat["dms"] if d["dmId"] == "dm-advisor")["lastMessage"]
        == "I'll read it."
    )


def test_mail_cc_reaches_only_corresponding_persona_history(tmp_path):
    from reviewsphere_web.correspondence import CorrespondenceStore
    from reviewsphere_web.personas import Workbench, context

    store = Store(tmp_path)
    sid = store.create(
        "Lab",
        {
            "team_correspondence": [
                {
                    "role": "author",
                    "channel": "mail",
                    "to": ["collaborator"],
                    "cc": ["advisor"],
                    "conversation": "private-protocol",
                    "body": "A private measurement question",
                }
            ]
        },
    )["id"]
    correspondence = CorrespondenceStore(store)
    roles = {
        r: {"background": r}
        for r in ("advisor", "collaborator", "collaborator_2", "collaborator_3")
    }
    correspondence.create(sid, roles)
    for role in roles:
        correspondence.queue(sid, role, "chat", role, "Any update?", "dm-" + role)
        saved = correspondence.load(sid)
        view = context(
            Workbench(saved["scenario"], saved["state"]),
            saved["state"]["persona_requests"][-1],
        )
        assert ("A private measurement question" in json.dumps(view)) == (
            role in {"advisor", "collaborator"}
        )


def test_actual_recipient_can_accept_an_invitation_to_a_copied_template(
    tmp_path, monkeypatch
):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    people = store.issued(sid)
    folder = tmp_path / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(
        json.dumps({"accounts": people, "paper_project": {"project_id": "a" * 24}})
    )
    copied_id = "b" * 24
    url = "https://editor.example/project/" + copied_id + "/invite/token/actual"
    with store.connect() as db:
        db.execute(
            "INSERT INTO native_inbox(id,recipient,subject,body) VALUES(?,?,?,?)",
            ("invitation", people["advisor"]["email"], "Paper invitation", url),
        )
    accepted = []

    def handle(request):
        if request.url.path == "/api/project":
            return httpx.Response(
                200,
                json={
                    "projects": (
                        [{"id": copied_id, "name": "New paper copy"}]
                        if request.headers.get("x-fixture-email")
                        == people["author"]["email"]
                        or accepted
                        else []
                    )
                },
            )
        if request.method == "GET":
            return httpx.Response(200, text='<meta name="ol-csrfToken" content="test">')
        accepted.append(request.url.path)
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(handle)
    )
    service = {
        "origin": "https://editor.example",
        "internal_url": "https://editor.example",
    }
    monkeypatch.setattr(native, "config", lambda: {"overleaf": service})

    @contextmanager
    def login(*args):
        with native.client(service) as client:
            client.headers["X-Fixture-Email"] = args[1]
            yield client

    monkeypatch.setattr(native, "overleaf_login", login)
    native.accept_invitation(sid, "advisor", url)
    assert accepted == ["/project/" + copied_id + "/invite/token/actual/accept"]
    native.accept_invitation(sid, "advisor", url)
    assert len(accepted) == 1
    with pytest.raises(ValueError, match="named recipient"):
        native.accept_invitation(sid, "collaborator", url)


def test_named_hf_archive_is_verified_without_storing_its_signed_capability(
    monkeypatch,
):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("upstream/LICENSE", "Retained upstream license")
        archive.writestr("upstream/model.py", "class Model: pass\n")
    data = output.getvalue()
    source = {
        "asset": "baseline",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": {"upstream/LICENSE": "LICENSE", "upstream/model.py": "model.py"},
    }
    signed = {
        "baseline": {
            "url": "https://cas-bridge.xethub.hf.co/pinned?Signature=ephemeral",
            "bytes": len(data),
            "sha256": source["sha256"],
        }
    }
    requests = []

    def respond(request):
        requests.append(request)
        assert "authorization" not in request.headers
        return httpx.Response(200, content=data)

    client = httpx.Client
    monkeypatch.setattr(
        "reviewsphere_web.workspace_catalog.httpx.Client",
        lambda **kw: client(**kw, transport=httpx.MockTransport(respond)),
    )
    project = library(source)["repositories"][0]
    validate_catalog(library(source))
    files = project_files(project, signed)
    assert files["LICENSE"] == b"Retained upstream license"
    assert files["model.py"] == b"class Model: pass\n"
    assert str(requests[0].url) == signed["baseline"]["url"]
    assert "ephemeral" not in json.dumps(project)


@pytest.mark.parametrize(
    "change",
    [
        {"url": "http://cdn-lfs.hf.co/a"},
        {"url": "https://hf.co.evil.example/a"},
        {"url": "https://127.0.0.1/private"},
        {"sha256": "b" * 64},
        {"bytes": 9},
    ],
)
def test_named_hf_download_must_match_the_declared_pin(change):
    from reviewsphere_web.workspace_catalog import resolve_source

    source = {"asset": "baseline", "sha256": "a" * 64, "bytes": 10}
    supplied = {
        "url": "https://cdn-lfs.hf.co/asset?Signature=short-lived",
        "sha256": "a" * 64,
        "bytes": 10,
        **change,
    }
    with pytest.raises(ValueError, match="matching pinned HF asset"):
        resolve_source(source, {"baseline": supplied})


def test_signed_sources_use_only_the_private_native_request(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from reviewsphere_web.app import create_app

    app = create_app(Settings(tmp_path, "operator-fixture"))
    case = app.state.store.create("Lab", {})
    calls = []

    def provision(sid, sources=None):
        calls.append((sid, sources))
        return {"ready": True}

    monkeypatch.setattr(app.state.native, "provision", provision)
    sources = {"baseline": {"url": "https://cdn-lfs.hf.co/input?Signature=ephemeral"}}
    endpoint = "/api/operator/sessions/" + case["id"] + "/native"
    with TestClient(app) as client:
        assert client.post(endpoint, json={"sources": sources}).status_code == 403
        for body in ({}, {"sources": sources}):
            response = client.post(
                endpoint,
                json=body,
                headers={"Authorization": "Bearer operator-fixture"},
            )
            assert response.status_code == 200 and "ephemeral" not in response.text
    assert calls == [(case["id"], {}), (case["id"], sources)]
    assert "ephemeral" not in json.dumps(app.state.store.session(case["id"]))


def test_colleague_workspace_lists_actual_presentation_keys(tmp_path, monkeypatch):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    record = tmp_path / "native" / sid / "accounts.json"
    record.parent.mkdir(parents=True)
    record.write_text("{}")
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    monkeypatch.setattr(native, "config", lambda: {})
    decks = [
        {
            "id": key,
            "url": "https://slides.example/" + key,
            "slides": ["private content"],
        }
        for key in ("lecture", "new-results")
    ]
    monkeypatch.setattr(
        native,
        "public_workspace",
        lambda *args: {
            "links": {},
            "entrypoints": {},
            "projects": {},
            "directory": [],
            "author_account": store.issued(sid)["author"],
            "presentations": decks,
        },
    )
    view = native.author_view(sid)
    assert view["presentations"] == [
        {"id": deck["id"], "url": deck["url"]} for deck in decks
    ]


def test_named_asset_imports_from_the_mounted_digest_without_http(
    tmp_path, monkeypatch
):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("upstream/LICENSE", "Retained license")
    data = output.getvalue()
    source = {
        "asset": "reference",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": {"upstream/LICENSE": "LICENSE"},
    }
    archive_path = tmp_path / (source["sha256"] + ".zip")
    archive_path.write_bytes(data)

    def fail_network(**kwargs):
        pytest.fail("Mounted archive import used HTTP")

    monkeypatch.setattr("reviewsphere_web.workspace_catalog.httpx.Client", fail_network)
    project = {"source": source}
    assert project_files(project, archive_directory=tmp_path) == {
        "LICENSE": b"Retained license"
    }

    archive_path.write_bytes(b"?" * len(data))
    with pytest.raises(ValueError, match="differs from the pinned source"):
        project_files(project, archive_directory=tmp_path)

    direct = {key: value for key, value in source.items() if key != "asset"}
    direct["url"] = "https://codeload.github.com/example/reference"
    with pytest.raises(ValueError, match="named asset"):
        project_files({"source": direct}, archive_directory=tmp_path)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_documentation_is_disabled(tmp_path, path):
    from fastapi.testclient import TestClient
    from reviewsphere_web.app import create_app

    app = create_app(Settings(tmp_path, "operator-fixture"))
    with TestClient(app) as client:
        assert client.get(path).status_code == 404

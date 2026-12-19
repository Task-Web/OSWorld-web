import pytest

from reviewsphere_web.config import Settings
from reviewsphere_web.native import NativeServices
from reviewsphere_web.smtp import NativeMail
from reviewsphere_web.store import Store


def test_editor_invitation_is_accepted_for_its_actual_recipient(tmp_path, monkeypatch):
    import json

    store = Store(tmp_path)
    issued = store.create("Lab", {})
    sid = issued["id"]
    root = store.root / "native" / sid
    root.mkdir(parents=True)
    (root / "accounts.json").write_text(json.dumps({}))
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    monkeypatch.setattr(
        native, "config", lambda: {"overleaf": {"origin": "https://editor.example"}}
    )
    notified, accepted = [], []
    monkeypatch.setattr(
        native,
        "accept_invitation",
        lambda *args, **kwargs: accepted.append((args, kwargs)),
    )
    mail = NativeMail(native, on_notification=lambda *args: notified.append(args))
    address = issued["accounts"]["advisor"]["email"]
    url = "https://editor.example/project/" + "a" * 24 + "/invite/token/own-invitation"
    try:
        mail.receive(address, "Project invitation", "Alex invited you: " + url)
        assert len(notified) == 1
        assert notified[0][:2] == (sid, "advisor")
        assert notified[0][3] == "Project invitation"
        assert "your editor project access is active" in notified[0][4]
        assert accepted == [((sid, "advisor", url), {"source": "smtp_auto"})]
        mail.receive(address, "Account activation", "Set your account password")
        mail.receive(
            address,
            "Foreign invitation",
            url.replace("editor.example", "other.example"),
        )
        assert len(notified) == 1
        assert len(accepted) == 1
    finally:
        mail.close()


def test_member_message_delivery_retries_do_not_duplicate_durable_correspondence(
    tmp_path,
):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    first = store.member_message(sid, "followup", "Wei Chen", "Compare alternatives")
    again = store.member_message(sid, "followup", "Wei Chen", "Compare alternatives")
    assert first["id"] == again["id"]
    assert len(Store(tmp_path).export(sid)["messages"]) == 1
    with pytest.raises(ValueError):
        store.member_message(sid, "followup", "Wei Chen", "Different request")


def test_mail_cannot_accept_a_foreign_invitation_url(tmp_path, monkeypatch):
    store = Store(tmp_path)
    workspace = store.create("Lab", {})
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    monkeypatch.setattr(
        native,
        "config",
        lambda: {"overleaf": {"origin": "http://overleaf.research.example"}},
    )

    def forbidden(*args):
        pytest.fail("Foreign invitation must not authenticate to any service")

    monkeypatch.setattr(native, "overleaf_login", forbidden)
    mail = NativeMail(native)
    try:
        with pytest.raises(ValueError, match="configured native editor"):
            native.accept_invitation(
                workspace["id"],
                "advisor",
                "http://foreign.example/project/" + "a" * 24 + "/invite/token/private",
            )
        assert not store.export(workspace["id"])["events"]
    finally:
        mail.close()


def test_real_login_session_remains_open_in_the_caller_context(tmp_path):
    import httpx

    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path == "/login" and request.method == "GET":
            return httpx.Response(
                200, text='<meta name="ol-csrfToken" content="fixture">'
            )
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "fixture"), None, transport=httpx.MockTransport(handle)
    )
    service = {
        "origin": "http://overleaf.research.example",
        "internal_url": "http://overleaf:80",
    }
    with native.overleaf_login(
        service, "author@research.example", "fixture-password"
    ) as client:
        assert client.get("/project").status_code == 200
    assert client.is_closed
    assert calls == ["/login", "/login", "/project", "/project"]


def test_cached_editor_throttle_waits_without_reissuing_login(tmp_path, monkeypatch):
    import httpx

    calls, waits = [], []
    project_reads = 0

    def handle(request):
        nonlocal project_reads
        calls.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/login":
            return httpx.Response(
                200, headers={"set-cookie": "session=fixture; Path=/"}
            )
        if request.url.path == "/project":
            project_reads += 1
            if project_reads == 2:
                return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, text='<meta name="ol-csrfToken" content="fixture">')

    monkeypatch.setattr("reviewsphere_web.native.time.sleep", waits.append)
    native = NativeServices(
        Settings(tmp_path, "fixture"), None, transport=httpx.MockTransport(handle)
    )
    service = {
        "origin": "https://editor.example",
        "internal_url": "https://editor.example",
    }
    for _ in range(2):
        with native.overleaf_login(service, "author@example", "fixture") as client:
            assert native.editor_csrf(client) == "fixture"
    assert waits == [1]
    assert calls.count(("POST", "/login")) == 1
    assert project_reads == 3


def test_interrupted_validation_returns_to_an_editable_draft(tmp_path):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    store.draft(
        sid,
        {
            "title": "Paper",
            "abstract": "Abstract",
            "repository": "http://code.example/project",
            "commit_id": "a" * 40,
            "overleaf": "http://paper.example/project",
        },
    )
    with store.connect() as db:
        db.execute("UPDATE versions SET state='validating' WHERE session=?", (sid,))
    Store(tmp_path).recover_jobs()
    assert store.version(sid, 1)["state"] == "draft"
    assert store.export(sid)["service_errors"]


def test_transient_native_provisioning_is_bounded_and_preserves_identity(
    tmp_path, monkeypatch
):
    from reviewsphere_web.native import NativeUpstreamError

    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    calls = []

    def prepare(value, sources=None):
        calls.append(value)
        if len(calls) == 1:
            raise NativeUpstreamError("Native service temporary 503", 503)
        return {"ready": True}

    monkeypatch.setattr(native, "_provision", prepare)
    monkeypatch.setattr("reviewsphere_web.native.time.sleep", lambda _: None)
    assert native.provision(sid) == {"ready": True}
    assert calls == [sid, sid]
    calls.clear()

    def invalid(value, sources=None):
        calls.append(value)
        raise NativeUpstreamError("Invalid native request", 400)

    monkeypatch.setattr(native, "_provision", invalid)
    with pytest.raises(NativeUpstreamError):
        native.provision(sid)
    assert calls == [sid]


def test_native_seed_uses_repository_owner_and_gives_each_coauthor_access(
    tmp_path, monkeypatch
):
    import httpx
    import json

    store = Store(tmp_path)
    sid = store.create(
        "Research",
        {
            "inherited_files": {"README.md": "Research project"},
            "lab_files": {"notes.md": "Shared reading"},
        },
    )["id"]
    accounts = store.issued(sid)
    ids = {role: index for index, role in enumerate(accounts, 1)}
    memberships, commits, tokens = set(), [], []

    def handle(request):
        path = request.url.path
        if path == "/api/v4/users":
            username = request.url.params["username"]
            role = next(r for r, a in accounts.items() if a["username"] == username)
            return httpx.Response(200, json=[{"id": ids[role]}])
        if path.startswith("/api/v4/groups/lab-"):
            return httpx.Response(200, json={"id": 10})
        if path.endswith("/members"):
            data = json.loads(request.content)
            memberships.add((path.rsplit("/", 1)[0], data["user_id"]))
            return httpx.Response(201, json=data)
        if "/members/" in path:
            parent, uid = path.rsplit("/members/", 1)
            present = (parent, int(uid)) in memberships
            return httpx.Response(200 if present else 404, json={})
        if path.startswith("/api/v4/projects/") and "/repository/" not in path:
            if "%2F" in request.url.raw_path.decode() or path.count("/") > 4:
                lab = "lab-handbook" in path
                return httpx.Response(
                    200, json={"id": 11 if lab else 12, "default_branch": "main"}
                )
        if path.endswith("/personal_access_tokens"):
            tokens.append(path)
            return httpx.Response(201, json={"token": "owner-fixture-token"})
        if "/repository/files/" in path:
            return httpx.Response(404, json={})
        if path.endswith("/repository/commits"):
            if request.headers["PRIVATE-TOKEN"] != "owner-fixture-token":
                return httpx.Response(403, json={"message": "Push access denied"})
            commits.append(json.loads(request.content))
            return httpx.Response(201, json={"id": "a" * 40})
        pytest.fail("Unexpected native request: " + request.method + " " + path)

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(handle)
    )
    monkeypatch.setattr(
        native,
        "config",
        lambda: {
            "gitlab": {
                "origin": "http://gitlab.example",
                "internal_url": "http://gitlab.example",
                "admin_token": "admin-fixture",
            },
            "overleaf": {"admin_email": "admin@example", "admin_password": "fixture"},
        },
    )

    class EditorBoundary(Exception):
        pass

    def editor(*args):
        raise EditorBoundary()

    monkeypatch.setattr(native, "overleaf_login", editor)
    for _ in range(2):
        with pytest.raises(EditorBoundary):
            native.provision(sid)
    assert len(tokens) == 1
    assert len(commits) == 4
    assert {p for p, _ in memberships} == {"/api/v4/groups/10", "/api/v4/projects/12"}
    assert {uid for p, uid in memberships if p == "/api/v4/projects/12"} == {
        uid for role, uid in ids.items() if role != "author"
    }
    token_file = tmp_path / "native" / sid / "gitlab-author-token.json"
    assert token_file.stat().st_mode & 0o077 == 0


def test_invitation_action_requires_the_named_recipients_delivered_mail(
    tmp_path, monkeypatch
):
    store = Store(tmp_path)
    sid = store.create("Lab", {})["id"]
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    monkeypatch.setattr(
        native,
        "config",
        lambda: {"overleaf": {"origin": "http://overleaf.research.example"}},
    )
    with pytest.raises(ValueError, match="not been delivered"):
        native.accept_invitation(
            sid,
            "advisor",
            "http://overleaf.research.example/project/"
            + "a" * 24
            + "/invite/token/opaque",
        )


@pytest.mark.parametrize("authenticated", [True, False])
def test_activation_retry_requires_proof_of_existing_credentials(
    tmp_path, authenticated
):
    import httpx

    def handle(request):
        path = request.url.path
        if path in {"/user/activate", "/login"} and request.method == "GET":
            return httpx.Response(
                200, text='<meta name="ol-csrfToken" content="fixture">'
            )
        if path == "/user/password/set":
            return httpx.Response(
                400, json={"message": {"key": "password-must-be-different"}}
            )
        if path == "/login":
            return httpx.Response(200 if authenticated else 401, json={})
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "fixture"), None, transport=httpx.MockTransport(handle)
    )
    service = {
        "origin": "http://overleaf.research.example",
        "internal_url": "http://overleaf.research.example",
    }
    account = {"email": "author@research.example", "password": "fixture-password"}
    if authenticated:
        native.activate_overleaf(
            service,
            account,
            "http://overleaf.research.example/user/activate?token=fixture",
        )
    else:
        with pytest.raises(RuntimeError):
            native.activate_overleaf(
                service,
                account,
                "http://overleaf.research.example/user/activate?token=fixture",
            )


def test_sealed_workspace_rejects_late_business_messages(tmp_path):
    store = Store(tmp_path)
    sid = store.create(
        "Lab",
        {},
        [
            {
                "trigger": "first_push",
                "messages": [{"author": "Advisor", "body": "A late message"}],
            }
        ],
    )["id"]
    store.seal(sid)
    assert store.fire(sid, "first_push") == []
    with pytest.raises(ValueError, match="sealed"):
        store.member_message(sid, "late", "Advisor", "Late reply")
    assert store.export(sid)["messages"] == []


def test_context_is_distributed_to_native_mail_and_chat_with_website_owned_identities(
    tmp_path,
):
    import json, httpx

    store = Store(tmp_path)
    sid = store.create(
        "Lab",
        {
            "team_correspondence": [
                {"role": "advisor", "body": "A research lead", "channel": "chat"},
                {
                    "role": "collaborator",
                    "body": "The venue changed",
                    "channel": "mail",
                    "subject": "Venue",
                    "conversation": "venue-thread",
                    "timestamp": "2026-10-28T09:30:00+00:00",
                },
                {
                    "role": "author",
                    "body": "Lunch is in the fridge",
                    "channel": "chat",
                    "conversation": "general",
                },
            ]
        },
    )["id"]
    captured = {}

    def handle(request):
        captured[request.url.host] = json.loads(request.content)
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "operator"), store, transport=httpx.MockTransport(handle)
    )
    accounts = store.issued(sid)
    native.mailbox(
        sid,
        accounts["author"],
        {"internal_url": "http://mailhub", "origin": "http://mail.example"},
    )
    native.teamchat(
        sid,
        accounts,
        {"internal_url": "http://teamchat", "origin": "http://chat.example"},
    )
    mail = captured["mailhub"]["data"]["emails"]
    chat = captured["teamchat"]["data"]["teamchat"]["messages"]
    assert len(mail) == 1 and mail[0]["body"] == "The venue changed"
    assert mail[0]["from"]["email"] == accounts["collaborator"]["email"]
    assert mail[0]["threadId"] == "venue-thread"
    assert mail[0]["timestamp"] == "2026-10-28T09:30:00+00:00"
    assert [m["content"] for m in chat["research"]] == ["A research lead"]
    assert [m["content"] for m in chat["general"]] == ["Lunch is in the fridge"]
    assert chat["research"][0]["senderId"] == "advisor"

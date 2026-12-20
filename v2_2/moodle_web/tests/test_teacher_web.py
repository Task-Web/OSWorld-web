import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest
from moodle_web.config import Bindings
from moodle_web.moodle import configure, install_source

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "name",
    [
        "TEACHER_TASK_ROOT",
        "TEACHER_MATERIAL_ROOT",
        "TEACHER_STATE_ROOT",
        "TEACHER_CLOCK_MODULE",
    ],
)
def test_explicit_bindings_required(monkeypatch, tmp_path, name):
    for key in ["TEACHER_TASK_ROOT", "TEACHER_MATERIAL_ROOT", "TEACHER_STATE_ROOT"]:
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("TEACHER_CLOCK_MODULE", "example.clock")
    monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError):
        Bindings.from_env()


def test_moodle_rejects_unpinned_archive_before_extracting(tmp_path):
    archive = tmp_path / "bad.tar.gz"
    archive.write_bytes(b"not official Moodle")
    with pytest.raises(ValueError):
        install_source(archive, tmp_path / "program")
    assert not (tmp_path / "program").exists()


def test_moodle_config_contains_no_secret_value_and_preserves_existing(tmp_path):
    program = tmp_path / "program"
    program.mkdir()
    key = tmp_path / "db.key"
    key.write_text("fixture-database-password")
    path = configure(
        program,
        data_root=tmp_path / "data",
        wwwroot="http://teacher.example.test:18428",
        db_host="database",
        db_port=5432,
        db_name="course",
        db_user="teacher",
        password_file=key,
    )
    text = path.read_text()
    assert "fixture-database-password" not in text
    assert "noemailever=false" in text and "westbridge_browserguard_enforce" in text
    assert "smtphosts='127.0.0.1:18613'" in text
    assert "$CFG->noreplyaddress='noreply@westbridge.example';" in text
    assert "$CFG->reverseproxy=true;" in text
    with pytest.raises(FileExistsError):
        configure(
            program,
            data_root=tmp_path / "data",
            wwwroot="http://teacher.example.test",
            db_host="database",
            db_port=5432,
            db_name="course",
            db_user="teacher",
            password_file=key,
        )


@pytest.mark.parametrize("site", ["mailhub", "slack"])
def test_actual_current_shared_app_with_teacher_native_extension(site, tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).with_name("website_probe.py")),
            site,
            str(ROOT),
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1])["passed"] is True


@pytest.mark.parametrize(
    "invalid", ["schema", "relative", "missing_directory", "missing_runtime"]
)
def test_mail_native_bootstrap_rejects_invalid_current_runtime(tmp_path, invalid):
    for name in ["task/integration", "materials", "state", "current/runtime"]:
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "current/runtime/__init__.py").touch()
    clock = tmp_path / "clock.py"
    clock.write_text("class AttemptClock: pass\n")
    config = {"schema": "task2086.runtime.v2", "code_root": str(tmp_path / "current")}
    expected = "Task code root must be an existing absolute runtime package"
    if invalid == "schema":
        config["schema"] = "old.runtime"
        expected = "Unsupported task runtime configuration"
    elif invalid == "relative":
        config["code_root"] = "current"
    elif invalid == "missing_directory":
        config["code_root"] = str(tmp_path / "absent")
    else:
        config["code_root"] = str(tmp_path / "task")
    config_path = tmp_path / "runtime.json"
    config_path.write_text(json.dumps(config))
    env = {
        **os.environ,
        "TEACHER_RUNTIME_CONFIG": str(config_path),
        "TEACHER_TASK_ROOT": str(tmp_path / "task"),
        "TEACHER_MATERIAL_ROOT": str(tmp_path / "materials"),
        "TEACHER_STATE_ROOT": str(tmp_path / "state"),
        "TEACHER_CLOCK_MODULE": str(clock),
    }
    script = (
        "import sys;sys.path[:0]="
        + repr([str(ROOT), str(ROOT / "mailhub_campus_web/backend")])
        + ";import mailhub_campus_web.teacher.runtime"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert expected in result.stderr, result.stdout + "\n" + result.stderr


def test_moodle_guard_plain_http_keeps_origin_and_metadata_boundaries():
    import shutil

    php = os.environ.get("TEACHER_TEST_PHP") or shutil.which("php")
    if not php:
        pytest.skip("PHP CLI is unavailable")
    origin = "http://192.0.2.40:18428"
    base = {
        "REQUEST_METHOD": "GET",
        "REQUEST_URI": "/my/",
        "HTTP_COOKIE": "synthetic=only",
    }
    cases = []

    def add(changes, allowed, configured=origin):
        cases.append(
            {"server": {**base, **changes}, "origin": configured, "allowed": allowed}
        )

    # The old first-login health exception must not hide failures on later reads.
    for path in ("/", "/my/", "/mod/page/view.php?id=105", "/login/index.php"):
        for method in ("GET", "HEAD"):
            add({"REQUEST_URI": path, "REQUEST_METHOD": method}, True)
    add({"REQUEST_URI": "/login/index.php", "HTTP_COOKIE": ""}, True)
    write = {"REQUEST_METHOD": "POST", "REQUEST_URI": "/mod/forum/post.php?ajax=1"}
    add({**write, "HTTP_ORIGIN": origin}, True)
    add({**write, "HTTP_REFERER": origin + "/course/view.php?id=7"}, True)
    add(write, False)
    add({**write, "HTTP_ORIGIN": "http://another.example"}, False)
    add({**write, "HTTP_ORIGIN": "null"}, False)
    add(
        {**write, "HTTP_ORIGIN": origin, "HTTP_REFERER": "http://another.example/path"},
        False,
    )
    for field, value in (
        ("HTTP_SEC_FETCH_SITE", "same-origin"),
        ("HTTP_SEC_FETCH_MODE", "navigate"),
        ("HTTP_SEC_FETCH_DEST", "document"),
        ("HTTP_SEC_FETCH_USER", "?1"),
    ):
        add({field: value}, False)
    add({}, False, "https://192.0.2.40:18428")
    metadata = {
        "HTTP_SEC_FETCH_SITE": "same-origin",
        "HTTP_SEC_FETCH_MODE": "navigate",
        "HTTP_SEC_FETCH_DEST": "document",
        "HTTP_SEC_FETCH_USER": "?1",
    }
    add({**write, **metadata, "HTTP_ORIGIN": origin}, True)
    add({**write, **metadata, "HTTP_ORIGIN": origin, "HTTP_SEC_FETCH_USER": ""}, False)
    add(
        {
            **write,
            **metadata,
            "HTTP_ORIGIN": origin,
            "HTTP_SEC_FETCH_SITE": "cross-site",
        },
        False,
    )
    add(
        {**write, **metadata, "HTTP_ORIGIN": origin, "HTTP_SEC_FETCH_MODE": "cors"},
        False,
    )
    add({"REQUEST_METHOD": "TRACE"}, False)
    script = (
        "require $argv[1];"
        "$rows=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);"
        "$out=[];foreach($rows as $row){"
        "$out[]=westbridge_browserguard_decide($row['server'],$row['origin']);}"
        "echo json_encode($out,JSON_THROW_ON_ERROR);"
    )
    result = subprocess.run(
        [
            php,
            "-r",
            script,
            str(ROOT / "moodle_web/moodle/request_gate.php"),
        ],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    decisions = json.loads(result.stdout)
    assert len(decisions) == len(cases)
    for case, decision in zip(cases, decisions):
        assert decision["allow"] is case["allowed"], (case, decision)


@pytest.mark.parametrize(
    "case",
    [
        "unchanged",
        "grade",
        "feedback",
        "wrong-native-student",
        "wrong-assignment",
        "missing-current",
        "missing-initial",
        "malformed-initial",
        "foreign-initial-student",
    ],
)
def test_noah_context_uses_native_initial_snapshot_without_retired_private_file(
    case, tmp_path
):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).with_name("website_probe.py")),
            "mailhub",
            str(ROOT),
            str(tmp_path),
            case,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1])["passed"] is True


@pytest.mark.parametrize(
    "case", ["valid", "wrong-schema", "relative-root", "missing-runtime"]
)
def test_isolated_mail_extension_loads_real_native_adapter(case, tmp_path):
    task = os.environ.get("TEACHER_WEB_TEST_TASK_ROOT")
    if not task:
        pytest.skip(
            "Set TEACHER_WEB_TEST_TASK_ROOT for the task-owned native integration test"
        )
    task = Path(task).resolve(strict=True)
    assert (task / "runtime/production/integration/moodle_adapter.py").is_file()
    for name in ["materials", "state", "empty-code"]:
        (tmp_path / name).mkdir()
    (tmp_path / "clock.py").write_text("class AttemptClock: pass\n")
    config = {"schema": "task2086.runtime.v2", "code_root": str(task)}
    if case == "wrong-schema":
        config["schema"] = "unsupported"
    if case == "relative-root":
        config["code_root"] = "relative/task"
    if case == "missing-runtime":
        config["code_root"] = str(tmp_path / "empty-code")
    path = tmp_path / "runtime.json"
    path.write_text(json.dumps(config))
    env = {
        **os.environ,
        "TEACHER_TASK_ROOT": str(task / "runtime/production"),
        "TEACHER_MATERIAL_ROOT": str(tmp_path / "materials"),
        "TEACHER_STATE_ROOT": str(tmp_path / "state"),
        "TEACHER_CLOCK_MODULE": str(tmp_path / "clock.py"),
        "TEACHER_RUNTIME_CONFIG": str(path),
    }
    code = f"import sys;sys.path[:0]={[str(ROOT),str(ROOT/'mailhub_campus_web/backend')]!r};from mailhub_campus_web.teacher import runtime as mail_extension;from runtime.production.integration import moodle_adapter;assert moodle_adapter.__file__=={str(task/'runtime/production/integration/moodle_adapter.py')!r}"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if case == "valid":
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0
        assert (
            "Unsupported task runtime configuration"
            if case == "wrong-schema"
            else "Task code root must be an existing absolute runtime package"
        ) in result.stderr


# Native Moodle SMTP delivery uses the existing private MailHub store.
import base64
from datetime import datetime, timezone
from email.message import EmailMessage
import smtplib
import sqlite3
from types import SimpleNamespace

sys.path.insert(0, str(ROOT / "mailhub_campus_web/backend"))
from app.state_store import StateStore
from mailhub_campus_web.teacher.app import MailboxDatabase
from moodle_web import smtp


def _native_smtp_case(tmp_path, monkeypatch):
    person = {
        "name": "Synthetic Student",
        "username": "s2999001",
        "registered_email": "s2999001@westbridge.example",
    }
    monkeypatch.setattr(
        smtp,
        "native_accounts",
        lambda: {
            person["username"]: {
                "firstname": "Synthetic",
                "lastname": "Student",
                "email": person["registered_email"],
                "suspended": False,
                "confirmed": True,
            }
        },
    )
    clock = SimpleNamespace(
        status=lambda attempt: {"status": "running", "effective_ns": 5000000000}
    )
    with sqlite3.connect(tmp_path / "state.sqlite3") as db:
        db.execute("CREATE TABLE states(identity TEXT PRIMARY KEY,state TEXT NOT NULL)")
    database = MailboxDatabase(tmp_path)
    store = StateStore(database=database)
    ext = SimpleNamespace(
        attempt="synthetic-smtp-test",
        identity="teacher-test",
        config={"teacher": "e.hart@westbridge.example"},
        clock=clock,
        context=SimpleNamespace(store=store),
        now=lambda data: datetime(2026, 10, 26, 8, tzinfo=timezone.utc),
    )
    return ext, person, lambda rel: tmp_path / rel, database


def _native_smtp_message(person):
    m = EmailMessage()
    m["From"] = "Westbridge learning <noreply@westbridge.example>"
    m["To"] = person["registered_email"]
    m["Subject"] = "New user account"
    m["Message-ID"] = "<synthetic-smtp@westbridge.example>"
    m.set_content(
        "username: "
        + person["username"]
        + "\npassword: Synthetic-only-test-secret\nPlease change your password on login.\n.A line after a dot\n"
    )
    return m.as_bytes(policy=__import__("email").policy.SMTP)


def test_real_smtp_private_commit_durable_and_idempotent(tmp_path, monkeypatch):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    raw = _native_smtp_message(person)

    def command(request):
        if request["op"] == "native_smtp_recipient":
            smtp.recipient(ext, request["address"])
            return {"ok": True}
        return asyncio.run(smtp.deliver(ext, request))

    async def scenario():
        await ext.context.store.get_state(ext.identity)
        server = await asyncio.start_server(
            smtp.SMTPServer(command).handle,
            "127.0.0.1",
            0,
            limit=smtp.MAX_MESSAGE + 1024,
        )
        port = server.sockets[0].getsockname()[1]

        def send():
            with smtplib.SMTP("127.0.0.1", port, timeout=10) as client:
                client.sendmail(
                    "noreply@westbridge.example", [person["registered_email"]], raw
                )

        try:
            await asyncio.to_thread(send)
            await asyncio.to_thread(send)
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(scenario())
    restored = StateStore(database=database)
    teacher = asyncio.run(restored.get_state(ext.identity))
    index = teacher.data["_v9_system_deliveries"]
    assert len(index) == 1
    assert "Synthetic-only-test-secret" not in teacher.model_dump_json()
    assert not teacher.data.get("sent_log")
    key, item = next(iter(index.items()))
    student = asyncio.run(restored.get_state(item["mailbox_identity"]))
    assert (
        item["mailbox_identity"]
        == "support-"
        + hashlib.sha256(person["registered_email"].encode()).hexdigest()[:32]
    )
    assert (
        len([m for m in student.data["emails"] if m["id"].startswith("moodle-smtp-")])
        == 1
    )
    email = student.data["emails"][0]
    receipt = student.data["_v9_delivery_receipts"][key]
    assert email["to"] == [
        {"name": person["name"], "email": person["registered_email"]}
    ]
    assert email["cc"] == email["bcc"] == []
    assert (
        "Synthetic-only-test-secret" in email["body"] and "\n.A line" in email["body"]
    )
    assert receipt["canonical_mail"] == email
    assert (
        receipt["committed"]
        and receipt["native_committed"]
        and receipt["native_checkpoint_completed"]
    )
    assert receipt["smtp"]["message_id"] == "<synthetic-smtp@westbridge.example>"
    assert base64.b64decode(receipt["smtp"]["message_base64"]) == raw
    assert receipt["native_monotonic_ns"] > 0 and receipt["native_boot_id"]


@pytest.mark.parametrize(
    "change", ["unknown", "teacher", "cc", "different_to", "paused", "multiple"]
)
def test_native_smtp_rejects_bad_audience_or_inactive(tmp_path, monkeypatch, change):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    raw = _native_smtp_message(person)
    request = {
        "sender": "noreply@westbridge.example",
        "recipients": [person["registered_email"]],
        "message_base64": base64.b64encode(raw).decode(),
    }
    if change in {"unknown", "teacher"}:
        request["recipients"] = [
            (
                "stranger@westbridge.example"
                if change == "unknown"
                else "e.hart@westbridge.example"
            )
        ]
    if change == "cc":
        request["message_base64"] = base64.b64encode(
            raw.replace(b"Subject:", b"Cc: e.hart@westbridge.example\r\nSubject:")
        ).decode()
    if change == "different_to":
        request["message_base64"] = base64.b64encode(
            raw.replace(
                person["registered_email"].encode(), b"stranger@westbridge.example"
            )
        ).decode()
    if change == "paused":
        ext.clock.status = lambda attempt: {"status": "paused"}
    if change == "multiple":
        request["recipients"] *= 2
    with pytest.raises(ValueError):
        asyncio.run(smtp.deliver(ext, request))
    assert database.read_all() == []


def test_smtp_bind_cannot_be_public():
    with pytest.raises(ValueError):
        asyncio.run(smtp.serve("0.0.0.0", 0))


def test_delivery_retries_after_student_commit_before_index(tmp_path, monkeypatch):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    raw = _native_smtp_message(person)
    request = {
        "sender": "noreply@westbridge.example",
        "recipients": [person["registered_email"]],
        "message_base64": base64.b64encode(raw).decode(),
    }
    original = ext.context.store.update_state
    failed = [False]

    async def update(identity, updater, **kwargs):
        if identity == ext.identity and not failed[0]:
            failed[0] = True
            raise OSError("Synthetic index interruption")
        return await original(identity, updater, **kwargs)

    ext.context.store.update_state = update

    async def scenario():
        await ext.context.store.get_state(ext.identity)
        with pytest.raises(OSError):
            await smtp.deliver(ext, request)
        await smtp.deliver(ext, request)
        teacher = await ext.context.store.get_state(ext.identity)
        index = teacher.data["_v9_system_deliveries"]
        assert len(index) == 1
        student = await ext.context.store.get_state(
            next(iter(index.values()))["mailbox_identity"]
        )
        assert (
            len(
                [
                    m
                    for m in student.data["emails"]
                    if m["id"].startswith("moodle-smtp-")
                ]
            )
            == len(student.data["_v9_delivery_receipts"])
            == 1
        )

    asyncio.run(scenario())


def test_real_smtp_across_courses_and_teacher_uses_native_private_identity(
    tmp_path, monkeypatch
):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    people = [
        {
            "name": "Physics Student",
            "username": "s201test",
            "registered_email": "phys201@westbridge.example",
        },
        {
            "name": "Logic Student",
            "username": "s204test",
            "registered_email": "ee204@westbridge.example",
        },
        {
            "name": "Eleanor Hart",
            "username": "ehart",
            "registered_email": ext.config["teacher"],
        },
    ]
    monkeypatch.setattr(
        smtp,
        "native_accounts",
        lambda: {
            p["username"]: {
                "firstname": p["name"].split()[0],
                "lastname": p["name"].split()[-1],
                "email": p["registered_email"],
                "suspended": False,
                "confirmed": True,
            }
            for p in people
        },
    )

    def command(request):
        if request["op"] == "native_smtp_recipient":
            smtp.recipient(ext, request["address"])
            return {"ok": True}
        return asyncio.run(smtp.deliver(ext, request))

    async def scenario():
        await ext.context.store.get_state(ext.identity)
        server = await asyncio.start_server(
            smtp.SMTPServer(command).handle,
            "127.0.0.1",
            0,
            limit=smtp.MAX_MESSAGE + 1024,
        )
        port = server.sockets[0].getsockname()[1]

        def send():
            with smtplib.SMTP("127.0.0.1", port, timeout=10) as client:
                for p in people:
                    raw = _native_smtp_message(p).replace(
                        b"Synthetic-only-test-secret",
                        ("test-only-" + p["username"]).encode(),
                    )
                    client.sendmail(
                        "noreply@westbridge.example", [p["registered_email"]], raw
                    )

        try:
            await asyncio.to_thread(send)
        finally:
            server.close()
            await server.wait_closed()
        teacher = await ext.context.store.get_state(ext.identity)
        assert len(teacher.data["_v9_system_deliveries"]) == 2
        assert all(
            x["mailbox_identity"] != ext.identity
            for x in teacher.data["_v9_system_deliveries"].values()
        )
        assert len(teacher.data["_v9_delivery_receipts"]) == 1
        native = [
            m for m in teacher.data["emails"] if m["id"].startswith("moodle-smtp-")
        ]
        assert len(native) == 1 and "test-only-ehart" in native[0]["body"]
        assert "test-only-s201test" not in teacher.model_dump_json()
        assert "test-only-s204test" not in teacher.model_dump_json()
        for p in people[:2]:
            identity = (
                "support-"
                + hashlib.sha256(p["registered_email"].encode()).hexdigest()[:32]
            )
            student = await ext.context.store.get_state(identity)
            assert len(student.data["_v9_delivery_receipts"]) == 1
            assert "test-only-" + p["username"] in student.data["emails"][0]["body"]
            assert "test-only-ehart" not in student.model_dump_json()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "state",
    [
        None,
        {"suspended": True, "confirmed": True},
        {"suspended": False, "confirmed": False},
    ],
)
def test_real_smtp_rejects_inactive_native_registered_recipient(
    tmp_path, monkeypatch, state
):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    monkeypatch.setattr(
        smtp,
        "native_accounts",
        lambda: (
            {
                person["username"]: {
                    "firstname": "Synthetic",
                    "lastname": "Student",
                    "email": person["registered_email"],
                    **state,
                }
            }
            if state is not None
            else {}
        ),
    )

    def command(request):
        smtp.recipient(ext, request["address"])
        return {"ok": True}

    async def scenario():
        server = await asyncio.start_server(
            smtp.SMTPServer(command).handle, "127.0.0.1", 0
        )
        port = server.sockets[0].getsockname()[1]

        def send():
            with smtplib.SMTP("127.0.0.1", port, timeout=10) as client:
                with pytest.raises(smtplib.SMTPRecipientsRefused):
                    client.sendmail(
                        "noreply@westbridge.example",
                        [person["registered_email"]],
                        _native_smtp_message(person),
                    )

        try:
            await asyncio.to_thread(send)
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(scenario())
    assert database.read_all() == []


def test_student_notification_cannot_be_redirected_to_teacher_inbox(
    tmp_path, monkeypatch
):
    ext, person, material, database = _native_smtp_case(tmp_path, monkeypatch)
    monkeypatch.setattr(
        smtp,
        "native_accounts",
        lambda: {
            "ehart": {
                "firstname": "Eleanor",
                "lastname": "Hart",
                "email": ext.config["teacher"],
                "suspended": False,
                "confirmed": True,
            }
        },
    )
    request = {
        "sender": "noreply@westbridge.example",
        "recipients": [ext.config["teacher"]],
        "message_base64": base64.b64encode(_native_smtp_message(person)).decode(),
    }
    with pytest.raises(ValueError):
        asyncio.run(smtp.deliver(ext, request))
    assert database.read_all() == []


import threading
import socket
import time
import moodle_web.cron as cron


def native_cron_wait_until(predicate):
    deadline = time.monotonic() + 5
    while not predicate():
        assert (
            time.monotonic() < deadline
        ), "Timed out waiting for synthetic native lifecycle"
        time.sleep(0.02)


@pytest.fixture
def native_cron_smtp_socket():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(0.1)
    end = threading.Event()

    def accept():
        while not end.is_set():
            try:
                conn, _ = listener.accept()
                conn.close()
            except TimeoutError:
                pass

    thread = threading.Thread(target=accept)
    thread.start()
    yield listener.getsockname()[1]
    end.set()
    thread.join()
    listener.close()


@pytest.fixture
def native_cron_script(tmp_path):
    program = tmp_path / "moodle"
    (program / "admin/cli").mkdir(parents=True)
    script = program / "admin/cli/cron.php"
    script.write_text(
        'import os\nfrom pathlib import Path\np=Path(os.environ["SYNTHETIC_CRON_MARKER"])\np.write_text(p.read_text()+"official\\n" if p.exists() else "official\\n")\n'
    )
    return program, script, tmp_path / "marker"


@pytest.mark.parametrize("active", [False, True])
def test_only_admitted_native_cron_runs(
    tmp_path, monkeypatch, native_cron_smtp_socket, native_cron_script, active
):
    program, script, marker = native_cron_script
    monkeypatch.setenv("SYNTHETIC_CRON_MARKER", str(marker))
    stop = threading.Event()
    errors = []

    def go():
        try:
            cron.run(
                sys.executable,
                program,
                lambda: active,
                smtp_port=native_cron_smtp_socket,
                interval=0.2,
                stop=stop,
            )
        except Exception as ex:
            errors.append(ex)

    thread = threading.Thread(target=go)
    thread.start()
    if active:
        native_cron_wait_until(
            lambda: marker.exists() and len(marker.read_text().splitlines()) >= 2
        )
    else:
        time.sleep(0.35)
    stop.set()
    thread.join(7)
    assert not thread.is_alive() and not errors
    assert marker.exists() is active
    if active:
        assert len(marker.read_text().splitlines()) >= 2


def test_pause_stops_inflight_child_and_resume_uses_same_script(
    monkeypatch, native_cron_smtp_socket, native_cron_script
):
    program, script, marker = native_cron_script
    script.write_text(script.read_text() + "import time\ntime.sleep(20)\n")
    monkeypatch.setenv("SYNTHETIC_CRON_MARKER", str(marker))
    active = threading.Event()
    active.set()
    stop = threading.Event()
    children = []
    original = cron.subprocess.Popen

    def start(argv, **kw):
        assert argv == [
            str(Path(sys.executable).resolve()),
            str(script),
            "--keep-alive=0",
        ]
        p = original(argv, **kw)
        children.append(p)
        return p

    monkeypatch.setattr(cron.subprocess, "Popen", start)
    thread = threading.Thread(
        target=cron.run,
        args=(sys.executable, program, active.is_set),
        kwargs={"smtp_port": native_cron_smtp_socket, "stop": stop},
    )
    thread.start()
    native_cron_wait_until(lambda: children and marker.exists())
    active.clear()
    native_cron_wait_until(lambda: children[0].poll() is not None)
    assert children and children[0].poll() is not None
    n = len(children)
    time.sleep(0.3)
    assert len(children) == n
    active.set()
    native_cron_wait_until(lambda: len(children) == n + 1)
    stop.set()
    thread.join(7)
    assert (
        not thread.is_alive()
        and len(children) == n + 1
        and all(p.poll() is not None for p in children)
    )


def test_official_cron_failure_is_visible_not_false_success(
    native_cron_smtp_socket, native_cron_script
):
    program, script, _ = native_cron_script
    script.write_text("raise SystemExit(7)\n")
    with pytest.raises(RuntimeError, match="cron failed"):
        cron.run(
            sys.executable, program, lambda: True, smtp_port=native_cron_smtp_socket
        )


def test_native_task_longer_than_120_seconds_uses_official_time_limits(
    monkeypatch, native_cron_smtp_socket, native_cron_script
):
    from types import SimpleNamespace

    program, script, marker = native_cron_script
    script.write_text(script.read_text() + "import time\ntime.sleep(20)\n")
    monkeypatch.setenv("SYNTHETIC_CRON_MARKER", str(marker))
    observed = {"clock": 0, "polls": 0}
    stop = threading.Event()
    errors = []
    monkeypatch.setattr(
        cron, "time", SimpleNamespace(monotonic=lambda: observed["clock"])
    )

    def admitted():
        observed["polls"] += 1
        return True

    def go():
        try:
            cron.run(
                sys.executable,
                program,
                admitted,
                smtp_port=native_cron_smtp_socket,
                stop=stop,
            )
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=go)
    thread.start()
    try:
        native_cron_wait_until(marker.exists)
        polls = observed["polls"]
        observed["clock"] = 121
        native_cron_wait_until(lambda: observed["polls"] >= polls + 2 or errors)
        assert thread.is_alive() and not errors
    finally:
        stop.set()
        thread.join(7)
    assert not thread.is_alive() and not errors


@pytest.mark.parametrize("port", [0, 65536, True, "18613"])
def test_config_rejects_invalid_smtp_port(tmp_path, port):
    program = tmp_path / "program"
    program.mkdir()
    key = tmp_path / "key"
    key.write_text("synthetic")
    with pytest.raises(ValueError, match="SMTP"):
        configure(
            program,
            data_root=tmp_path / "data",
            wwwroot="http://moodle.test",
            db_host="/tmp/private",
            db_port=5432,
            db_name="test",
            db_user="test",
            password_file=key,
            smtp_port=port,
        )
    assert not (program / "config.php").exists()


def test_native_config_has_only_loopback_smtp_and_no_external_sendmail(tmp_path):
    program = tmp_path / "program"
    program.mkdir()
    key = tmp_path / "key"
    key.write_text("synthetic")
    config = configure(
        program,
        data_root=tmp_path / "data",
        wwwroot="http://moodle.test",
        db_host="/tmp/private",
        db_port=5432,
        db_name="test",
        db_user="test",
        password_file=key,
        smtp_port=29831,
    ).read_text()
    assert "$CFG->noemailever=false" in config
    assert "$CFG->noreplyaddress='noreply@westbridge.example'" in config
    assert "$CFG->smtphosts='127.0.0.1:29831'" in config
    assert "$CFG->smtpsecure=''; $CFG->smtpuser=''; $CFG->smtppass='';" in config
    assert "westbridge_browserguard_enforce" in config

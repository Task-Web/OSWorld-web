"""Deterministic synthetic native API probe; no provider, cloud or live state."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

site, root, work = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
noah_case = sys.argv[4] if len(sys.argv) > 4 else None
sys.path.insert(0, str(root))
path = os.environ.get("PATH", "/usr/bin:/bin")
os.environ.clear()
os.environ["PATH"] = path
for name in [
    "task/integration",
    "current/runtime/production/integration",
    "materials/operator_private",
    "state",
    "frontend",
]:
    (work / name).mkdir(parents=True, exist_ok=True)
for name in ["runtime", "runtime/production", "runtime/production/integration"]:
    (work / "current" / name / "__init__.py").touch()
(work / "runtime.json").write_text(
    json.dumps({"schema": "task2086.runtime.v2", "code_root": str(work / "current")})
)
os.environ["TEACHER_RUNTIME_CONFIG"] = str(work / "runtime.json")
(work / "frontend/index.html").write_text("<!doctype html><title>Teacher test</title>")
(work / "clock.py").write_text(
    "class AttemptClock:\n def __init__(self,path):pass\n def status(self,attempt):return {'status':'running','effective_ns':1000000000}\n def at_native_event(self,attempt,ns,boot):return {'admitted':True,'effective_ns':1000000000,'status':'running'}\n"
)
(work / "state/effective-time.sqlite3").touch()
(work / "key").write_text("synthetic-controller-key")
os.environ.update(
    TEACHER_TASK_ROOT=str(work / "task"),
    TEACHER_MATERIAL_ROOT=str(work / "materials"),
    TEACHER_STATE_ROOT=str(work / "state"),
    TEACHER_CLOCK_MODULE=str(work / "clock.py"),
    TEACHER_CONTROLLER_KEY_FILE=str(work / "key"),
    TEACHER_ATTEMPT_ID="synthetic-attempt",
    TEACHER_MAILHUB_FRONTEND=str(work / "frontend"),
    TEACHER_SLACK_FRONTEND=str(work / "frontend"),
    API_PREFIX="/api",
    PYTHONDONTWRITEBYTECODE="1",
)
from fastapi.testclient import TestClient

if site == "mailhub":
    (work / "task/integration/topic_routing.py").write_text(
        "def message_scope(*a,**kw):return 'opening'\ndef preserve_journalled_event(v):return v\n"
    )
    (work / "task/integration/moodle_adapter.py").write_text(
        "raise RuntimeError('Stale profile adapter must not be imported')\n"
    )
    adapter = work / "current/runtime/production/integration/moodle_adapter.py"
    adapter.write_text(
        "import json\nfrom pathlib import Path\n"
        + f'def runtime_config():return {{"initial_moodle":{str(work/"state/initial/moodle.json")!r}}}\n'
        + "def native_cli(request):\n"
        + ' if request == {"op":"course_snapshot"}: return {"course_snapshot":{"native_committed":True,"source_file":__file__}}\n'
        + ' assert request == {"op":"learner_record_snapshot"}\n'
        + f' return {{"learner_record_snapshot":json.loads(Path({str(work/"native-noah.json")!r}).read_text())}}\n'
    )
    (work / "materials/operator_private/knowledge_ownership.json").write_text(
        json.dumps(
            {
                "roles": {
                    "samira": {"email": "office@example.test"},
                    "noah": {
                        "email": "student@example.test",
                        "username": "synthetic-noah",
                    },
                }
            }
        )
    )
    config = {
        "identity": "teacher-test",
        "teacher": "teacher@example.test",
        "attempt_id": "synthetic-attempt",
        "attempt_ledger": str(work / "state/effective-time.sqlite3"),
    }
    (work / "mail-config.json").write_text(json.dumps(config))
    os.environ["TEACHER_MAILHUB_CONFIG"] = str(work / "mail-config.json")
    state = work / "state/mailhub"
    state.mkdir()
    body = {
        "data": {
            "user": {
                "username": "Teacher",
                "name": "Teacher",
                "email": "teacher@example.test",
                "avatar": "",
            },
            "labels": [],
            "emails": [],
            "drafts": [],
            "sent_log": [],
        },
        "note": "Synthetic test",
    }
    with sqlite3.connect(state / "state.sqlite3") as db:
        db.execute("CREATE TABLE states(identity TEXT PRIMARY KEY,state TEXT NOT NULL)")
        db.execute("INSERT INTO states VALUES(?,?)", ("teacher-test", json.dumps(body)))
    from mailhub_campus_web.teacher.app import create_app

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 200
        for route in [
            "/api/state",
            "/mcp",
            "/api/mail/sent-log",
            "/api/admin/v9/mail-adapter",
        ]:
            assert client.get(route).status_code == 403, route
        draft = client.post(
            "/api/mail/draft",
            json={
                "to": "office@example.testother@example.test",
                "body": "Still editing",
            },
        )
        assert draft.status_code == 200, draft.text
        before = client.get("/api/mail").json()
        invalid = client.post(
            "/api/mail/send",
            json={
                "to": "office@example.testother@example.test",
                "draft_id": draft.json()["draft_id"],
            },
        )
        assert invalid.status_code == 400, invalid.text
        assert client.get("/api/mail").json() == before
        removed = client.post(
            "/api/mail/delete", json={"email_ids": [draft.json()["draft_id"]]}
        )
        assert removed.status_code == 200, removed.text
        assert client.post("/api/mail/empty-trash").status_code == 200
        sent = client.post(
            "/api/mail/send",
            json={
                "to": "office@example.test",
                "subject": "Hello",
                "body": "A normal teacher message.",
                "attachments": [],
            },
        )
        assert sent.status_code == 200, sent.text
        auth = {"X-Admin-Token": "synthetic-controller-key"}
        events = client.post(
            "/api/admin/v9/mail-adapter", headers=auth, json={"op": "events"}
        )
        assert events.status_code == 200, events.text
        assert len(events.json()["events"]) == 1
        native = events.json()["events"][0]
        assert (
            native["committed_effective_ns"] == 1000000000
            and native["native_committed"] is True
        )
        context = client.post(
            "/api/admin/v9/mail-adapter",
            headers=auth,
            json={"op": "context", "role": "samira", "event": native},
        )
        assert context.status_code == 200, context.text
        assert context.json()["context"]["course_snapshot"]["source_file"] == str(
            adapter
        )
        with sqlite3.connect(state / "state.sqlite3") as db:
            committed = json.loads(db.execute("SELECT state FROM states").fetchone()[0])
        assert (
            committed["data"]["sent_log"][0]["native_commit_clock"]
            == native["native_clock"]
        )
        envelope = {
            "from": {"name": "Office", "email": "office@example.test"},
            "subject": "Re: Hello",
            "body": "A normal local reply.",
            "threadId": native["thread_id"],
        }
        payload = {
            "op": "deliver",
            "idempotency_key": "delivery-test",
            "envelope": envelope,
        }
        first = client.post("/api/admin/v9/mail-adapter", headers=auth, json=payload)
        second = client.post("/api/admin/v9/mail-adapter", headers=auth, json=payload)
        assert first.status_code == second.status_code == 200, (first.text, second.text)
        assert first.json()["receipt"] == second.json()["receipt"]
        assert len(client.get("/api/mail").json()["mail"]["emails"]) == 2
        from app.state_store import StateStore
        from mailhub_campus_web.teacher.app import MailboxDatabase

        restarted = StateStore(database=MailboxDatabase(state))
        recovered = asyncio.run(restarted.get_state("teacher-test"))
        assert len(recovered.data["emails"]) == 2
        assert (
            recovered.data["_v9_delivery_receipts"]["delivery-test"]
            == first.json()["receipt"]
        )
        if noah_case:
            initial = work / "state/initial/moodle.json"
            initial.parent.mkdir()
            baseline = {"grade": 3, "feedback": "Original student-visible feedback"}
            initial.write_text(
                json.dumps(
                    {
                        "assignments": {
                            "PHYS201-PS04": {"grades": {"synthetic-noah": baseline}}
                        }
                    }
                )
            )
            snap = {
                "native_committed": True,
                "student_username": "synthetic-noah",
                "assignment": "PS04",
                **baseline,
            }
            if noah_case == "grade":
                snap["grade"] = 4
            if noah_case == "feedback":
                snap["feedback"] = "Revised student-visible feedback"
            if noah_case == "wrong-native-student":
                snap["student_username"] = "other-student"
            if noah_case == "wrong-assignment":
                snap["assignment"] = "PS05"
            if noah_case == "missing-current":
                snap = None
            if noah_case == "missing-initial":
                initial.unlink()
            if noah_case == "malformed-initial":
                initial.write_text("{}")
            if noah_case == "foreign-initial-student":
                initial.write_text(
                    json.dumps(
                        {
                            "assignments": {
                                "PHYS201-PS04": {"grades": {"other-student": baseline}}
                            }
                        }
                    )
                )
            (work / "native-noah.json").write_text(json.dumps(snap))
            assert not (
                work / "materials/operator_private/noah_initial_record.json"
            ).exists()
            sent = client.post(
                "/api/mail/send",
                json={
                    "to": "student@example.test",
                    "subject": "Your review",
                    "body": "The native record is available.",
                    "attachments": [],
                },
            )
            assert sent.status_code == 200, sent.text
            rows = client.post(
                "/api/admin/v9/mail-adapter", headers=auth, json={"op": "events"}
            ).json()["events"]
            current = rows[-1]
            reply = client.post(
                "/api/admin/v9/mail-adapter",
                headers=auth,
                json={"op": "context", "role": "noah", "event": current},
            )
            if noah_case in {"unchanged", "grade", "feedback"}:
                assert reply.status_code == 200, reply.text
                native = reply.json()["context"]["learner_record_snapshot"]
                assert native["student_username"] == "synthetic-noah"
                assert native["changed_after_initial"] is (noah_case != "unchanged")
                assert (
                    native["grade"] == snap["grade"]
                    and native["feedback"] == snap["feedback"]
                )
                assert native["snapshot_sha256"]
            else:
                assert reply.status_code == 500, reply.text
                assert "learner_record_snapshot" not in reply.text
    with sqlite3.connect(state / "state.sqlite3") as db:
        persisted = json.loads(db.execute("SELECT state FROM states").fetchone()[0])
        assert len(persisted["data"]["emails"]) == (3 if noah_case else 2)

else:
    seed = {
        "data": {
            "teamchat": {
                "currentUser": {"userId": "eleanor", "displayName": "Teacher"},
                "workspace": {"workspaceId": "course", "workspaceName": "Course"},
                "users": [
                    {"userId": "eleanor", "displayName": "Teacher"},
                    {"userId": "hannah", "displayName": "Colleague"},
                ],
                "channels": [
                    {
                        "channelId": "course",
                        "name": "Course",
                        "members": ["eleanor", "hannah"],
                        "isPrivate": False,
                        "isArchived": False,
                    }
                ],
                "messages": {"course": []},
                "threads": [],
                "dms": [],
                "notifications": [],
                "settings": {},
                "invitations": [],
                "callHistory": [],
            }
        },
        "note": "Synthetic test",
    }
    addresses = {
        "eleanor": "teacher@example.test",
        "hannah": "hannah@example.test",
        "owen": "owen@example.test",
        "samira": "office@example.test",
        "rachel": "registry@example.test",
        "priya": "p.shah@example.test",
    }
    seed["data"]["teamchat"]["users"] = [
        {"userId": actor, "displayName": actor.title(), "email": email}
        for actor, email in addresses.items()
    ]
    owned = {
        actor: {"actor_id": actor, "email": email}
        for actor, email in addresses.items()
        if actor not in {"eleanor", "priya"}
    }
    owned["integrity_lead"] = {
        "actor_id": "integrity_lead",
        "email": "integrity@example.test",
    }
    (work / "materials/operator_private/knowledge_ownership.json").write_text(
        json.dumps({"roles": owned})
    )
    adapter = work / "current/runtime/production/integration/moodle_adapter.py"
    adapter.write_text(
        'calls=[]\noverrides={}\ndef native_cli(request):\n calls.append(request)\n key=request["op"]\n return overrides.get(key,{key:{"native_committed":True,"source_file":__file__,"role":request.get("role")}})\n'
    )
    seedpath = work / "seed.json"
    seedpath.write_text(json.dumps(seed))
    os.environ["TEACHER_SLACK_SEED"] = str(seedpath)
    artifact = work / "materials/native-handout.txt"
    artifact.write_text("A colleague handout")
    (work / "materials/operator_private/slack_artifacts.json").write_text(
        json.dumps(
            {
                "artifacts": [
                    {
                        "id": "handout",
                        "actor_id": "hannah",
                        "source_path": str(artifact),
                        "filename": "handout.txt",
                        "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                        "mime_type": "text/plain",
                    }
                ]
            }
        )
    )
    from teamchat_campus_web.teacher.app import (
        app,
        store,
        project,
        registered_artifact,
    )

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/controller/events").status_code == 403
        assert client.get("/api/state").status_code == 403
        assert client.get("/api/teamchat/workspace").status_code == 200
        staged = registered_artifact("hannah", "handout")
        assert client.get("/api/files").json()["files"] == []
        assert client.get(staged["url"]).status_code == 404
        sent = client.post(
            "/api/teamchat/message",
            json={
                "conversation_id": "course",
                "conversation_type": "channel",
                "content": "A normal teacher message.",
                "attachments": [],
                "mentions": [],
            },
        )
        assert sent.status_code == 200, sent.text
        auth = {"Authorization": "Bearer synthetic-controller-key"}
        events = client.get("/api/controller/events", headers=auth)
        assert events.status_code == 200, events.text
        rows = events.json()["events"]
        assert len(rows) == 1, rows
        assert rows[0]["clock_projection"]["admitted"] is True
        reply = {
            "event_id": "reply-test",
            "actor_id": "hannah",
            "channel_id": "course",
            "text": "A normal colleague reply.",
            "source_event_uuid": rows[0]["event_uuid"],
            "attachment_ids": ["handout"],
        }
        first = client.post("/api/controller/deliver", headers=auth, json=reply)
        second = client.post("/api/controller/deliver", headers=auth, json=reply)
        assert first.status_code == second.status_code == 200, (first.text, second.text)
        assert (
            first.json()["receipt"]["duplicate"] is False
            and second.json()["receipt"]["duplicate"] is True
        )
        assert {
            k: v for k, v in first.json()["receipt"].items() if k != "duplicate"
        } == {k: v for k, v in second.json()["receipt"].items() if k != "duplicate"}
        visible = client.get("/api/files").json()["files"]
        assert len(visible) == 1
        assert visible[0]["filename"] == staged["filename"]
        assert client.get(staged["url"]).content == artifact.read_bytes()
        bad = client.post(
            "/api/controller/deliver",
            headers=auth,
            json={**reply, "event_id": "bad", "actor_id": "outsider"},
        )
        assert bad.status_code == 403
        event_count = len(store.events())
        assert event_count == 2
        from teamchat_campus_web.teacher.durable_store import DurableStore

        restarted = DurableStore(store.path, clock_project=project)
        assert restarted.verify()["verified"] is True and len(restarted.events()) == 2

        # Real normal DM routes must work for the already public office identities.
        from teamchat_campus_web.teacher.seed_workspace import colleague_roles

        native = asyncio.run(store.get_state("westbridge-eleanor-v9")).data["teamchat"]
        assert colleague_roles(native) == {
            actor: actor for actor in ("hannah", "owen", "samira", "rachel")
        }
        wrong = json.loads(json.dumps(native))
        next(u for u in wrong["users"] if u["userId"] == "samira")[
            "email"
        ] = "other@example.test"
        assert "samira" not in colleague_roles(wrong)
        for actor in ("owen", "samira", "rachel", "priya"):
            created = client.post("/api/teamchat/dm", json={"participant_id": actor})
            assert created.status_code == 200, created.text
            dm = next(
                d
                for d in created.json()["teamchat"]["dms"]
                if set(d["participants"]) == {"eleanor", actor}
            )
            sent = client.post(
                "/api/teamchat/message",
                json={
                    "conversation_id": dm["dmId"],
                    "conversation_type": "dm",
                    "content": "Please confirm the current course process.",
                    "attachments": [],
                    "mentions": [],
                },
            )
            assert sent.status_code == 200, sent.text
            source = next(
                e
                for e in store.events()
                if e["message_id"] == sent.json()["message"]["messageId"]
            )
            request = {
                "event_uuid": source["event_uuid"],
                "actor_id": actor,
                "role_id": actor,
                "scope": "opening",
            }
            ctx = client.post("/api/controller/context", headers=auth, json=request)
            delivery = {
                "event_id": "dm-" + actor,
                "actor_id": actor,
                "channel_id": dm["dmId"],
                "text": "A reply about my own process.",
                "source_event_uuid": source["event_uuid"],
            }
            incoming = client.post(
                "/api/controller/deliver", headers=auth, json=delivery
            )
            if actor == "priya":
                assert ctx.status_code == incoming.status_code == 403, (
                    ctx.text,
                    incoming.text,
                )
                continue
            assert ctx.status_code == incoming.status_code == 200, (
                ctx.text,
                incoming.text,
            )
            assert (
                store.event(incoming.json()["receipt"]["event_uuid"])["actor_role"]
                == "npc"
            )
            duplicate = client.post(
                "/api/controller/deliver", headers=auth, json=delivery
            )
            assert (
                duplicate.status_code == 200
                and duplicate.json()["receipt"]["duplicate"] is True
            )
            if actor == "samira":
                from runtime.production.integration import moodle_adapter

                snapshot = ctx.json()["course_snapshot"]
                assert (
                    snapshot["source_file"] == str(adapter)
                    and snapshot["snapshot_sha256"]
                )
                absent = client.post(
                    "/api/controller/context",
                    headers=auth,
                    json={**request, "scope": "absence"},
                )
                assert absent.status_code == 200, absent.text
                assert absent.json()["absence_study_snapshot"]["role"] == "samira"
                assert absent.json()["absence_study_snapshot"]["snapshot_sha256"]
                # Native Moodle returns null before PHYS090 exists; this is a normal process state.
                moodle_adapter.overrides["course_snapshot"] = {"course_snapshot": None}
                pending = client.post(
                    "/api/controller/context", headers=auth, json=request
                )
                assert (
                    pending.status_code == 200
                    and pending.json()["course_snapshot"] is None
                ), pending.text
                for invalid in (
                    {},
                    {"course_snapshot": []},
                    {"course_snapshot": {}},
                    {"course_snapshot": "unavailable"},
                ):
                    moodle_adapter.overrides["course_snapshot"] = invalid
                    malformed = client.post(
                        "/api/controller/context", headers=auth, json=request
                    )
                    assert malformed.status_code == 503, malformed.text
                moodle_adapter.overrides.pop("course_snapshot")
                moodle_adapter.overrides["absence_study_snapshot"] = {
                    "absence_study_snapshot": None
                }
                malformed = client.post(
                    "/api/controller/context",
                    headers=auth,
                    json={**request, "scope": "absence"},
                )
                assert malformed.status_code == 503, malformed.text
                moodle_adapter.overrides.pop("absence_study_snapshot")
                calls = len(moodle_adapter.calls)
                for changes in (
                    {"actor_id": "hannah", "role_id": "hannah"},
                    {"role_id": "rachel"},
                ):
                    denied = client.post(
                        "/api/controller/context",
                        headers=auth,
                        json={**request, **changes},
                    )
                    assert denied.status_code == 403, denied.text
                denied = client.post(
                    "/api/controller/deliver",
                    headers=auth,
                    json={
                        **delivery,
                        "event_id": "wrong-audience",
                        "actor_id": "rachel",
                    },
                )
                assert denied.status_code == 403, denied.text
                unrelated = client.post(
                    "/api/controller/context",
                    headers=auth,
                    json={**request, "scope": "correspondence"},
                )
                assert (
                    unrelated.status_code == 200
                    and "course_snapshot" not in unrelated.json()
                    and "absence_study_snapshot" not in unrelated.json()
                )
                assert len(moodle_adapter.calls) == calls
                # Current native membership also matters, not just a historic source participant list.
                current = asyncio.run(store.get_state("westbridge-eleanor-v9"))
                next(
                    d
                    for d in current.data["teamchat"]["dms"]
                    if d["dmId"] == dm["dmId"]
                )["participants"] = ["eleanor"]
                asyncio.run(
                    store.replace_state(
                        "westbridge-eleanor-v9", current.model_dump(mode="json")
                    )
                )
                assert (
                    client.post(
                        "/api/controller/context", headers=auth, json=request
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        "/api/controller/deliver",
                        headers=auth,
                        json={**delivery, "event_id": "removed-member"},
                    ).status_code
                    == 403
                )
                assert len(moodle_adapter.calls) == calls
            else:
                assert (
                    "course_snapshot" not in ctx.json()
                    and "absence_study_snapshot" not in ctx.json()
                )
print(
    json.dumps(
        {
            "passed": True,
            "site": site,
            "native_actions": "synthetic in-process API only",
            "provider_calls": 0,
        }
    )
)

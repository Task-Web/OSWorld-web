import json
import threading
import time

from fastapi.testclient import TestClient
import pytest

from reviewsphere_web.app import create_app
from reviewsphere_web.config import Settings
from reviewsphere_web.correspondence import CorrespondenceStore
from reviewsphere_web.operator_inference import (
    OperatorInference,
    OperatorSession,
    PersonaUnavailable,
)
from reviewsphere_web.persona_service import PersonaService
from reviewsphere_web.personas import Workbench, context
from reviewsphere_web.persona_tools import RoleTools
from reviewsphere_web.store import Store

ROLES = {
    "advisor": {"background": "An advisor with unpublished ideas, not final results."},
    "collaborator": {"background": "A colleague concerned about measurement bias."},
    "collaborator_2": {"background": "A colleague who favors acceptance length."},
    "collaborator_3": {"background": "A colleague worried about the deadline."},
}


def setup_store(tmp_path):
    publication = Store(tmp_path)
    sid = publication.create("Open research", {})["id"]
    correspondence = CorrespondenceStore(publication)
    correspondence.create(
        sid,
        ROLES,
        [
            {
                "trigger": "workspace_ready",
                "role": role,
                "instruction": role + " private assignment",
            }
            for role in ROLES
        ],
    )
    return publication, correspondence, sid


def held_round(app, client):
    from reviewsphere_web.tests.test_publication import card, draft, save_result

    headers = {"Authorization": "Bearer fixture-operator"}
    issued = client.post(
        "/api/operator/sessions",
        headers=headers,
        json={"title": "Interrupted review fixture", "review_mode": "companion"},
    ).json()
    sid = issued["id"]
    account = issued["accounts"]["author"]
    assert (
        client.post(
            "/api/login", json={k: account[k] for k in ("username", "password")}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/characters",
            headers=headers,
            json={
                "roles": ROLES,
                "events": [
                    {
                        "trigger": "reviews_released:1",
                        "role": "collaborator_2",
                        "instruction": "Discuss the actual released criticisms in your own voice.",
                        "conversation": "dm-collaborator_2",
                        "while_phase": "revision",
                    }
                ],
            },
        ).status_code
        == 200
    )
    number = draft(client, sid)
    assert (
        client.post(f"/api/sessions/{sid}/versions/{number}/submit").status_code == 200
    )
    store = app.state.store
    assert save_result(store, sid, number, "R1", state="completed", card=card("R1"))
    return sid, headers


def test_deadline_close_releases_colleague_discussion_once_and_keeps_available_issues(
    tmp_path, monkeypatch
):
    app = create_app(Settings(tmp_path, "fixture-operator", "http://testserver"))
    monkeypatch.setattr(app.state.characters, "schedule", lambda sid: None)
    with TestClient(app) as client:
        sid, headers = held_round(app, client)
        for _ in range(2):
            response = client.post(
                f"/api/operator/sessions/{sid}/reviews/1/close", headers=headers
            )
            assert response.status_code == 200
            assert response.json()["versions"][0]["state"] == "review_partial"
        jobs = client.get(
            f"/api/operator/sessions/{sid}/characters", headers=headers
        ).json()["requests"]
        assert len(jobs) == 1 and jobs[0]["role"] == "collaborator_2"
        assert app.state.correspondence.load(sid)["state"]["phase"] == "revision"
        reviews = app.state.store.reviews(sid, 1)
        assert reviews[0]["card"]["issues"][0]["id"] == "R1-1"
        assert reviews[1]["state"] == reviews[2]["state"] == "unavailable"


def test_restart_review_recovery_also_releases_the_post_review_discussion(
    tmp_path, monkeypatch
):
    settings = Settings(tmp_path, "fixture-operator", "http://testserver")
    first = create_app(settings)
    monkeypatch.setattr(first.state.characters, "schedule", lambda sid: None)
    with TestClient(first) as client:
        sid, headers = held_round(first, client)
        # Existing stored rounds from the old worker are recovered without replay.
        with first.state.store.connect() as db:
            db.execute(
                "UPDATE reviews SET state='running' WHERE session=? AND reviewer='R2'",
                (sid,),
            )
    for _ in range(2):
        app = create_app(settings)
        monkeypatch.setattr(app.state.characters, "schedule", lambda sid: None)
        with TestClient(app) as client:
            jobs = client.get(
                f"/api/operator/sessions/{sid}/characters", headers=headers
            ).json()["requests"]
            assert len(jobs) == 1 and jobs[0]["role"] == "collaborator_2"
            assert app.state.store.version(sid, 1)["state"] == "review_partial"
            assert (
                app.state.store.reviews(sid, 1)[0]["card"]["issues"][0]["id"] == "R1-1"
            )


def test_stage_assignments_are_private_idempotent_and_persist(tmp_path):
    publication, correspondence, sid = setup_store(tmp_path)
    ids = correspondence.trigger(sid, "workspace_ready")
    assert len(ids) == 4
    assert correspondence.trigger(sid, "workspace_ready") == []
    saved = CorrespondenceStore(publication).load(sid)
    job = saved["state"]["persona_requests"][0]
    value = context(Workbench(saved["scenario"], saved["state"]), job)
    assert value["request"]["body"] == "advisor private assignment"
    assert all(m["role"] == "advisor" for m in value["conversation"])
    assert "measurement bias" not in json.dumps(value)
    correspondence.freeze(sid)
    assert correspondence.trigger(sid, "submitted:1") == []
    assert all(j["status"] == "incomplete" for j in correspondence.status(sid))


def test_dm_history_and_message_identity_isolation(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    first = correspondence.queue(
        sid, "advisor", "mail", "1", "Private first question", "one"
    )
    assert (
        correspondence.queue(
            sid, "advisor", "mail", "1", "Private first question", "one"
        )
        == first
    )
    with pytest.raises(ValueError, match="identity"):
        correspondence.queue(sid, "advisor", "mail", "1", "Modified question", "one")
    correspondence.queue(
        sid, "collaborator", "mail", "2", "Separate private question", "two"
    )
    saved = correspondence.load(sid)
    value = context(
        Workbench(saved["scenario"], saved["state"]),
        saved["state"]["persona_requests"][-1],
    )
    assert "Private first question" not in json.dumps(value)
    assert len(saved["state"]["persona_requests"]) == 2


def test_native_invitation_keeps_sender_identity_and_private_recipient(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    key = correspondence.queue(
        sid,
        "advisor",
        "mail",
        "native-id",
        "Actual delivered invitation",
        "Project invitation",
        sender_name="Research application",
    )
    correspondence.queue(
        sid, "collaborator", "chat", "separate", "Other message", "dm-collaborator"
    )
    saved = correspondence.load(sid)
    invitation = next(m for m in saved["state"]["messages"] if m["id"] == key)
    assert invitation["author"] == "Research application"
    other = context(
        Workbench(saved["scenario"], saved["state"]),
        saved["state"]["persona_requests"][-1],
    )
    assert "Actual delivered invitation" not in json.dumps(other)
    with pytest.raises(ValueError, match="identity"):
        correspondence.queue(
            sid,
            "advisor",
            "mail",
            "native-id",
            "Actual delivered invitation",
            "Project invitation",
        )


def test_action_export_omits_private_context_mail_content_and_invitation_tokens(
    tmp_path,
):
    publication, correspondence, sid = setup_store(tmp_path)
    service = PersonaService(correspondence, tmp_path / "audit")
    try:
        service.audit(
            sid,
            {
                "request_id": "own-request",
                "status": "started",
                "messages": [{"content": "private motive"}],
                "provider": {"model": "fixed-model"},
            },
        )
        service.audit(
            sid,
            {
                "request_id": "own-request",
                "status": "tool_observation",
                "results": [
                    {
                        "action": {"type": "accept_invitation", "url": "private-token"},
                        "observation": {"accepted": True},
                    },
                    {
                        "action": {"type": "read_own_mail"},
                        "observation": {"text": "private inbox body"},
                    },
                ],
            },
        )
        output = service.observations(sid)
        text = json.dumps(output)
        assert "private motive" not in text and "private-token" not in text
        assert "private inbox body" not in text
        assert output[-1]["actions"][0]["result"]["accepted"] is True
        assert output[-1]["actions"][1]["result"]["text_characters"] == len(
            "private inbox body"
        )
    finally:
        service.close()


def test_colleague_receives_a_rendered_page_as_an_image_instead_of_base64_text():
    from reviewsphere_web.persona_tools import Dialogue

    seen = []

    def provider(settings, messages):
        seen.append(messages[-1]["content"])
        if len(seen) == 1:
            return {
                "reply": {
                    "message": None,
                    "actions": [
                        {
                            "type": "read_evidence",
                            "version": 1,
                            "target": "current/figure/page-1.png",
                        }
                    ],
                }
            }
        parts = messages[-1]["content"]
        assert isinstance(parts, list) and parts[1]["type"] == "image_url"
        assert "data:image" not in parts[0]["text"]
        return {"reply": {"message": "I inspected the plot.", "actions": []}}

    dialogue = Dialogue(
        lambda *args: {"image_url": "data:image/png;base64,fixture"}, provider=provider
    )
    value = {
        "session": "fixture",
        "role": "advisor",
        "request": {
            "id": "own-request",
            "direction": "out",
            "source": "chat",
            "conversation": "dm-advisor",
        },
    }
    result = dialogue(
        OperatorSession(OperatorInference(), "fixture", "fixture-model"),
        [
            {"role": "system", "content": "Fixture"},
            {"role": "user", "content": json.dumps(value)},
        ],
    )
    assert result["tool_observations"][0]["observation"]["rendered_image"] is True


@pytest.mark.parametrize("failed", [False, True])
def test_operator_model_turns_are_private_and_record_delivery(
    tmp_path, monkeypatch, failed
):
    app = create_app(Settings(tmp_path, "fixture-operator"))
    sent = []
    monkeypatch.setattr(app.state.native, "deliver", lambda *args: sent.append(args))
    headers = {"Authorization": "Bearer fixture-operator"}
    with TestClient(app) as client:

        def workspace():
            response = client.post(
                "/api/operator/sessions",
                headers=headers,
                json={"title": "Study", "review_mode": "companion"},
            )
            return response.json()

        primary, other_workspace = workspace(), workspace()
        sid, other = primary["id"], other_workspace["id"]
        base = f"/api/operator/sessions/{sid}/characters"
        route = base + "/inference"
        assert (
            client.post(
                base, headers=headers, json={"roles": ROLES, "inference": "operator"}
            ).status_code
            == 200
        )
        app.state.correspondence.queue(
            sid, "advisor", "mail", "m1", "Any concerns?", "study"
        )
        app.state.characters.schedule(sid)

        deadline = time.monotonic() + 3
        while True:
            turn = client.get(route, headers=headers).json()["turn"]
            if turn is not None:
                break
            assert time.monotonic() < deadline, "No pending inference turn"
            time.sleep(0.01)

        assert client.get(route).status_code == 403
        author = primary["accounts"]["author"]
        assert (
            client.post(
                "/api/login",
                json={key: author[key] for key in ("username", "password")},
            ).status_code
            == 200
        )
        assert client.get(route).status_code == 403
        assert "Any concerns?" in turn["messages"][-1]["content"]
        assert "favors acceptance length" not in json.dumps(turn)
        result = (
            {"error": "TimeoutError"}
            if failed
            else {
                "content": json.dumps(
                    {"message": "Check the baseline first.", "actions": []}
                ),
                "model": "selected-npc",
            }
        )
        response = client.put(
            route.replace(sid, other) + "/" + turn["id"], headers=headers, json=result
        )
        assert response.json() == {"accepted": False}
        assert client.put(route + "/" + turn["id"], json=result).status_code == 403
        assert client.put(
            route + "/" + turn["id"], headers=headers, json=result
        ).json() == {"accepted": True}

        deadline = time.monotonic() + 3
        while True:
            (request,) = client.get(base, headers=headers).json()["requests"]
            if request["status"] != "running":
                break
            assert time.monotonic() < deadline, "Correspondence status did not settle"
            time.sleep(0.01)
        assert request["status"] == ("incomplete" if failed else "replied")
        assert len(sent) == (0 if failed else 1)


def test_optional_action_summary_tolerates_an_in_progress_audit_append(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    service = PersonaService(correspondence, tmp_path / "audit")
    try:
        service.audit(
            sid,
            {
                "request_id": "own-request",
                "status": "tool_observation",
                "results": [
                    {
                        "action": "invalid model action",
                        "observation": {"error": "Invalid action"},
                    }
                ],
            },
        )
        with (service.root / (sid + ".jsonl")).open("a") as stream:
            stream.write('{"in_progress"')
        output = service.observations(sid)
        assert output[0]["actions"][0]["type"] == "invalid_action"
        assert output[1]["status"] == "audit_tail_pending"
    finally:
        service.close()


def test_completed_dialogue_does_not_consume_the_pending_queue_capacity(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    for index in range(80):
        correspondence.queue(
            sid, "advisor", "chat", str(index), "An earlier exchange", "dm-advisor"
        )
    record = correspondence.load(sid)
    for job in record["state"]["persona_requests"]:
        job["status"] = "replied"
    correspondence.save(sid, record)
    request = correspondence.queue(
        sid, "advisor", "chat", "after-80", "Can we discuss the revision?", "dm-advisor"
    )
    assert (
        next(j for j in correspondence.status(sid) if j["request_id"] == request)[
            "status"
        ]
        == "queued"
    )


def test_overloaded_character_queue_reports_a_specific_delivery_failure(tmp_path):
    from reviewsphere_web.correspondence import MAX_PENDING

    _, correspondence, sid = setup_store(tmp_path)
    for index in range(MAX_PENDING):
        correspondence.queue(
            sid, "advisor", "chat", str(index), "Pending exchange", "dm-advisor"
        )
    request = correspondence.queue(
        sid, "advisor", "chat", "overflow", "One more", "dm-advisor"
    )
    row = next(j for j in correspondence.status(sid) if j["request_id"] == request)
    assert row["status"] == "incomplete" and row["error_type"] == "CharacterQueueFull"


@pytest.mark.parametrize(
    "url",
    ["https://editor.example/", "https://editor.example/project/other/invite/token"],
)
def test_malformed_or_other_project_invitation_is_a_scoped_action_error(
    tmp_path, url, monkeypatch
):
    from reviewsphere_web.native import NativeServices

    publication, correspondence, sid = setup_store(tmp_path)
    folder = tmp_path / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(
        json.dumps({"paper_project": {"project_id": "a" * 24}})
    )
    native = NativeServices(Settings(tmp_path, "fixture"), publication)
    monkeypatch.setattr(
        native, "config", lambda: {"overleaf": {"origin": "https://editor.example"}}
    )
    tools = RoleTools(native, correspondence)
    with pytest.raises(ValueError, match="configured native editor"):
        tools(sid, "advisor", "request", {"type": "accept_invitation", "url": url})


def test_model_runs_outside_lock_and_sealing_discards_late_reply(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    correspondence.queue(sid, "advisor", "mail", "1", "Please advise", "one")
    started, release = threading.Event(), threading.Event()

    def responder(settings, messages):
        started.set()
        assert release.wait(3)
        return {"reply": {"message": "A late reply", "actions": []}}

    service = PersonaService(
        correspondence,
        tmp_path / "audit",
        responder=responder,
    )
    service.schedule(sid)
    assert started.wait(3)
    # This would deadlock if generation held the session lock.
    correspondence.freeze(sid)
    release.set()
    service.close()
    saved = correspondence.load(sid)
    assert saved["state"]["persona_requests"][0]["status"] == "incomplete"
    assert not any(m["direction"] == "in" for m in saved["state"]["messages"])


def test_private_drain_finishes_accepted_turns_and_rejects_new_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("REVIEWSPHERE_DATA", str(tmp_path))
    monkeypatch.setenv("REVIEWSPHERE_OPERATOR_TOKEN", "fixture-operator")
    monkeypatch.setenv("REVIEWSPHERE_PUBLIC_ORIGIN", "http://research.example:8080")
    monkeypatch.setenv("REVIEWSPHERE_OPERATOR_TIMEOUT_SECONDS", "1080")
    app = create_app()
    delivered = []
    monkeypatch.setattr(app.state.native, "deliver", lambda *args: delivered.append(args))
    sid = app.state.store.create("Study", {})["id"]
    correspondence = app.state.correspondence
    correspondence.create(
        sid, ROLES,
        [{"trigger": "workspace_ready", "role": "advisor", "instruction": "Later",
          "delay_seconds": [60, 60]}],
    )
    correspondence.trigger(sid, "workspace_ready")
    for ident in ("one", "two"):
        correspondence.queue(sid, "advisor", "mail", ident, "Check the baseline.", "study")
    headers = {"Authorization": "Bearer fixture-operator"}
    base = f"/api/operator/sessions/{sid}/characters"
    with TestClient(app) as client:
        assert client.post(base + "/drain").status_code == 403
        status = client.post(base + "/drain", headers=headers).json()
        assert status["drain_idle_seconds"] == 1080 + 90
        assert sum(row["status"] in ("queued", "running") for row in status["requests"]) == 2
        assert not correspondence.due(sid, now=time.time() + 120)
        with pytest.raises(ValueError, match="correspondence is closing"):
            correspondence.queue(sid, "advisor", "mail", "three", "Late.", "study")

        turn_ids = []
        for _ in range(2):
            deadline = time.monotonic() + 3
            while True:
                turn = client.get(base + "/inference", headers=headers).json()["turn"]
                if turn and turn["id"] not in turn_ids:
                    break
                assert time.monotonic() < deadline
                time.sleep(0.01)
            turn_ids.append(turn["id"])
            assert client.get(base, headers=headers).json()["turn_id"] == turn["id"]
            response = client.put(
                base + "/inference/" + turn["id"], headers=headers,
                json={"content": json.dumps({"message": "Check the timing.", "actions": []})},
            )
            assert response.json() == {"accepted": True}

        deadline = time.monotonic() + 3
        while len(delivered) != 2:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert client.post(f"/api/operator/sessions/{sid}/seal", headers=headers).status_code == 200
        statuses = [row["status"] for row in client.get(base, headers=headers).json()["requests"]]
        assert statuses == ["cancelled", "replied", "replied"]


def test_expired_operator_turn_rejects_its_late_reply(monkeypatch):
    inference = OperatorInference(timeout=0.01)
    monkeypatch.setattr(
        "reviewsphere_web.operator_inference.secrets.token_hex", lambda n: "expired"
    )
    with pytest.raises(PersonaUnavailable, match="reply timed out"):
        inference.turn("session", [])
    assert inference.next("session") is None
    assert not inference.submit("session", "expired", {"content": "{}"})


@pytest.mark.parametrize("timeout", [0, -1])
def test_operator_timeout_must_be_positive(timeout):
    with pytest.raises(ValueError, match="must be positive"):
        OperatorInference(timeout=timeout)


def test_provider_failure_remains_explicit_without_fixed_reply(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    correspondence.queue(sid, "advisor", "mail", "1", "Please advise", "one")

    def unavailable(settings, messages):
        raise PersonaUnavailable("Provider unavailable")

    service = PersonaService(
        correspondence,
        tmp_path / "audit",
        responder=unavailable,
    )
    service.run(sid)
    service.close()
    saved = correspondence.load(sid)
    assert saved["state"]["persona_requests"][0]["error_type"] == "PersonaUnavailable"
    assert not any(m["direction"] == "in" for m in saved["state"]["messages"])
    audit = [
        json.loads(line)
        for line in (tmp_path / "audit" / (sid + ".jsonl")).read_text().splitlines()
    ]
    assert audit[-1]["error_detail"] == "Provider unavailable"


def test_successful_provider_usage_survives_a_later_native_tool_failure():
    from reviewsphere_web.native import NativeUpstreamError
    from reviewsphere_web.persona_tools import Dialogue

    audits = []

    def tools(*args):
        raise NativeUpstreamError("Native service temporary outage", 503)

    dialogue = Dialogue(
        tools,
        provider=lambda *args: {
            "reply": {
                "message": "",
                "actions": [{"type": "list_project_files", "kind": "code"}],
            },
            "usage": {"total_tokens": 17},
        },
        audit=lambda sid, value: audits.append(value),
    )
    messages = [
        {"role": "system", "content": "Fixture"},
        {
            "role": "user",
            "content": json.dumps(
                {"session": "a" * 24, "role": "advisor", "request": {"id": "fixture"}}
            ),
        },
    ]
    with pytest.raises(PersonaUnavailable, match="Native role evidence"):
        dialogue(
            OperatorSession(OperatorInference(), "fixture", "role-model"), messages
        )
    assert audits[0]["status"] == "provider_response"
    assert audits[0]["usage"]["total_tokens"] == 17


@pytest.mark.parametrize(
    "conversation,expected", [("research", "no_reply"), ("dm-advisor", "incomplete")]
)
def test_silence_is_a_model_choice_in_group_chat_but_not_a_lost_direct_reply(
    tmp_path, conversation, expected
):
    _, correspondence, sid = setup_store(tmp_path)
    correspondence.queue(sid, "advisor", "chat", "ack", "Thanks, got it.", conversation)
    service = PersonaService(
        correspondence,
        tmp_path / "audit",
        responder=lambda *args: {"reply": {"message": None, "actions": []}},
    )
    service.run(sid)
    service.close()
    assert correspondence.status(sid)[0]["status"] == expected
    record = correspondence.load(sid)
    assert not any(m["direction"] == "in" for m in record["state"]["messages"])
    audit = [
        json.loads(line)
        for line in (tmp_path / "audit" / (sid + ".jsonl")).read_text().splitlines()
    ]
    assert audit[-1]["status"] == expected


def test_restart_marks_interrupted_generation_and_resumes_only_queued_job(tmp_path):
    _, correspondence, sid = setup_store(tmp_path)
    correspondence.queue(sid, "advisor", "mail", "1", "Interrupted question", "one")
    correspondence.queue(sid, "collaborator", "mail", "2", "Pending question", "two")
    saved = correspondence.load(sid)
    saved["state"]["persona_requests"][0]["status"] = "running"
    correspondence.save(sid, saved)
    calls = []

    def responder(settings, messages):
        calls.append(json.loads(messages[1]["content"])["role"])
        return {"reply": {"message": "A recovered queued reply", "actions": []}}

    service = PersonaService(
        correspondence,
        tmp_path / "audit",
        responder=responder,
    )
    service.recover()
    for _ in range(100):
        jobs = correspondence.status(sid)
        if jobs[1]["status"] == "replied":
            break
        time.sleep(0.01)
    service.close()
    assert jobs[0]["error_type"] == "InterruptedGeneration"
    assert jobs[1]["status"] == "replied"
    assert calls == ["collaborator"]


def test_roles_see_native_group_history_and_only_their_private_messages(tmp_path):
    publication = Store(tmp_path)
    sid = publication.create(
        "Group discussion",
        {
            "team_correspondence": [
                {
                    "role": "advisor",
                    "channel": "chat",
                    "body": "Has anyone read the new paper?",
                },
                {
                    "role": "collaborator",
                    "channel": "chat",
                    "body": "It looks close to the parallel drafter.",
                },
                {
                    "role": "author",
                    "channel": "chat",
                    "conversation": "dm-advisor",
                    "body": "Private question to the advisor.",
                },
                {
                    "role": "collaborator",
                    "channel": "mail",
                    "body": "The collaborator's separate email.",
                },
            ]
        },
    )["id"]
    correspondence = CorrespondenceStore(publication)
    correspondence.create(sid, ROLES)
    for role in ROLES:
        correspondence.queue(
            sid, role, "chat", role, "Which paper did you mean?", "dm-" + role
        )
    saved = correspondence.load(sid)
    values = {
        job["role"]: json.dumps(
            context(Workbench(saved["scenario"], saved["state"]), job)
        )
        for job in saved["state"]["persona_requests"]
    }
    assert all("parallel drafter" in value for value in values.values())
    assert "Private question to the advisor" in values["advisor"]
    assert "Private question to the advisor" not in values["collaborator"]
    assert "collaborator's separate email" not in values["advisor"]
    assert "collaborator's separate email" in values["collaborator"]


def test_random_delayed_messages_persist_and_do_not_reveal_future_assignments(tmp_path):
    publication = Store(tmp_path)
    sid = publication.create("Lab", {})["id"]
    store = CorrespondenceStore(publication)
    store.create(
        sid,
        ROLES,
        [
            {
                "trigger": "workspace_ready",
                "role": "collaborator_2",
                "instruction": "A private future discussion topic",
                "key": "later",
                "delay_seconds": [60, 120],
                "while_phase": "research",
            }
        ],
    )
    before = time.time()
    ids = store.trigger(sid, "workspace_ready")
    saved = store.load(sid)
    job = saved["state"]["persona_requests"][0]
    assert before + 60 <= job["due"] <= time.time() + 120
    assert store.status(sid) == []
    assert saved["state"]["messages"] == []
    assert store.trigger(sid, "workspace_ready") == []
    restarted = CorrespondenceStore(publication)
    assert restarted.load(sid)["state"]["persona_requests"][0]["due"] == job["due"]
    assert not restarted.due(sid, before + 1)
    assert restarted.due(sid, job["due"] + 1)
    assert restarted.status(sid)[0]["status"] == "queued"
    assert restarted.load(sid)["state"]["messages"][0]["id"] == ids[0]
    assert not restarted.due(sid, job["due"] + 2)


def test_scheduled_work_discussion_is_cancelled_after_submission_or_seal(tmp_path):
    publication = Store(tmp_path)
    for change in ("submitted:1", "seal"):
        sid = publication.create("Lab", {})["id"]
        store = CorrespondenceStore(publication)
        store.create(
            sid,
            ROLES,
            [
                {
                    "trigger": "workspace_ready",
                    "role": "collaborator_3",
                    "instruction": "Discuss a working draft",
                    "delay_seconds": [60, 60],
                    "while_phase": "research",
                }
            ],
        )
        store.trigger(sid, "workspace_ready")
        if change == "seal":
            store.freeze(sid)
        else:
            store.trigger(sid, change)
            store.due(sid, time.time() + 120)
        saved = store.load(sid)
        assert saved["state"]["persona_requests"][0]["status"] == "cancelled"
        assert not saved["state"]["messages"]
        assert not store.status(sid)


def test_background_clock_activates_due_messages_and_stops_cleanly(tmp_path):
    from threading import Event

    publication = Store(tmp_path)
    sid = publication.create("Lab", {})["id"]
    store = CorrespondenceStore(publication)
    store.create(
        sid,
        ROLES,
        [
            {
                "trigger": "workspace_ready",
                "role": "collaborator_3",
                "instruction": "Ask about the reading group",
                "delay_seconds": [1, 1],
            }
        ],
    )
    store.trigger(sid, "workspace_ready")
    replied = Event()

    def responder(settings, messages):
        replied.set()
        return {
            "reply": {"message": "Anyone going to the reading group?", "actions": []}
        }

    service = PersonaService(
        store,
        tmp_path / "audit",
        responder=responder,
    )
    service.start_clock()
    assert replied.wait(7)
    service.close()
    assert store.status(sid)[0]["status"] == "replied"
    assert not service.clock.is_alive()


@pytest.mark.parametrize("invalid", ["json", "silent_dm"])
def test_research_dialogue_repairs_format_without_fabricating_a_reply(invalid):
    from reviewsphere_web.persona_tools import Dialogue
    from reviewsphere_web.operator_inference import PersonaFormatError

    calls = []

    def provider(settings, messages):
        calls.append(list(messages))
        if len(calls) == 1:
            if invalid == "json":
                raise PersonaFormatError(
                    "Invalid JSON",
                    response_text='{"message": unfinished',
                    usage={"total_tokens": 7},
                )
            return {
                "reply": {"message": None, "actions": []},
                "usage": {"total_tokens": 7},
            }
        return {
            "reply": {
                "message": "I'll check the missing comparison before we change the claim.",
                "actions": [],
            },
            "usage": {"total_tokens": 11},
        }

    messages = [
        {"role": "system", "content": "Fixture"},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "session": "s",
                    "role": "collaborator",
                    "request": {
                        "id": "dm",
                        "direction": "out",
                        "source": "chat",
                        "conversation": "dm-collaborator",
                    },
                }
            ),
        },
    ]
    reply = Dialogue(lambda *args: None, provider=provider)(
        OperatorSession(OperatorInference(), "fixture", "role-model"), messages
    )
    assert len(calls) == 2 and "format correction" in calls[1][-1]["content"]
    assert reply["reply"]["message"].startswith("I'll check")
    assert sum(u["usage"]["total_tokens"] for u in reply["usage"]) == 18


def test_research_dialogue_repeated_invalid_responses_remain_unavailable():
    from reviewsphere_web.persona_tools import Dialogue

    calls = []

    def provider(*args):
        calls.append(1)
        return {"reply": {"message": None, "actions": []}}

    messages = [
        {"role": "system", "content": "Fixture"},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "session": "s",
                    "role": "advisor",
                    "request": {"id": "direct", "source": "mail"},
                }
            ),
        },
    ]
    with pytest.raises(ValueError, match="reply"):
        Dialogue(lambda *args: None, provider=provider)(
            OperatorSession(OperatorInference(), "fixture", "role-model"), messages
        )
    assert len(calls) == 3


@pytest.mark.parametrize("keeps_reading", [False, True])
def test_dialogue_closes_evidence_access_and_allows_a_final_mail_reply(keeps_reading):
    from reviewsphere_web.persona_tools import Dialogue

    calls = []
    reads = []
    action = {"type": "read_conversation", "channel": "research"}

    def tools(sid, role, request_id, requested):
        reads.append(requested)
        return {"text": f"Observation {len(reads)}"}

    def provider(settings, messages):
        calls.append(list(messages))
        if len(calls) == 3:
            # A silent answer to direct mail consumes one format correction.
            return {"reply": {"message": None, "actions": []}}
        if len(reads) < 8 or keeps_reading:
            return {"reply": {"message": None, "actions": [action]}}
        assert "evidence-reading window is closed" in messages[-1]["content"]
        assert "Observation 8" in messages[-1]["content"]
        return {
            "reply": {"message": "The eighth note is the relevant one.", "actions": []}
        }

    messages = [
        {"role": "system", "content": "Fixture"},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "session": "s",
                    "role": "collaborator",
                    "request": {"id": "mail", "source": "mail", "direction": "out"},
                }
            ),
        },
    ]
    dialogue = Dialogue(tools, provider=provider)
    settings = OperatorSession(OperatorInference(), "fixture", "role-model")
    if keeps_reading:
        with pytest.raises(PersonaUnavailable, match="evidence-reading"):
            dialogue(settings, messages)
        assert len(calls) == 11
    else:
        result = dialogue(settings, messages)
        assert result["reply"]["message"] == "The eighth note is the relevant one."
        assert len(result["tool_observations"]) == 8 and len(calls) == 10
    assert reads == [action] * 8

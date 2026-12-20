"""Retry the same persisted correspondence request without inventing a reply."""
import copy
import json
import uuid

import pytest

from insurance_web import personas
from insurance_web.engine import Invalid, Workbench
from test_personas import answer, stored, wait_for


def successful_result(value):
    reply = answer("A real generated reply.")
    snapshot = copy.deepcopy(value)
    reply["selection"] = {"record_ids": [], "memory_ids": []}
    return reply, snapshot


def action(w, job):
    return w.act({"op": "retry_persona_reply", "claim_id": job["claim_id"],
                  "request_id": job["request_id"], "operation_id": uuid.uuid4().hex})


def test_generation_failure_is_recorded_without_resending(tmp_path, monkeypatch):
    from insurance_web import persona_service
    calls = []
    def generate(_settings, value, _responder, audit):
        calls.append(copy.deepcopy(value))
        raise ValueError("bad response shape")
    monkeypatch.setattr(persona_service, "generate", generate)
    sid, store, service = stored(tmp_path, lambda *_: None)
    try:
        service.schedule(sid)
        record = wait_for(store, sid, "incomplete")
    finally:
        service.close()
    job = record["state"]["persona_requests"][0]
    assert len(calls) == 1
    assert job["failure_history"][0]["phase"] == "generation"
    assert job["failure_history"][0]["error_type"] == "ValueError"
    assert "bad response shape" not in json.dumps(job["failure_history"])
    assert not [m for m in record["state"]["messages"] if m["direction"] == "in"]
    audit = [json.loads(line) for line in (tmp_path / "audit" / (sid + ".jsonl")).read_text().splitlines()]
    assert any(e["status"] == "incomplete" and e["error_type"] == "ValueError" for e in audit)


def test_exhausted_request_retry_uses_original_cutoff_and_cannot_duplicate(tmp_path, monkeypatch):
    from insurance_web import persona_service
    calls = []
    def generate(_settings, value, _responder, audit):
        calls.append(copy.deepcopy(value))
        if len(calls) == 1:
            raise ValueError("temporary protocol failure")
        return successful_result(value)
    monkeypatch.setattr(persona_service, "generate", generate)
    sid, store, service = stored(tmp_path, lambda *_: None)
    try:
        service.schedule(sid)
        first = wait_for(store, sid, "incomplete")
        assert len(calls) == 1
        job = first["state"]["persona_requests"][0]
        assert len(job["failure_history"]) == 1
        w = Workbench(first["scenario"], first["state"])
        w.message(job["claim_id"], "email", job["recipient"], w.scenario["adjuster"]["email"],
                  "Later", "LATER PRIVATE HISTORY MUST NOT ENTER ORIGINAL REQUEST", "in", [])
        state = action(w, job)["state"]
        retry = next(x for x in state["source_requests"] if x.get("request_id") == job["request_id"])
        assert not retry["can_retry"]
        first["state"] = w.state
        store.save(sid, first)
        service.schedule(sid)
        done = wait_for(store, sid, "replied")
    finally:
        service.close()
    assert calls[0] == calls[1]
    assert "LATER PRIVATE HISTORY" not in json.dumps(calls[1])
    w = Workbench(done["scenario"], done["state"])
    saved = w.state["persona_requests"][0]
    assert len(saved["failure_history"]) == 1
    incoming = [m for m in w.state["messages"] if m.get("reply_to") == saved["request_id"]]
    assert len(incoming) == 1
    with pytest.raises(Invalid, match="Only an unavailable reply"):
        action(w, saved)


def test_sealed_and_already_answered_requests_cannot_retry(tmp_path):
    sid, store, service = stored(tmp_path, lambda *_: None)
    try:
        record = store.load(sid)
        w = Workbench(record["scenario"], record["state"])
        job = w.state["persona_requests"][0]
        job["status"] = "incomplete"
        assert next(x for x in w.public()["source_requests"] if x.get("request_id") == job["request_id"])["can_retry"]
        w.message(job["claim_id"], "email", job["recipient"], w.scenario["adjuster"]["email"],
                  "Reply", "Already replied", "in", [], reply_to=job["request_id"])
        with pytest.raises(Invalid, match="already received"):
            action(w, job)
        w.freeze()
        with pytest.raises(Invalid, match="sealed"):
            action(w, job)
        assert not next(x for x in w.public()["source_requests"] if x.get("request_id") == job["request_id"])["can_retry"]
    finally:
        service.close()


def test_reviewer_retry_keeps_request_time_assessment_context(tmp_path, monkeypatch):
    import time
    from insurance_web import persona_service
    from insurance_web.persona_service import PersonaService
    from insurance_web.persona_provider import Settings
    from insurance_web.server import Store
    from test_personas import enquiry, reviewer, save_proposal

    calls = []
    def generate(_settings, value, _responder, audit):
        calls.append(copy.deepcopy(value))
        if len(calls) == 1:
            raise ValueError("temporary protocol failure")
        return successful_result(value)
    monkeypatch.setattr(persona_service, "generate", generate)
    w = reviewer()
    save_proposal(w)
    job = enquiry(w, "Please review the submitted proposal.", submit_assessment=True)
    store = Store(tmp_path / "sessions", 3600, 10)
    sid = "b" * 32
    store.save(sid, {"created": time.time(), "scenario": w.scenario, "state": w.state})
    service = PersonaService(store, tmp_path / "audit", Settings("https://provider.example", "test", "private"))
    try:
        service.schedule(sid)
        record = wait_for(store, sid, "incomplete")
        w = Workbench(record["scenario"], record["state"])
        save_proposal(w)
        assert w.state["claims"]["X1"]["assessment"]["version"] == 2
        action(w, w.state["persona_requests"][0])
        record["state"] = w.state
        store.save(sid, record)
        service.schedule(sid)
        wait_for(store, sid, "replied")
    finally:
        service.close()
    assert calls[0] == calls[1]
    assert calls[1]["saved_assessment"]["version"] == 1


def test_context_and_delivery_failures_survive_retries_without_sensitive_text(tmp_path, monkeypatch):
    from insurance_web import persona_service
    original_context, original_deliver = personas.context, personas.deliver
    context_calls, delivery_calls = [], []

    def flaky_context(workbench, job):
        context_calls.append(1)
        if len(context_calls) == 1:
            raise RuntimeError("SECRET CONTEXT DATA")
        return original_context(workbench, job)

    def flaky_deliver(*args, **kwargs):
        delivery_calls.append(1)
        if len(delivery_calls) == 1:
            raise ValueError("SECRET DELIVERY DATA")
        return original_deliver(*args, **kwargs)

    monkeypatch.setattr(personas, "context", flaky_context)
    monkeypatch.setattr(personas, "deliver", flaky_deliver)
    monkeypatch.setattr(persona_service, "generate", lambda _s, value, _r, audit: successful_result(value))
    sid, store, service = stored(tmp_path, lambda *_: None)

    def retry(record):
        w = Workbench(record["scenario"], record["state"])
        action(w, w.state["persona_requests"][0])
        record["state"] = w.state
        store.save(sid, record)
        service.schedule(sid)

    try:
        service.schedule(sid)
        record = wait_for(store, sid, "incomplete")
        assert [f["phase"] for f in record["state"]["persona_requests"][0]["failure_history"]] == ["context"]
        retry(record)
        record = wait_for(store, sid, "incomplete")
        failures = record["state"]["persona_requests"][0]["failure_history"]
        assert [f["phase"] for f in failures] == ["context", "delivery"]
        retry(record)
        record = wait_for(store, sid, "replied")
    finally:
        service.close()
    failures = record["state"]["persona_requests"][0]["failure_history"]
    assert [f["error_type"] for f in failures] == ["RuntimeError", "ValueError"]
    assert all(set(f) == {"phase", "error_type", "at"} for f in failures)
    assert "SECRET" not in json.dumps(failures)
    assert len([m for m in record["state"]["messages"] if m["direction"] == "in"]) == 1

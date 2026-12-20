"""Real HTTP integration of asynchronous character replies and sealed state."""

import http.cookiejar
import json
import threading
import time
from urllib.request import build_opener, HTTPCookieProcessor

import pytest

from insurance_web.persona_generation import SELECTOR
from insurance_web.server import make_server
from insurance_web.persona_provider import Settings
from test_personas import configured, answer
from test_server import call


@pytest.mark.parametrize("records", [[], ["D2"]])
def test_public_message_returns_while_character_is_working_and_reply_is_delivered_once(
    tmp_path, records,
):
    assets = tmp_path / "assets"
    assets.mkdir()
    for name in ["one.pdf", "two.pdf"]:
        (assets / name).write_bytes(b"%PDF-test")
    entered, release = threading.Event(), threading.Event()

    def respond(settings, messages):
        if messages[0]["content"].endswith(SELECTOR):
            return {"reply": {"record_ids": records, "memory_ids": []}}
        entered.set()
        assert release.wait(3)
        return answer("Our office has received your update.", records)

    server = make_server(
        origin="http://127.0.0.1:8765",
        data_root=tmp_path / "data",
        asset_root=assets,
        persona_settings=Settings("https://provider.example", "test", "fictional-key"),
        persona_responder=respond,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        _, session, _ = call(base, "/api/sessions", dict(scenario=configured()))
        call(base, session["launch_path"], opener=browser)
        body = dict(
            op="message",
            claim_id="X1",
            operation_id="character-message-1",
            channel="email",
            to="vendor@example.test",
            subject="Source comparison",
            body="Please compare the supplied original.",
            refs=["D1"],
            kind="Evidence request",
        )
        sent = call(
            base,
            "/api/action",
            body,
            opener=browser,
            headers={"Origin": "http://127.0.0.1:8765"},
        )
        assert sent[0] == 200 and entered.wait(2)
        assert (
            call(base, "/api/state", opener=browser)[1]["source_requests"][0]["status"]
            == "Awaiting a reply"
        )
        endpoint = "/api/sessions/" + session["session"]
        assert call(base, endpoint + "/correspondence", opener=browser)[0] == 404
        status, handover, response_headers = call(base, "/api/report", opener=browser)
        assert status == 200
        assert "claims-handover.json" in response_headers["Content-Disposition"]
        marker = handover["audit"][-1]
        assert marker["op"] == "handover_export"
        assert marker["message_count"] == len(handover["messages"]) == 1
        release.set()
        headers = {"Authorization": "Bearer " + session["operator_key"]}
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = call(base, endpoint + "/correspondence", headers=headers)[1]
            if status["pending"] == 0:
                break
            time.sleep(0.01)
        assert {key: status[key] for key in ("pending", "incomplete", "replied")} == dict(
            pending=0, incomplete=0, replied=1
        )
        # Replaying the accepted action ID must not generate a second reply.
        assert (
            call(
                base,
                "/api/action",
                body,
                opener=browser,
                headers={"Origin": "http://127.0.0.1:8765"},
            )[0]
            == 200
        )
        state = call(base, "/api/state", opener=browser)[1]
        assert len([m for m in state["messages"] if m["direction"] == "in"]) == 1
        call(base, endpoint + "/stop", {}, headers=headers)
        evidence = call(base, endpoint, headers=headers)[1]
        assert evidence["persona_runtime"]["status"] == "completed"
        assert evidence["delivered"] == (["E1"] if records else [])
        assert evidence["audit"][marker["seq"] - 1] == marker
        assert evidence["messages"][: marker["message_count"]] == handover["messages"]
        assert evidence["messages"][-1]["attachments"] == records
        assert "fictional-key" not in str(state)
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join()

"""Private two-stage selection, bounded repair and truthful guidance citations."""

import json
from copy import deepcopy

import pytest

from insurance_web.engine import Workbench
from insurance_web import personas
from insurance_web.persona_generation import CONTEXT_LIMIT, SELECTOR, generate
from insurance_web.persona_provider import Settings
from test_personas import answer, configured, enquiry, provider_messages


def settings():
    return Settings("https://provider.example", "fictional", "private-key")


def fixture():
    scenario = configured("claimant")
    scenario["documents"][1]["body"] = "A source describes the passenger incident."
    scenario["documents"].append(
        dict(
            id="D3",
            claim_id="X1",
            initial=False,
            file="three.pdf",
            title="Unrelated purchase",
            body="Sensitive unrelated purchase details.",
        )
    )
    scenario["events"].append(
        dict(
            id="E2",
            claim_id="X1",
            channel="email",
            to="vendor@example.test",
            documents=["D3"],
        )
    )
    scenario["conversation_roles"][0]["private_records"].append("D3")
    w = Workbench(scenario)
    job = enquiry(w, "Please briefly describe the incident.")
    return w, job, personas.context(w, job)


def choose(ids):
    return {"reply": {"record_ids": list(ids), "memory_ids": []}}



def memories():
    return [
        {"id": "MEM-REPAIR", "claim_id": "X1", "label": "Repair experience",
         "body": "I remember the repair shop called me on Tuesday."},
        {"id": "MEM-ORDER", "claim_id": "X1", "label": "Order experience",
         "body": "I remember an unrelated order was placed on Friday."},
    ]


def choose_memory(mid, records=()):
    return {"reply": {"record_ids": list(records), "memory_ids": [mid]}}









def test_writer_inventory_omits_unselected_bodies_and_internal_fields():
    _, _, value = fixture()
    record = next(doc for doc in value["available_private_records"] if doc["id"] == "D3")
    record.update(
        catalogue_description="A record.",
        body="BODY-SENTINEL",
        source="SOURCE-SENTINEL",
        eligible=False,
        _hidden="HIDDEN-SENTINEL",
    )
    _, writer = provider_messages(value, records=["D2"])
    payload = json.loads(writer[1]["content"])
    assert [doc["id"] for doc in payload["available_private_records"]] == ["D2"]
    assert next(
        doc for doc in payload["owned_record_catalogue"] if doc["id"] == "D3"
    ) == {"id": "D3", "title": "Unrelated purchase", "catalogue_description": "A record."}
    assert not any(
        word in writer[1]["content"]
        for word in ("BODY-SENTINEL", "SOURCE-SENTINEL", "HIDDEN-SENTINEL", '"eligible"')
    )




def test_memory_catalogue_is_scoped_to_the_actor_and_current_case():
    scenario = configured("claimant")
    other_case = deepcopy(scenario["claims"][0])
    other_case.update(id="X2", number="CLM-TEST-2")
    scenario["claims"].append(other_case)
    scenario["contacts"][0]["claims"].append("X2")
    scenario["conversation_roles"][0]["memory_units"] = memories() + [
        {"id": "MEM-OTHER-CASE", "claim_id": "X2", "label": "Other case",
         "body": "A different case's private recollection."}
    ]
    scenario["conversation_roles"].append({
        "address": "customer@example.test", "role": "claimant", "private_records": [],
        "memory_units": [{"id": "MEM-OTHER-ACTOR", "claim_id": "X1",
                          "label": "Their experience", "body": "Another person's recollection."}],
    })
    w = Workbench(scenario)
    job = enquiry(w, "What do you remember?")
    value = personas.context(w, job)
    assert [m["id"] for m in value["available_private_memories"]] == ["MEM-REPAIR", "MEM-ORDER"]
    assert "Another person's recollection" not in json.dumps(value)
    assert "different case" not in json.dumps(value)






@pytest.mark.parametrize("change", [
    lambda m: m.update(claim_id="FOREIGN"),
    lambda m: m.update(id="bad id"),
    lambda m: m.update(body=""),
    lambda m: m.update(extra="unshared"),
])
def test_memory_configuration_rejects_invalid_or_foreign_units(change):
    scenario = configured("claimant")
    memory = memories()[0]
    change(memory)
    scenario["conversation_roles"][0]["memory_units"] = [memory]
    with pytest.raises(ValueError, match="personal memory"):
        Workbench(scenario)


def test_duplicate_memory_ids_are_rejected():
    scenario = configured("claimant")
    scenario["conversation_roles"][0]["memory_units"] = memories() + [memories()[0]]
    with pytest.raises(ValueError, match="personal memory"):
        Workbench(scenario)


def test_writer_receives_selected_owned_records_and_memories_together():
    _, _, value = fixture()
    value["available_private_memories"] = memories()
    _, writer = provider_messages(
        value, records=["D2"], memories=["MEM-REPAIR", "MEM-ORDER"]
    )
    response = json.loads(writer[1]["content"])
    assert [d["id"] for d in response["available_private_records"]] == ["D2"]
    assert response["available_private_memories"] == memories()


















def test_private_catalogue_description_is_owned_bounded_and_never_public():
    value = configured("claimant")
    value["conversation_roles"][0]["record_catalogue"] = {
        "D2": "Neutral description of this record's topic."
    }
    w = Workbench(value)
    job = enquiry(w)
    snapshot = personas.context(w, job)
    assert (
        snapshot["available_private_records"][0]["catalogue_description"]
        == "Neutral description of this record's topic."
    )
    assert "Neutral description" not in json.dumps(w.public())
    from insurance_web.persona_generation import catalogue

    assert (
        catalogue(snapshot)["available_private_records"][0]["catalogue_description"]
        == "Neutral description of this record's topic."
    )
    value["conversation_roles"][0]["record_catalogue"] = {
        "D1": "Someone else's record."
    }
    with pytest.raises(ValueError, match="owned records"):
        Workbench(value)




def test_known_oversize_context_rejected_before_paid_selector():
    _, _, value = fixture()
    value["received_records"] = [dict(id="RX", body="x" * CONTEXT_LIMIT)]
    calls = []
    with pytest.raises(ValueError, match="context limit"):
        generate(settings(), value, lambda *_: calls.append(1))
    assert calls == []


def test_late_response_cannot_be_returned_or_delivered(monkeypatch):
    import types
    import insurance_web.persona_generation as generation

    _, _, value = fixture()
    value["available_private_records"] = []
    clock = [0.0]
    monkeypatch.setattr(
        generation, "time", types.SimpleNamespace(monotonic=lambda: clock[0])
    )

    def late(*_):
        clock[0] = generation.generation_seconds(settings().timeout) + 1
        return answer("The response is ready.")

    with pytest.raises(Exception, match="job deadline"):
        generate(settings(), value, late)


























def test_selector_whitelists_nested_context_and_requires_explicit_submission():
    from insurance_web.persona_generation import catalogue
    _, _, value = fixture()
    value["role"] = "team_leader"
    value["knowledge"] = {"limits": ["Stay within your role."], "firsthand_accounts": ["HIDDEN_FACT"]}
    value["request"]["insurer_internal"] = "HIDDEN_REQUEST"
    value["conversation"][0]["insurer_internal"] = "HIDDEN_HISTORY"
    value["available_private_records"][0]["insurer_internal"] = "HIDDEN_RECORD"
    value["trusted_context_sources"] = {"hidden": "HIDDEN_GUIDANCE"}
    value["saved_assessment"] = dict(version=1, coverage="Covered", note="Submitted proposal", lines=[], reconciliation_snapshot={"secret": "HIDDEN_RECONCILIATION"}, question_snapshots=[{"secret": "HIDDEN_QUESTION"}])
    value["_submitted_proposal_verified"] = True
    without_submission = catalogue(value)
    assert "saved_assessment" not in without_submission
    value["request"]["submit_assessment"] = True
    value["request"]["submitted_assessment_version"] = 1
    submitted = catalogue(value)
    assert submitted["saved_assessment"]["note"] == "Submitted proposal"
    serialized = json.dumps(submitted)
    assert "HIDDEN_" not in serialized
    assert "_submitted_proposal_verified" not in serialized
    value["request"]["submitted_assessment_version"] = 2
    assert "saved_assessment" not in catalogue(value)







# Protocol-stage tests below use actual wire objects, with a deterministic checker
# standing in for the external provider. The native delivery checks remain real.
@pytest.mark.parametrize("role", ["claimant", "custodian", "siu", "team_leader"])
def test_current_selector_reads_multiple_records_and_delivers_one(role):
    w, job, value = fixture()
    value["role"] = role
    calls = []

    def fake(_settings, messages):
        system = messages[0]["content"]
        if system.endswith(SELECTOR):
            calls.append("selection")
            payload = json.loads(messages[1]["content"])
            assert all("body" not in d for d in payload["available_private_records"])
            return choose(["D2", "D3"])
        calls.append("response")
        payload = json.loads(messages[1]["content"])
        assert [d["id"] for d in payload["available_private_records"]] == ["D2", "D3"]
        fields = {"message", "attachment_ids"}
        if role == "team_leader":
            fields.add("review_decision")
        assert set(payload["response_interface"]) == fields
        return answer("Here is the record.", ["D2"])

    result, narrowed = generate(settings(), value, fake)
    assert calls == ["selection", "response"]
    assert result["selection"] == {"record_ids": ["D2", "D3"], "memory_ids": []}
    # The fixture's actual recipient is claimant, so its native delivery is tested once.
    if role == "claimant":
        msg = personas.deliver(w, job, result, narrowed)
        assert msg["attachments"] == ["D2"] and "D3" not in w.state["visible"]


@pytest.mark.parametrize("invalid", [
    {"record_ids": ["D2", "D2"], "memory_ids": []},
    {"record_ids": ["FOREIGN"], "memory_ids": []},
    {"record_ids": [], "memory_ids": ["FOREIGN"]},
    {"record_ids": [{"record_id": "D2"}], "memory_ids": []},
])
def test_retrieval_rejects_invalid_ids_with_repair_guidance(invalid):
    _, _, value = fixture()
    value["available_private_memories"] = memories()
    calls = []
    def fake(_settings, messages):
        calls.append(messages)
        return {"reply": invalid}
    with pytest.raises(ValueError, match="Invalid character choose_sources output"):
        generate(settings(), value, fake)
    assert len(calls) == 2
    feedback = calls[1][-1]["content"]
    assert "Use empty arrays when none are needed" in feedback
    assert "D2" in feedback and "MEM-REPAIR" in feedback


def test_record_and_memory_selection_exposes_only_selected_bodies():
    _, _, value = fixture()
    value["available_private_memories"] = memories()
    def fake(_settings, messages):
        system = messages[0]["content"]
        if system.endswith(SELECTOR):
            payload = json.loads(messages[1]["content"])
            assert "repair shop called" not in json.dumps(payload)
            return choose_memory("MEM-REPAIR", ["D2"])
        payload = json.loads(messages[1]["content"])
        assert [m["id"] for m in payload["available_private_memories"]] == ["MEM-REPAIR"]
        assert [d["id"] for d in payload["available_private_records"]] == ["D2"]
        assert "unrelated order" not in json.dumps(payload)
        return answer("The repair shop called me.")
    result, narrowed = generate(settings(), value, fake)
    assert result["selection"]["memory_ids"] == ["MEM-REPAIR"]
    assert [memory["id"] for memory in narrowed["available_private_memories"]] == [
        "MEM-REPAIR"
    ]


def test_blocked_retrieval_has_gap_and_never_exposes_source_body():
    _, _, value = fixture()
    value["_blocked_private_ids"] = ["D2", "D3"]
    value["_private_access_guidance"] = {"D2": "Please provide inspection authority.",
                                         "D3": "Please identify the purchase transaction."}
    def fake(_settings, messages):
        system = messages[0]["content"]
        serialized = json.dumps(messages)
        assert "A source describes the passenger incident." not in serialized
        assert "Sensitive unrelated purchase details." not in serialized
        assert "_blocked_private_ids" not in serialized
        if system.endswith(SELECTOR):
            return choose(["D2", "D3"])
        payload = json.loads(messages[1]["content"])
        assert payload["available_private_records"] == []
        assert len(payload["access_gaps"]) == 2
        assert payload["access_gaps"][0]["title"] == "D2"
        assert payload["access_gaps"][0]["missing_details"] == [
            "Please provide inspection authority."
        ]
        return answer("Please provide the authority and transaction reference.")
    _, narrowed = generate(settings(), value, fake)
    assert narrowed["allowed_attachment_ids"] == []


@pytest.mark.parametrize("count", [0, 1, 2, 3, 4])
def test_current_reply_attachment_limit(count):
    from insurance_web.persona_generation import _validate_reply
    _, _, value = fixture()
    ids = ["D2", "D3", "D4", "D5"][:count]
    value["allowed_attachment_ids"] = ids
    response = answer("Here are the records.", ids)
    if count <= 3:
        _validate_reply(value, response)
    else:
        with pytest.raises(ValueError, match="at most three"):
            _validate_reply(value, response)


def test_selection_and_response_repairs_are_independent():
    _, _, value = fixture()
    stages = []
    def fake(_settings, messages):
        assert _settings.timeout == settings().timeout
        system = messages[0]["content"]
        if system.endswith(SELECTOR):
            stages.append("selection")
            return choose(["FOREIGN"] if stages.count("selection") == 1 else ["D2"])
        stages.append("response")
        return answer("Here is the record.", ["D3"] if stages.count("response") == 1 else ["D2"])
    result, _ = generate(settings(), value, fake)
    assert stages == ["selection", "selection", "response", "response"]
    assert result["reply"]["attachment_ids"] == ["D2"]


def test_unselected_memory_cannot_be_attached_and_nonleader_cannot_approve():
    from insurance_web.persona_generation import _validate_reply
    _, _, value = fixture()
    value["allowed_attachment_ids"] = ["D2"]
    with pytest.raises(ValueError, match="allowed_attachment_ids"):
        _validate_reply(value, answer("Here it is.", ["MEM-REPAIR"]))
    value["role"] = "siu"
    assert _validate_reply(value, answer("Approved.", decision="approve"))["review_decision"] == "reply"


def test_multiple_selected_bodies_respect_context_budget():
    _, _, value = fixture()
    for doc in value["available_private_records"]:
        doc["body"] = "x" * (CONTEXT_LIMIT // 2)
    calls = []

    def choose_both(_settings, messages):
        calls.append(messages)
        return choose(["D2", "D3"])

    with pytest.raises(ValueError, match="context limit"):
        generate(settings(), value, choose_both)
    assert len(calls) == 1

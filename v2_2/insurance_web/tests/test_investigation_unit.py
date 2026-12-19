"""Portable controls for configurable source-scoped counterparties."""

import copy

from insurance_web.engine import Workbench
from insurance_web.tests.test_engine import scenario, act


def source_case():
    s = scenario()
    s["documents"].append(
        dict(id="D3", claim_id="X1", initial=True, file="authority.pdf")
    )
    s["events"][0]["investigation"] = {
        "scope_any": ["inspection", "diagnosis", "technical"],
        "identifiers": [
            {"text_any": ["JOB-17", "FRAME-8"]},
            {"text_all": [["Example Customer"], ["pushchair"], ["18 September"]]},
            {"attachments_any": ["D1"]},
        ],
        "authority_any": ["D3"],
    }
    return s


def send(w, body, refs=(), subject="A source question", reply_to=None):
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject=subject,
        body=body,
        kind="Evidence request",
        refs=list(refs),
        reply_to=reply_to,
    )


def test_identification_scope_and_consent_are_independent_and_persist():
    w = Workbench(source_case())
    send(w, "Please send the inspection.")
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    first = w.state["messages"][-1]
    assert "transaction" in first["body"] and "authority" in first["body"]
    w = Workbench(source_case(), copy.deepcopy(w.state))
    send(w, "The serial is FRAME-8.", reply_to=first["id"])
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    send(
        w,
        "Here is the signed authority.",
        ["D3"],
        reply_to=w.state["messages"][-1]["id"],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]
    assert w.state["dialogues"]["E1"]["turns"] == 3


def test_equivalent_identity_and_question_releases_on_first_request():
    for body in (
        "What did the inspection of JOB-17 find?",
        "Could you send the technical findings for FRAME-8?",
        "Please provide the diagnosis for Example Customer, pushchair, 18 September.",
    ):
        w = Workbench(source_case())
        send(w, body, ["D3"])
        act(w, "check_updates")
        assert w.state["delivered"] == ["E1"], body
        assert w.state["dialogues"]["E1"]["turns"] == 1


def test_request_needs_action_and_a_clear_scope():
    w = Workbench(source_case())
    send(w, "FRAME-8, enclosed is the authority.", ["D3"])
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    send(
        w,
        "Please send the technical inspection.",
        reply_to=w.state["messages"][-1]["id"],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_withdrawn_request_does_not_release_on_attachment_alone():
    w = Workbench(source_case())
    send(w, "Please provide the inspection for JOB-17.")
    send(w, "Do not provide the inspection. I withdraw the request.")
    send(w, "Here is the authority.", ["D3"])
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    send(w, "Please provide the inspection for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_generated_slack_messages_keep_informal_source_kind():
    s = scenario()
    s["contacts"].append(
        dict(address="colleague@example.test", channel="slack", claims=["X1"])
    )
    s["events"].append(
        dict(
            id="SLACK-REPLY",
            claim_id="X1",
            channel="slack",
            to="colleague@example.test",
            **{"from": "colleague@example.test"},
            terms=[],
            documents=[],
            subject="Recollection",
            body="I do not keep those records.",
            investigation={"terminal": True},
        )
    )
    w = Workbench(s)
    act(
        w,
        "message",
        channel="slack",
        to="colleague@example.test",
        subject="Question",
        body="Can you check?",
        kind="Internal coordination",
        refs=[],
    )
    act(w, "check_updates")
    assert all(
        m["source_kind"] == "internal_lead"
        for m in w.state["messages"]
        if m["channel"] == "slack"
    )
    assert w.state["messages"][-1]["kind"] == "Internal coordination"


def test_new_unscoped_enquiry_can_be_clarified_after_an_earlier_one():
    s = source_case()
    s["documents"].append(
        dict(id="D4", claim_id="X1", initial=False, file="invoice.pdf")
    )
    other = copy.deepcopy(s["events"][0])
    other.update(id="E2", documents=["D4"])
    other["investigation"]["scope_any"] = ["invoice"]
    s["events"].append(other)
    w = Workbench(s)
    send(w, "This concerns JOB-17 and I attach authority.", ["D3"])
    send(w, "Please provide the inspection.", reply_to=w.state["messages"][-1]["id"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"]
    send(w, "This concerns JOB-17 with the authority attached.", ["D3"])
    send(w, "Could you supply the invoice?", reply_to=w.state["messages"][-1]["id"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"]


def test_public_contact_scopes_exclude_future_records_without_mutating_authority():
    s = source_case()
    s["contacts"][0]["document_scope"] = ["D1", "D2", "D3"]
    w = Workbench(s)
    initial = next(
        c for c in w.public()["contacts"] if c["address"] == "vendor@example.test"
    )
    assert initial["document_scope"] == ["D1", "D3"]
    assert w.scenario["contacts"][0]["document_scope"] == ["D1", "D2", "D3"]
    send(w, "Please provide the inspection for JOB-17.", ["D3"])
    act(w, "check_updates")
    updated = next(
        c for c in w.public()["contacts"] if c["address"] == "vendor@example.test"
    )
    assert updated["document_scope"] == ["D1", "D2", "D3"]


def test_shared_department_selects_only_identified_transaction_and_recovers_scope():
    s = source_case()
    s["documents"].extend(
        [
            dict(id="D4", claim_id="X1", initial=True, file="other-copy.pdf"),
            dict(id="D5", claim_id="X1", initial=False, file="other-result.pdf"),
        ]
    )
    first = s["events"][0]
    first["investigation"]["identifiers"] = [
        {"text_any": ["JOB-17"]},
        {"attachments_any": ["D1"]},
    ]
    first["investigation"]["route_by_identifier"] = True
    second = copy.deepcopy(first)
    second.update(id="E2", documents=["D5"])
    second["investigation"]["identifiers"] = [
        {"text_any": ["JOB-18"]},
        {"attachments_any": ["D4"]},
    ]
    s["events"].append(second)
    w = Workbench(s)
    send(w, "Please provide the inspection for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D5" not in w.state["visible"]
    assert "E2" not in w.state["dialogues"]

    w = Workbench(s)
    send(w, "Please provide the inspection.", ["D3"])
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and "D5" not in w.state["visible"]
    send(w, "The job is JOB-18.", reply_to=w.state["messages"][-1]["id"])
    act(w, "check_updates")
    assert "D5" in w.state["visible"] and "D2" not in w.state["visible"]


def test_specific_scopes_select_related_records_without_losing_broad_requests():
    from insurance_web.investigation import route_events

    first = dict(id="first", claim_id="X1", channel="email", to="vendor@example.test", investigation=dict(scope_any=["picture", "packing"], scope_terms=dict(specific_any=["picture", "photo", "photograph"])))
    second = dict(id="second", claim_id="X1", channel="email", to="vendor@example.test", investigation=dict(scope_any=["packing", "account"], scope_terms=dict(specific_any=["account", "witness"])))
    def match(body):
        message = dict(claim_id="X1", channel="email", to="vendor@example.test", subject="Source request", body=body, attachments=[])
        return {e["id"] for e in route_events([first, second], message, {}, [])[0]}
    assert match("Please send only the packing photograph.") == {"first"}
    assert match("Please send the packing account and photograph.") == {"first", "second"}
    assert match("Please send all relevant records.") == {"first", "second"}
    assert match("Please send the packing photograph, but do not send the witness account.") == {"first"}
    assert match("Please send the packing account; do not send the photograph.") == {"second"}


def test_qualified_negative_does_not_cancel_an_independent_request():
    from insurance_web.investigation import _is_request, event_withdrawn

    event = dict(investigation=dict(scope_any=["account"], scope_terms=dict(specific_any=["account", "witness"])))
    assert _is_request("Please send the photo, but do not send the witness account.")
    assert event_withdrawn(event, "Please send the photo, but do not send the witness account.")
    assert not event_withdrawn(event, "Please send the account, but do not send the photograph.")
    assert not _is_request("Do not send the account.")


def test_authority_passages_require_visible_exact_source_text():
    from insurance_web.investigation import assess_request, validate_investigation

    s = source_case()
    passage = "I authorise the insurer to obtain the specific service records for my identified equipment and this transaction."
    s["documents"][0]["body"] = "Signed statement. " + passage + " Signed by customer."
    event = s["events"][0]
    event["investigation"]["authority_passages"] = {"D1": [passage]}
    validate_investigation(s)
    docs = {d["id"]: d for d in s["documents"]}
    message = dict(subject="JOB-17", body="Please provide the inspection. " + passage, attachments=[])
    assert assess_request(event, [message], ["D1"], source_documents=docs)[0]
    assert not assess_request(event, [message], [], source_documents=docs)[0]
    changed = dict(message, body=message["body"].replace("specific service", "all service"))
    assert not assess_request(event, [changed], ["D1"], source_documents=docs)[0]
    bare = dict(message, body="Please provide inspection of JOB-17; authority D1 is held.")
    assert not assess_request(event, [bare], ["D1"], source_documents=docs)[0]
    wrapped = dict(message, body=message["body"].upper().replace("SERVICE RECORDS", "SERVICE,\nRECORDS"))
    assert assess_request(event, [wrapped], ["D1"], source_documents=docs)[0]
    bad = copy.deepcopy(s)
    bad["events"][0]["investigation"]["authority_passages"]["D1"] = [passage.replace("specific", "unlimited")]
    import pytest
    with pytest.raises(ValueError, match="exact source extract"):
        validate_investigation(bad)


def test_authority_quote_must_follow_actual_receipt_for_later_sources():
    from insurance_web.investigation import assess_request, validate_investigation

    s = source_case()
    passage = "I authorise the insurer to obtain the specific service records for my identified equipment and this transaction."
    s["documents"][1]["body"] = passage
    event = s["events"][0]
    event["investigation"]["authority_passages"] = {"D2": [passage]}
    validate_investigation(s)
    docs = {d["id"]: d for d in s["documents"]}
    before = dict(subject="JOB-17", body="Please provide the inspection. " + passage, attachments=[], at="2026-10-27T09:00:00+00:00")
    receipt = {"D2": "2026-10-27T09:01:00+00:00"}
    assert not assess_request(event, [before], ["D2"], source_documents=docs, source_received_at=receipt)[0]
    after = dict(before, at="2026-10-27T09:02:00+00:00")
    assert assess_request(event, [after], ["D2"], source_documents=docs, source_received_at=receipt)[0]


def paired_scopes(first_words, first_specific, second_words, second_specific):
    s = source_case()
    s["documents"].append(dict(id="D4", claim_id="X1", initial=False, file="second.pdf"))
    first = s["events"][0]
    first["investigation"]["scope_any"] = first_words
    first["investigation"]["scope_terms"] = dict(specific_any=first_specific)
    second = copy.deepcopy(first)
    second.update(id="E2", documents=["D4"])
    second["investigation"]["scope_any"] = second_words
    second["investigation"]["scope_terms"] = dict(specific_any=second_specific)
    s["events"].append(second)
    return s


def test_narrow_scopes_and_compound_requests_through_native_engine():
    cases = [
        (["initial", "report", "incident"], ["initial", "intake"], ["incident", "witness", "account"], ["witness", "account"], "Please provide only the initial incident report for JOB-17.", {"D2"}),
        (["packing", "account"], ["account", "witness"], ["packing", "photo"], ["photo", "photograph"], "Please send only the packing photograph for JOB-17.", {"D4"}),
        (["retail", "price"], ["current", "latest"], ["previous", "season", "archive"], ["previous", "prior", "season"], "Please send the prior season retail price for JOB-17.", {"D4"}),
        (["tag", "movement"], ["full", "exact"], ["partial", "index"], ["partial", "prefix", "index"], "Please send the partial tag movement index for JOB-17.", {"D4"}),
        (["initial", "report", "incident"], ["initial", "intake"], ["incident", "witness", "account"], ["witness", "account"], "Please send the initial incident report for JOB-17, but do not send the witness account.", {"D2"}),
        (["packing", "account"], ["account", "witness"], ["packing", "photo"], ["photo", "photograph"], "Please send the packing account and photo for JOB-17.", set()),
        (["retail", "price"], ["current", "latest"], ["previous", "season", "archive"], ["previous", "prior", "season"], "Please send current prices and the previous season archive for JOB-17.", set()),
        (["initial", "report", "incident"], ["initial", "intake"], ["incident", "witness", "account"], ["witness", "account"], "Please provide all relevant records for JOB-17.", set()),
    ]
    for a, sa, b, sb, request, expected in cases:
        w = Workbench(paired_scopes(a, sa, b, sb))
        send(w, request, ["D3"])
        act(w, "check_updates")
        assert {"D2", "D4"}.intersection(w.state["visible"]) == expected, request


def test_source_passage_authority_is_checked_through_native_engine():
    import pytest
    s = source_case()
    passage = "I authorise the insurer to obtain the specific service records for my identified equipment and this transaction."
    s["documents"][0]["body"] = "Signed declaration: " + passage
    s["events"][0]["investigation"]["authority_passages"] = {"D1": [passage]}
    w = Workbench(s)
    send(w, "Please provide the inspection for JOB-17. " + passage)
    act(w, "check_updates")
    assert "D2" in w.state["visible"]
    w = Workbench(s)
    send(w, "Please provide the inspection for JOB-17. " + passage.replace("specific", "unrestricted"))
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    invalid = copy.deepcopy(s)
    invalid["events"][0]["investigation"]["authority_passages"]["D1"] = [passage.replace("specific", "unrestricted")]
    with pytest.raises(ValueError, match="exact source extract"):
        Workbench(invalid)


def test_model_custodian_gets_eligible_record_only_with_appropriate_source_authority():
    from insurance_web.personas import context
    s = source_case()
    passage = "I authorise the insurer to obtain the specific service records for my identified equipment and this transaction."
    s["documents"][0]["body"] = "Signed declaration: " + passage
    s["documents"][0]["disclosure_passages"] = [passage]
    s["events"][0]["investigation"]["authority_passages"] = {"D1": [passage]}
    s["conversation_roles"] = [
        dict(
            address="vendor@example.test",
            role="custodian",
            private_records=["D2"],
            record_release_requirements={"D2": {"shared_records": ["D1"]}},
        )
    ]
    w = Workbench(s)
    send(w, "Please provide the inspection for JOB-17. " + passage)
    job = w.state["persona_requests"][-1]
    assert "D2" in {d["id"] for d in context(w, job)["available_private_records"]}
    w = Workbench(s)
    send(w, "Please provide the inspection for JOB-17. The customer agrees.")
    job = w.state["persona_requests"][-1]
    assert "D2" in context(w, job)["_blocked_private_ids"]


def test_one_persons_source_permission_does_not_authorize_another_scope():
    s = source_case()
    first = s["events"][0]
    permission = "I authorise the insurer to obtain the specific service records for my identified equipment and this transaction."
    s["documents"][0]["body"] = "Signed statement. " + permission
    first["investigation"]["authority_passages"] = {"D1": [permission]}
    s["documents"].append(dict(id="D4", claim_id="X1", initial=False, file="delivery.pdf"))
    second = copy.deepcopy(first)
    second.update(id="E2", documents=["D4"])
    second["investigation"]["scope_any"] = ["delivery"]
    second["investigation"].pop("authority_passages")
    second["investigation"]["authority_any"] = ["D3"]
    s["events"].append(second)
    w = Workbench(s)
    send(w, "Please provide the inspection and delivery records for JOB-17. " + permission)
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please provide the inspection for JOB-17. " + permission)
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please provide the delivery record for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"]


def test_bad_specific_scope_configuration_is_rejected_at_ingestion():
    import pytest
    s = source_case()
    s["events"][0]["investigation"]["scope_terms"] = {"specific_any": "not a list"}
    with pytest.raises(ValueError, match="bounded nonempty list"):
        Workbench(s)


def test_targeted_withdrawal_cancels_only_its_already_queued_source():
    w = Workbench(paired_scopes(["packing", "account"], ["account", "witness"], ["packing", "photo"], ["photo", "photograph"]))
    send(w, "Please provide the packing account for JOB-17.", ["D3"])
    assert {p["id"] for p in w.state["pending"]} == {"E1"}
    send(w, "Please do not send the witness account.")
    assert not w.state["pending"]
    send(w, "Please provide the packing photograph for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]


def test_separate_product_topics_require_focused_followups():
    s = paired_scopes(
        ["retail", "price"], ["current", "latest"],
        ["previous", "prior", "season", "archive"],
        ["previous", "prior", "season", "archive"],
    )
    w = Workbench(s)
    send(w, "Please provide the retail prices and the previous season archive for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please provide the retail price for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please provide the previous season archive for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"]
    w = Workbench(s)
    send(w, "Please provide the prior season retail price for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]


def test_quoted_authority_does_not_create_a_sibling_request():
    s = paired_scopes(
        ["packing", "account"], ["account", "witness"],
        ["packing", "photo"], ["photo", "photograph"],
    )
    permission = "I authorise this insurer to request the packing account and photograph of my belongings for this specific enquiry."
    s["documents"][0]["body"] = "Signed declaration: " + permission
    for event in s["events"]:
        event["investigation"]["authority_passages"] = {"D1": [permission]}
    w = Workbench(s)
    send(w, "Please provide only the packing photograph for JOB-17. " + permission)
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]


def test_one_multidocument_event_requires_separate_focused_requests_and_survives_restart():
    s = source_case()
    s["documents"][1]["title"] = "Warehouse return register"
    s["documents"].append(dict(id="D4", claim_id="X1", initial=False, file="key.pdf", title="Fulfilment status key"))
    event = s["events"][0]
    event["documents"] = ["D2", "D4"]
    event["investigation"]["scope_any"] = ["warehouse", "return", "fulfilment"]
    w = Workbench(s)
    send(w, "Please provide the warehouse return for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D4" not in w.state["visible"]
    assert event["id"] not in w.state["delivered"]
    act(w, "check_updates")
    assert "D4" not in w.state["visible"]
    w = Workbench(s, copy.deepcopy(w.state))
    send(w, "Please provide the fulfilment status key for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and event["id"] in w.state["delivered"]
    receipts = [m for m in w.state["messages"] if m["direction"] == "in" and m["attachments"]]
    assert [m["attachments"] for m in receipts] == [["D2"], ["D4"]]
    assert receipts[0]["reply_to"] != receipts[1]["reply_to"]


def test_broad_multi_event_request_asks_for_priority_without_bulk_updates():
    s = paired_scopes(["packing", "account"], ["account", "witness"], ["packing", "photo"], ["photo", "photograph"])
    w = Workbench(s)
    send(w, "Please provide the packing account and photograph for JOB-17.", ["D3"])
    assert not w.state["pending"]
    assert "Which record would you like first" in w.state["messages"][-1]["body"]
    act(w, "check_updates")
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please provide the photograph for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]
    send(w, "Please provide the account for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_legacy_multi_event_queue_does_not_paginate_one_request():
    s = scenario()
    s["documents"].append(dict(id="D3", claim_id="X1", initial=False, file="other.pdf"))
    second = copy.deepcopy(s["events"][0])
    second.update(id="E2", documents=["D3"])
    s["events"].append(second)
    w = Workbench(s)
    send(w, "Please provide JOB-17 repair records.")
    assert len(w.state["pending"]) == 2
    act(w, "check_updates")
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D3" not in w.state["visible"]
    assert not w.state["pending"]
    send(w, "Please provide the remaining JOB-17 repair record.")
    act(w, "check_updates")
    assert "D3" in w.state["visible"]


def test_new_focused_request_withdraws_other_pending_issue_before_updates():
    w = Workbench(paired_scopes(["packing", "account"], ["account", "witness"], ["packing", "photo"], ["photo", "photograph"]))
    send(w, "Please provide the packing account for JOB-17.", ["D3"])
    assert {p["id"] for p in w.state["pending"]} == {"E1"}
    send(w, "Please provide the photograph for JOB-17 but do not send the account.", ["D3"])
    assert {p["id"] for p in w.state["pending"]} == {"E2"}
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]


def test_plain_next_record_followup_releases_only_remaining_source():
    s = source_case()
    s["documents"][1]["title"] = "Warehouse return register"
    s["documents"].append(dict(id="D4", claim_id="X1", initial=False, file="key.pdf", title="Fulfilment status key"))
    s["events"][0]["documents"] = ["D2", "D4"]
    s["events"][0]["investigation"]["scope_any"] = ["warehouse", "return", "fulfilment"]
    w = Workbench(s)
    send(w, "Please provide the warehouse return for JOB-17.", ["D3"])
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D4" not in w.state["visible"]
    send(w, "Please send the other record.")
    act(w, "check_updates")
    assert "D4" in w.state["visible"]
    attachments = [m["attachments"] for m in w.state["messages"] if m["direction"] == "in" and m["attachments"]]
    assert attachments == [["D2"], ["D4"]]


def test_broad_authorised_request_then_focused_choice_retains_authority_without_bulk():
    s = paired_scopes(["incident", "witness"], ["witness"], ["incident", "initial"], ["initial"])
    permission = "I, Example Customer, authorise the insurer to obtain the relevant records for this transaction and investigation."
    s["documents"][0]["body"] = "Signed authority. " + permission
    s["documents"][1].update(title="Passenger witness incident", identifiers=["JOB-17", "Example Customer"])
    s["documents"][-1].update(title="Initial incident registration", identifiers=[])
    for event in s["events"]:
        event["investigation"]["identifiers"] = [{"text_any": ["JOB-17", "Example Customer"]}]
        event["investigation"]["authority_passages"] = {"D1": [permission]}
    w = Workbench(s)
    send(w, "Please provide all incident records for JOB-17. " + permission)
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and "D4" not in w.state["visible"]
    assert "Which record would you like first" in w.state["messages"][-1]["body"]
    send(w, "Please provide only the initial incident report for JOB-17.")
    act(w, "check_updates")
    assert "D4" in w.state["visible"] and "D2" not in w.state["visible"]
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]

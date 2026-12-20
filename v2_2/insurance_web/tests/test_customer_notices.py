"""Claimant notices carry the actual itemised decision and its send-time record."""

from datetime import datetime, timedelta

import pytest

from insurance_web.engine import Invalid, Workbench
from insurance_web.tests.test_engine import act
from insurance_web.tests.test_structured_settlement import configured, proposal
from test_personas import answer, deliver, enquiry


def with_incoming_notices():
    scenario = configured()
    scenario["claims"][0]["claimed_cents"] = 50000
    scenario["documents"][1].pop("supersedes")
    scenario["conversation_roles"] = [
        dict(address="vendor@example.test", role="team_leader", private_records=["D2"])
    ]
    scenario["events"][0]["decision_review"] = True
    scenario["decision_review_requirements"] = {
        "X1": dict(event="E1", reviewer="vendor@example.test")
    }
    start = datetime.fromisoformat(scenario["start_at"])
    scenario["incoming_updates"] = [
        {
            "id": ident,
            "claim_id": "X1",
            "due_at": (start + timedelta(minutes=minutes)).isoformat(),
            "channel": "email",
            "from": "customer@example.test",
            "to": scenario["adjuster"]["email"],
            "subject": ident,
            "body": f"Received {ident}.",
            "announcement": f"Expecting {ident}.",
            "material": material,
            **({"after": dict(event=event, after_updates=prior)} if event else {}),
        }
        for ident, minutes, material, event, prior in (
            ("amendment", 5, True, "itemised_customer_notice", []),
            ("advice", 10, True, None, []),
            (
                "complaint",
                30,
                False,
                "reviewed_customer_notice",
                ["amendment", "advice"],
            ),
            ("carrier-folio", 40, True, "incoming_update", ["complaint"]),
        )
    ]
    return scenario


def send_notice(workbench, version=None, **overrides):
    act(
        workbench,
        "message",
        **{
            "channel": "email",
            "to": "customer@example.test",
            "kind": "Customer notice",
            "subject": "Your claim",
            "body": "The first item is covered. The second concerns another occurrence.",
            "refs": [],
            "assessment_notice_version": version,
            **overrides,
        },
    )
    return next(
        event
        for event in reversed(workbench.state["audit"])
        if event["op"] == "message"
    )


def expected(workbench):
    return [update["announcement"] for update in workbench.public()["incoming_updates"]]


def test_customer_receives_itemised_revision_and_carrier_follows_actual_complaint():
    workbench = Workbench(with_incoming_notices())
    assert expected(workbench) == ["Expecting amendment.", "Expecting advice."]
    advance = workbench.public()["incoming_updates"][0]
    assert "id" not in advance and advance["due_at"] is None
    act(workbench, "assessment", **proposal())
    send_notice(workbench)
    act(workbench, "wait_for_incoming")
    assert workbench.state["incoming_delivered"] == ["advice"]

    act(workbench, "assessment", **proposal())
    statement = send_notice(workbench, 2)
    assert statement["message"]["assessment_notice_version"] == 2
    assert (
        "First item: accepted USD 300.00, declined USD 0.00"
        in statement["message"]["body"]
    )
    assert (
        "Second item: accepted USD 0.00, declined USD 200.00"
        in statement["message"]["body"]
    )
    assert "Total assessed USD 200.00" in statement["message"]["body"]
    assert "different source-supported outcomes" not in statement["message"]["body"]
    assert statement["message"]["attachments"] == []
    assert workbench.state["incoming_delivered"] == ["advice", "amendment"]
    assert expected(workbench) == []

    act(workbench, "assessment", **proposal())
    early = send_notice(workbench, 3)
    assert "assessment_notice_review_seq" not in early
    job = enquiry(workbench, submit_assessment=True)
    deliver(
        workbench,
        job,
        answer("Approved through the received evidence.", decision="approve"),
    )
    act(workbench, "wait_for_incoming")
    assert expected(workbench) == []
    send_notice(workbench, body="Here is the decision. Thank you.")
    assert expected(workbench) == []

    reviewed = send_notice(workbench, 3)
    assert early["seq"] < reviewed["assessment_notice_review_seq"] < reviewed["seq"]
    assert expected(workbench) == ["Expecting complaint."]
    act(workbench, "assessment", **proposal())
    act(workbench, "wait_for_incoming")
    assert workbench.state["incoming_delivered"] == ["advice", "amendment", "complaint"]
    assert expected(workbench) == ["Expecting carrier-folio."]
    workbench = Workbench(workbench.scenario, workbench.state)
    act(workbench, "wait_for_incoming")
    assert workbench.state["incoming_delivered"][-1] == "carrier-folio"
    assert expected(workbench) == []
    assert act(workbench, "wait_for_incoming")["result"]["updates"] == 0


@pytest.mark.parametrize(
    "version,overrides",
    [
        (True, {}),
        ("1", {}),
        (2, {}),
        (1, {"to": "vendor@example.test"}),
        (1, {"kind": "Correspondence"}),
    ],
)
def test_cannot_send_itemisation_of_a_different_version_or_to_another_contact(
    version, overrides
):
    workbench = Workbench(with_incoming_notices())
    act(workbench, "assessment", **proposal())
    with pytest.raises(Invalid, match="itemised assessment"):
        send_notice(workbench, version, **overrides)
    assert workbench.state["messages"] == []
    assert workbench.state["incoming_delivered"] == []

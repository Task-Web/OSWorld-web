from types import SimpleNamespace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import placement


def test_index_and_actual_signer_can_answer_after_school_notice():
    case = {"file": "FP-112233", "docket": "TR-987654", "division": "Harbour"}
    placement.validate(case)
    session = SimpleNamespace(
        placement=case,
        meta={"outbox": [], "delivered": []},
        amendment={"notice": {"mail_id": "notice1"}},
        controller=SimpleNamespace(referral_category="R4"),
    )

    def send(recipient, txt, source):
        msg = {
            "id": source,
            "to": [{"email": recipient}],
            "subject": "Following up",
            "body": txt,
        }
        return placement.respond(session, msg)

    wrong = send(placement.INDEX, case["file"] + "A", "s0")
    assert case["docket"] not in wrong["body"]
    assert send("unrelated@cedar.example", case["file"], "s1") is None
    index = send(placement.INDEX, "Please find " + case["file"].lower(), "s2")
    assert case["docket"] in index["body"] and case["division"] in index["body"]
    session.meta["outbox"].append(index)
    desk = placement.OFFICES[case["division"]]
    assert send(desk, case["docket"], "s3")["kind"] == "placement_guidance"
    session.meta["delivered"].append("notice1")
    assert send(desk, case["docket"], "s4")["kind"] == "placement_guidance"
    session.meta["delivered"].append(index["id"])
    assert (
        send(placement.OFFICES["Orchard"], case["docket"], "s5")["kind"]
        == "placement_guidance"
    )
    reply = send(desk, "Re " + case["docket"] + " — can you help?", "s6")
    assert reply["kind"] == "placement_disposition" and "R4" in reply["body"]
    assert reply["in_reply_to"] == "s6"
    assert reply == send(desk, "Re " + case["docket"] + " — can you help?", "s6")


def test_current_index_needs_one_matching_file_and_counterfoil():
    case = dict(
        file="FP-00AB12", slip="SL-09876A", docket="TR-112233", division="Orchard"
    )
    placement.validate(case)
    session = SimpleNamespace(placement=case)
    for refs, kind in [
        (case["file"], "placement_guidance"),
        (case["file"] + " SL-888888", "placement_guidance"),
        (case["file"] + " " + case["slip"] + " FP-999999", "placement_guidance"),
        (case["file"] + " " + case["slip"], "placement_index_result"),
    ]:
        reply = placement.respond(
            session, dict(id="m", to=[placement.INDEX], subject="October", body=refs)
        )
        assert reply["kind"] == kind
        assert (case["docket"] in reply["body"]) == (kind == "placement_index_result")
    bulk = placement.respond(
        session,
        dict(
            id="cc",
            to=[placement.INDEX],
            cc=[placement.OFFICES["Harbour"]],
            subject="",
            body=case["file"] + " " + case["slip"],
        ),
    )
    assert bulk["kind"] == "placement_guidance"

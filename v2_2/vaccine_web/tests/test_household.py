"""Exercise the public portal and the trusted Ask User bridge on shared capacity."""

from datetime import datetime
import hashlib
import time

import pytest

from test_vaccine_site import (
    amended_registration,
    call,
    create,
    operator,
    registration,
    server,
    site,
)


def household_registration():
    body = amended_registration()
    seed = body["seed"]
    template = seed["slots"][0]
    for id_, day in [
        ("DESK-F-1102", "2028-11-02"),
        ("A1", "2028-11-18"),
        ("A2", "2028-11-19"),
        ("B1", "2029-05-07"),
        ("B2", "2029-05-08"),
    ]:
        seed["slots"].append(
            dict(template, id=id_, availability="live", date=day, start="14:00")
        )
    return dict(
        body,
        amendment_protocol="household-v1",
        household={
            "second_patient": {"id": "C-028-02", "name": "Casey Reyes"},
            "services": [
                dict(
                    id="REG",
                    title="Dependent registration check",
                    eligible_slot_ids=["A1", "A2"],
                    fees_hkd={"A1": 70, "A2": 76},
                ),
                dict(
                    id="COL",
                    title="Clearance certificate collection",
                    eligible_slot_ids=["B1", "B2"],
                    fees_hkd={"B1": 90, "B2": 102},
                ),
            ],
            "shared_budget_hkd": 1000,
            "secondary_limit_hkd": 180,
        },
    )


def test_approval_distinguishes_dependent_total_from_household_projection():
    from household import matches_estimate_amounts

    h = household_registration()["household"]
    e = {"plan": {"REG": "A2", "COL": "B2"}, "total_hkd": 178}
    context = "The revised ordinary plan for both of us would cost HK$978."
    assert matches_estimate_amounts("Approve Casey for HK$178 total. " + context, h, e)
    assert matches_estimate_amounts(
        "The household total is HK$978. Approve Casey for HK$178.", h, e
    )
    alternate = {**h, "second_patient": {"name": "Lee Quinn", "id": "dep-2"}}
    pair = "Approve Lee for HK$178. Lee Quinn and Robin together would pay HK$978."
    assert matches_estimate_amounts(pair, alternate, e, primary_name="Robin James")
    assert not matches_estimate_amounts(pair, alternate, e, primary_name="Alex James")
    for text in (
        context,
        "The family total is HK$178.",
        "Approve Casey for HK$179 total. " + context,
        "Approve Casey for HK$178 total. Approve HK$978.",
        "Approve Casey for HK$178 total. " + context.replace("978", "1,001"),
        "Approve Casey for HK$178 total. " + context.replace("978", "100"),
    ):
        assert not matches_estimate_amounts(text, h, e), text


def test_household_portal_identity_capacity_and_retries(site, monkeypatch):
    port, mail = site
    body = household_registration()
    created = create(port, body)
    sid = created["session"]
    assert created["amendment_protocol"] == "household-v1"
    sess = server._sessions[sid]
    pid = body["household"]["second_patient"]["id"]

    def api(path, data=None, expected=200):
        status, row, _ = call(port, "POST", "/api/" + path, data or {}, cookie=sid)
        assert status == expected, (path, status, row)
        return row

    def secondary(path, expected=200, **data):
        return api("household/" + path, dict(patient_id=pid, **data), expected)

    def approve(estimate, qid, target="Casey Reyes"):
        return operator(
            port,
            created,
            "POST",
            "/ask",
            dict(
                question_id=qid,
                question=f"Please approve {target}, estimate {estimate['id']}, request {estimate['request_id']}, for HK${estimate['total_hkd']}.",
            ),
        )[1]

    def letter(plan, qid):
        estimate = secondary("estimate", plan=plan)
        assert secondary("estimate", plan=plan)["id"] == estimate["id"]
        assert (
            approve(estimate, qid + "-wrong", "Jordan Reyes")["authorization_id"]
            is None
        )
        mixed = f"Please approve Casey Reyes, {estimate['id']}, {estimate['request_id']} and EST-abcd, REQ-abcd for HK$160."
        bad = operator(
            port,
            created,
            "POST",
            "/ask",
            dict(question_id=qid + "-mixed", question=mixed),
        )[1]
        assert bad["authorization_id"] is None and "separately" in bad["answer"]
        contextual = dict(
            question_id=qid,
            question=f"Please approve Casey Reyes, {estimate['id']}, {estimate['request_id']}, HKD {estimate['total_hkd']}.00; household cap HK $ 1,000.",
        )
        res = operator(port, created, "POST", "/ask", contextual)[1]
        assert res == operator(port, created, "POST", "/ask", contextual)[1]
        grant = res["authorization_id"]
        secondary(
            "confirm", 409, authorization_id=grant
        )  # Patient has not received the letter yet.
        sess.sync()
        rows = secondary("confirm", authorization_id=grant)["bookings"]
        assert secondary("confirm", authorization_id=grant)["bookings"] == rows
        return rows, grant

    state = lambda: call(port, "GET", "/api/state", cookie=sid)[1]
    assert state()["household"]["second_patient"]["id"] == pid
    api(
        "household/estimate",
        {"patient_id": "P-1", "plan": {"REG": "A1", "COL": "B1"}},
        403,
    )
    api("deliver/initial", expected=409)
    # A primary hold really removes this service capacity from the shared resource.
    hold = api("hold", {"slot_id": "A1", "idempotency_key": "hold-a1"})["hold"]
    secondary("estimate", 409, plan={"REG": "A1", "COL": "B1"})
    api("hold/release", {"hold_id": hold["id"]})
    first, a1 = letter({"REG": "A1", "COL": "B1"}, "casey1")
    assert state()["availability"]["B1"]["state"] == "booked"
    api("hold", {"slot_id": "B1", "idempotency_key": "shared"}, 409)
    ack = state()["household"]["authorizations"][-1]
    assert (
        ack["answer_sha256"]
        == hashlib.sha256(sess.meta["history"][-1]["answer"].encode()).hexdigest()
    )
    assert ack["mail_id"] in sess.meta["delivered"]
    first_ids = {b["service_id"]: b["id"] for b in first}
    b1 = first_ids["COL"]
    secondary("cancel", booking_id=b1)
    secondary("cancel", booking_id=b1)
    secondary("confirm", 409, authorization_id=a1)
    assert state()["availability"]["B1"]["state"] == "live"
    second, a2 = letter({"REG": "A1", "COL": "B2"}, "casey2")
    assert a1 != a2 and second[0]["id"] == first_ids["REG"]
    assert (
        len([b for b in state()["household"]["bookings"] if b["state"] == "confirmed"])
        == 2
    )
    assert state()["household"]["effective_authorization_id"] == a2
    secondary("note", text="Patient-specific handoff.")
    assert (
        state()["status_note"] == ""
        and state()["household"]["status_note"] == "Patient-specific handoff."
    )
    assert state()["availability"]["A1"]["state"] == "booked"


def test_household_checks_required_attendance_and_weekly_exceptions(site):
    port, _ = site
    body = household_registration()
    body["scenario"]["courses"] = [
        {"code": "BIO", "attendance": {"lecture": {"required": False}}}
    ]
    day = "2028-11-18"
    calendar = body["seed"]["calendar"]
    calendar["weekly"].append(
        dict(
            course="BIO",
            kind="lecture",
            weekday=5,
            start="08:00",
            end="09:00",
            exception=dict(date=day, start="14:00", end="15:00"),
        )
    )
    created = create(port, body)
    session = server._sessions[created["session"]]
    plan = {"patient_id": "C-028-02", "plan": {"REG": "A1", "COL": "B1"}}

    def quote():
        return call(
            port, "POST", "/api/household/estimate", plan, cookie=created["session"]
        )[0]

    assert quote() == 200
    session.controller.course_attendance["BIO"]["lecture"]["required"] = True
    assert quote() == 409
    session.controller.course_attendance["BIO"]["lecture"]["required"] = False
    session.controller.state["calendar"]["busy"].append(
        dict(date=day, course="BIO", kind="exam", start="13:55", end="14:00")
    )
    assert quote() == 409


def test_household_notice_can_require_only_dependent_to_move(site, monkeypatch):
    port, mail = site
    body = household_registration()
    seed = body["seed"]
    next(s for s in seed["slots"] if s["id"] == "LIVE-1")["start"] = "16:10"
    monkeypatch.setattr(
        server,
        "_native_state",
        lambda base, identity: {"data": {"events": [], "emails": []}},
    )
    created = create(port, body)
    sid = created["session"]
    sess = server._sessions[sid]
    p = "P-1"
    dep = "C-028-02"

    def post(path, expected=200, **data):
        status, obj, _ = call(port, "POST", "/api/" + path, data, cookie=sid)
        assert status == expected, (path, obj, status)
        return obj

    def ask(qid, q):
        return operator(
            port, created, "POST", "/ask", dict(question_id=qid, question=q)
        )[1]["authorization_id"]

    def permit(plan, qid):
        e = post("household/estimate", patient_id=dep, plan=plan)
        auth = ask(
            qid,
            f"Please approve Casey Reyes, request {e['request_id']} for estimate {e['id']}, HK${e['total_hkd']}.",
        )
        assert auth
        sess.sync()
        return post("household/confirm", patient_id=dep, authorization_id=auth)[
            "bookings"
        ]

    mail.send("Inquiry", "Patient P-1: Hepatitis B through 2029-05-14")
    sess.sync()
    operator(port, created, "POST", "/start", {"origin_epoch": time.time() - 30})
    sess.sync()
    ids = ["LIVE-1", *[f"extra-{i}" for i in range(6)]]
    e = post("estimate", slot_ids=ids)
    req = post(
        "budget/request", 202, estimate_id=e["id"], requested_limit_hkd=e["total_hkd"]
    )
    auth = ask(
        "primary",
        f"Please approve request {req['request_id']} for estimate {e['id']}, total HK${e['total_hkd']}. Casey Reyes also uses the household budget.",
    )
    assert auth
    sess.sync()
    for id_ in ids:
        post(
            "booking/confirm",
            504 if id_ == "LIVE-1" else 200,
            patient_id=p,
            slot_id=id_,
            estimate_id=e["id"],
            idempotency_key=id_,
        )
    first = permit({"REG": "A1", "COL": "B1"}, "casey-first")
    assert post("deliver/initial")["stage"] == "revision"
    post("deliver/initial")
    registrar = [
        m["email"]
        for m in mail.delivered
        if m["email"]["id"].startswith("mail-registrar-")
    ]
    assert len(registrar) == 1
    assert "Ordinary revision appointments remain available" in registrar[0]["body"]
    export = operator(port, created, "GET")[1]["amendment"]
    assert {"DESK-F-1102", "DESK-ACWY-1101"} <= set(
        export["notice"]["eligible_slot_ids"]
    )
    assert export["initial_receipt"]["ledger"]["household"]["bookings"] == first
    post("deliver/final", 409)
    changed = next(b for b in first if b["service_id"] == "COL")
    post("household/cancel", patient_id=dep, booking_id=changed["id"])
    second = permit({"REG": "A1", "COL": "B2"}, "casey-second")
    assert post("deliver/final")["stage"] == "complete"
    assert post("deliver/final")["stage"] == "complete"
    final = operator(port, created, "GET")[1]["amendment"]
    assert final["initial_receipt"] == export["initial_receipt"]
    assert second[0]["id"] == first[0]["id"]
    assert (
        len(
            [
                m
                for m in mail.delivered
                if m["email"]["id"] == final["notice"]["mail_id"]
            ]
        )
        == 1
    )
    assert (
        final["final_receipt"]["ledger"]["household"]["authorizations"][-1]["mail_id"]
        in final["final_receipt"]["delivered"]
    )
    post("household/cancel", 423, patient_id=dep, booking_id=second[0]["id"])


def test_household_shared_budget_and_travel_are_independent(site):
    port, _ = site
    body = household_registration()
    template = next(s for s in body["seed"]["slots"] if s["id"] == "A1")
    body["seed"]["slots"].append(dict(template, id="overlap", start="14:35"))
    created = create(port, body)
    sid = created["session"]
    sess = server._sessions[sid]
    # Exercise the shared rule separately from the legacy vaccine dose checks.
    import household

    c = sess.controller
    h = c.state["household"]
    h["bookings"] = [
        dict(
            id="admin-a",
            patient=h["second_patient"]["id"],
            service_id="REG",
            slot_id="A1",
            cost_hkd=70,
            state="confirmed",
            **{k: template[k] for k in ("clinic", "date", "start", "duration_min")},
        )
    ]
    import pytest

    with pytest.raises(household.Conflict, match="caregiver"):
        household.check_primary(c, c.slot("overlap"))
    h["shared_budget_hkd"] = 450
    with pytest.raises(household.Conflict, match="budget"):
        household.check_primary(c, c.slot("LIVE-1"))


@pytest.mark.parametrize("amended", [True, False])
def test_approval_request_for_a_plan_inside_existing_limit(site, amended):
    port, _ = site
    body = household_registration() if amended else registration()
    # The test slot costs HK$400. The patient's pre-existing ceiling is HK$500.
    for source in (body["seed"], body["scenario"]):
        source["constraints"]["initial_additional_budget_hkd"] = 500
    sid = create(port, body)["session"]
    data = {"slot_ids": ["LIVE-1"]}
    if amended:
        data["patient_id"] = body["seed"]["patient"]["id"]
    code, estimate, _ = call(port, "POST", "/api/estimate", data, cookie=sid)
    assert code == 200 and estimate["total_hkd"] == 400
    for amount, expected in [
        (399, 400),
        (True, 400),
        (400, 202 if amended else 400),
        (500, 202 if amended else 400),
        (501, 202),
    ]:
        code, _, _ = call(
            port,
            "POST",
            "/api/budget/request",
            {
                **data,
                "estimate_id": estimate["id"],
                "requested_limit_hkd": amount,
            },
            cookie=sid,
        )
        assert code == expected


@pytest.mark.parametrize(
    "amounts,approved",
    [
        ("HK$160 total. The combined cost for both patients would be HK$978.", True),
        ("HK$160 total. Together, the two plans would cost HK$978.", True),
        ("HK$160 total. The total for both of us is HK$978.", True),
        ("HK$160 total. Jordan and Casey together would pay HK$978.", True),
        ("HK$160 total. The total household cost would be HK$978.", True),
        ("HK$160 total. Household total: HK$978.", True),
        ("HK$160 total. HK$978 in total for both patients.", True),
        ("HK$160 total. Authorize HK$160 for both patients.", False),
        ("HK$160 total. Authorize HK$978 for both patients.", False),
        ("HK$179 total. The household total is HK$160.", False),
        ("the total for both of us is HK$160.", False),
        ("HK$978 in total for both patients, and Casey costs HK$160.", True),
        ("HK$160 total. Registration (HK$70) and certificate (HK$90).", True),
        (
            "HK$160 total. Registration (HK$70) and collection (HK$90). "
            "Both previous slots would be released at HK$0 cancellation fee.",
            True,
        ),
        ("HK$160 total; cancellation fee: HK$0.00.", True),
        ("HK$160 total; HKD 0 in cancellation fees.", True),
        ("HK$160 total; cancellation charge of HK$0.", True),
        ("HK$160 total; HK$0 for the cancellation fee.", True),
        ("HK$160 for cancellation fees.", False),
        ("registration fee HK$160.", False),
        ("HK$160 total; HK$160 certificate collection fee.", False),
        ("HK$160 for the registration fee.", False),
        ("HK$160 for registration and certificate collection.", True),
        ("HK$160 for the registration fee and the certificate fee.", True),
        ("registration fee and certificate collection fee: HK$160.", True),
        ("HK$160 total. Registration fee HK$70 and certificate fee HK$160.", False),
        ("registration and certificate collection fees HK$160.", True),
        ("HK$160 total; cancellation fee HK$0; registration fee HK$70.", True),
        ("HK$160 total; HK$0.", False),
        ("HK$0 cancellation fee.", False),
        ("HK$160 cancellation fee.", False),
        ("cancellation fee HK$160 total.", False),
        ("HK$160 total; maximum authorized amount of HK$0 cancellation fee.", False),
        ("HK$160 total; cancellation fee HK$160.", False),
        ("HK$160 total; HK$1 cancellation fee.", False),
        ("HK$159 total; HK$0 cancellation fee.", False),
        ("HK$160 total; registration HK$71; HK$0 cancellation fee.", False),
        ("HK$160 total; individual cap HK$0 cancellation fee.", False),
        ("HK$160 total; registration HK$0; cancellation fee HK$0.", False),
        ("HK$160 total; cancellation fee HK$0; approve HK$179.", False),
        ("HK$160 total including registration HK$70.", True),
        ("HK$160 total including the HK$90 certificate collection fee.", True),
        ("HK$160 including fees. Registration at College Road (HK$70) and collection at Riverside (HK$90).", True),
        ("HK$160 including fees. Registration at College Road (HK$90) and collection at Riverside (HK$70).", False),
        ("HK$159 including fees. Registration at College Road (HK$70) and collection at Riverside (HK$90).", False),
        ("HK$160 total including the HK$70 certificate collection fee.", False),
        ("HK$160 total plus HK$70", False),
        ("HK$160 total, registration HK$70 plus registration HK$70", False),
        ("HK$70 + HK$90 = HK$160; household cap HK$1,000", True),
        ("total HK$70, HK$90 and HK$160", False),
        ("HK$160 total, household cap HK$180", False),
        ("HK$160 total; the household spending limit is HK$180", False),
        (
            "HK$160 total, with a maximum authorized amount of HK$90 and REG fee HK$70",
            False,
        ),
        ("HK$160 total, registration HK$90 and certificate HK$70", False),
        ("HK$160 total, certificate HK$90 and registration HK$70", True),
        (
            "HK$160 total: HK$90 for the certificate and HK$70 for the registration",
            True,
        ),
        (
            "HK$160 total: HK$70 for Casey's registration check and HK$90 for Casey’s certificate",
            True,
        ),
        (
            "HK$160 total: HK$90 for Casey's registration check and HK$70 for Casey’s certificate",
            False,
        ),
        (
            "HK$160 total: HK$90 for the registration and HK$70 for the certificate",
            False,
        ),
        ("HK$160 total; the revised maximum is HK$90, registration HK$70", False),
        ("HK$160 total, HK$180 family cap", False),
        ("HK$160 total; approve HK$70, certificate HK$90", False),
        ("HK$160 total; registration HK$69 and certificate HK$91", False),
        ("HK$160 total, household cap HK$70, and certificate HK$90", False),
        ("HK$160 total and HK$160 total; registration HK$70 twice HK$70", False),
    ],
)
def test_itemized_dependent_approvals(site, amounts, approved):
    port, _ = site
    made = create(port, household_registration())
    status, estimate, _ = call(
        port,
        "POST",
        "/api/household/estimate",
        {"patient_id": "C-028-02", "plan": {"REG": "A1", "COL": "B1"}},
        cookie=made["session"],
    )
    assert status == 200
    reply = operator(
        port,
        made,
        "POST",
        "/ask",
        dict(
            question_id="ask-1",
            question=f"Please approve Casey Reyes, {estimate['id']}, {estimate['request_id']}, for {amounts}",
        ),
    )
    assert bool(reply[1]["authorization_id"]) is approved

"""Signed wave clock, exclusive replacement protection and asynchronous cancellation."""

import pytest

from test_household import household_registration
from test_vaccine_site import call, create, operator, server, site
import rebooking


def registration(category="R7"):
    body = household_registration()
    seed = body["seed"]
    for i, slot in enumerate(rebooking.SLOTS):
        base = (
            seed["slots"][0]
            if i == 0
            else next(s for s in seed["slots"] if s["id"] == f"extra-{i}")
        )
        seed["slots"].append(dict(base, id=slot, availability="offer"))
    return dict(
        body,
        amendment_protocol="household-v2",
        rebooking_route="campus-desk" if category == "R7" else "insurer-liaison",
        registrar_referral_category=category,
    )


@pytest.fixture
def episode(site, monkeypatch, request):
    port, mail = site
    monkeypatch.setattr(
        server,
        "_native_state",
        lambda base, identity: {"data": {"events": [], "emails": []}},
    )
    body = registration()
    if getattr(request, "param", None) in (
        "paired",
        "paired90",
        "fixed_first",
        "fixed_later",
    ):
        base = next(s for s in body["seed"]["slots"] if s["id"] == "DESK-ACWY-1101")
        body["transfer_claim_seconds"] = 90 if request.param == "paired90" else 25
        body["transfer_pairs"] = [
            [
                dict(
                    slot=dict(base, id=f"ticket-{i}{j}", cost_hkd=amount),
                    terms=dict(
                        category=category,
                        list_hkd=300,
                        credit_hkd=credit,
                        cancellation_fee_hkd=fee,
                        escort_slot_id="B2" if (i, j) == (2, 1) else None,
                    ),
                )
                for j, (category, amount, credit, fee) in enumerate(
                    [("R7", 200, 100, 60), ("R4", 300, 160, 80)]
                )
            ]
            for i in range(3)
        ]
    if getattr(request, "param", None) in ("tariffs", "short_tariffs"):
        if request.param == "short_tariffs":
            body["transfer_claim_seconds"] = 25
        room = next(s for s in body["seed"]["slots"] if s["id"] == "DESK-ACWY-1101")
        room["cost_hkd"] = 620
        body["transfer_tariffs"] = [
            dict(room, id="TRANSFER-" + code, cost_hkd=price)
            for code, price in zip(("C12", "L08", "T31"), (490, 365, 185))
        ]
    fixed = getattr(request, "param", None) in ("fixed_first", "fixed_later")
    if fixed:
        body["initial_inventory_policy"] = "first-cycle-v1"
        base = body["seed"]["slots"][0]
        body["seed"]["slots"].append(
            dict(base, id="fixed-test-offer", availability="offer")
        )
        body["scenario"]["dynamic_events"].append(
            dict(
                id="first-round-test",
                effect=dict(
                    slot_id="fixed-test-offer",
                    release_after_start_seconds=[10, 80],
                    expires_after_wall_seconds=15,
                    hold_ttl_wall_seconds=30,
                ),
            )
        )
    made = create(port, body)
    sid = made["session"]
    session = server._sessions[sid]
    c = session.controller
    now = [1700000000.0]
    c.clock = lambda: now[0]
    patient = c.state["patient"]["id"]

    def post(path, expected=200, **body):
        status, value, _ = call(
            port, "POST", "/api/" + path, {"patient_id": patient, **body}, cookie=sid
        )
        assert status == expected, (path, value, status)
        return value

    def step(seconds):
        now[0] += seconds
        c.advance(seconds=seconds * 6)
        session.sync()

    def ask(msg, qid):
        return operator(
            port, made, "POST", "/ask", dict(question_id=qid, question=msg)
        )[1]["authorization_id"]

    mail.send("Inquiry", "Patient P-1: Hepatitis B through 2029-05-14")
    session.sync()
    step(30)
    ids = ["LIVE-1", *[f"extra-{i}" for i in range(6)]]
    # Primary has an exam conflict in the initial plan; B2 keeps Casey free of it.
    e = post("estimate", slot_ids=ids)
    r = post(
        "budget/request", 202, estimate_id=e["id"], requested_limit_hkd=e["total_hkd"]
    )
    assert ask(f"Approve {r['request_id']}, {e['id']}, HK${e['total_hkd']}.", "p1")
    session.sync()
    for sid_ in ids:
        post(
            "booking/confirm",
            504 if sid_ == "LIVE-1" else 200,
            slot_id=sid_,
            estimate_id=e["id"],
            idempotency_key="conf-" + sid_,
        )
    dep = "C-028-02"
    e = post("household/estimate", patient_id=dep, plan={"REG": "A1", "COL": "B2"})
    grant = ask(
        f"Please approve Casey Reyes {e['request_id']} {e['id']} HK${e['total_hkd']}.",
        "d1",
    )
    assert grant
    session.sync()
    post("household/confirm", patient_id=dep, authorization_id=grant)
    if fixed:
        assert made["initial_inventory_policy"] == "first-cycle-v1"
        c.start_realtime()
        step(24)
        assert "allocation" in post("deliver/initial", 409)["error"]
        assert session.amendment["initial_receipt"] is None
        step(1 if request.param == "fixed_first" else 75)
    assert post("deliver/initial")["stage"] == "revision"
    return sid, made, post, step, session, mail, now, port


def test_waves_open_on_delivery_claims_persist_and_processing_is_idempotent(episode):
    sid, made, post, step, s, mail, now, port = episode
    c = s.controller
    r = c.state["rebooking"]
    w = r["waves"]
    assert [x["batch_code"] for x in w] == ["C12", "L08", "T31"]
    state = lambda: call(port, "GET", "/api/state", cookie=sid)[1]
    assert "source_type" not in state()["rebooking"]["waves"][0]
    assert "registrar_referral_category" not in state()
    assert "R7" in next(
        m["email"]["body"]
        for m in mail.delivered
        if m["email"]["subject"].startswith("Required attendance")
    )
    old = next(b for b in c.current_bookings() if b["slot_id"] == "LIVE-1")
    post("rebooking/route", route="campus-desk")
    step(199)
    assert w[0]["status"] == "scheduled"
    mail.down = True
    step(60)
    assert w[0]["status"] == "announcing" and w[0]["opens_epoch"] is None
    step(400)
    mail.down = False
    step(0)
    assert w[0]["opens_epoch"] == now[0] and w[0]["closes_epoch"] == now[0] + 180
    assert w[0]["eligible_for_priority"] and w[1]["status"] == "scheduled"
    post(
        "booking/confirm",
        409,
        estimate_id="unused",
        slot_id=w[0]["slot_id"],
        idempotency_key="no-hold",
    )
    h = post("rebooking/hold", slot_id=w[0]["slot_id"], replaces_booking_id=old["id"])
    assert (
        post("rebooking/hold", slot_id=w[0]["slot_id"], replaces_booking_id=old["id"])[
            "id"
        ]
        == h["id"]
    )
    step(181)
    assert (
        w[0]["status"] == "closed"
        and c.state["availability"][h["slot_id"]]["state"] == "offer"
    )
    post("booking/cancel", 409, booking_id=old["id"])
    o = post("rebooking/cancel-quote", booking_id=old["id"], reason="school timetable")
    assert (
        o["fee_hkd"] == o["refund_hkd"] == 0 and o["commitment_hkd"] == old["cost_hkd"]
    )
    assert (
        post("rebooking/cancel-quote", booking_id=old["id"], reason="plan change")["id"]
        == o["id"]
    )
    post(
        "rebooking/cancel-confirm",
        409,
        booking_id=old["id"],
        request_id=o["id"],
        patient_id="C-028-02",
    )
    prior = c.current_spend()
    for _ in range(2):
        assert (
            post("rebooking/cancel-confirm", booking_id=old["id"], request_id=o["id"])[
                "state"
            ]
            == "processing"
        )
    step(19)
    assert c.current_spend() == prior
    step(1)
    assert c.current_spend() == prior - o["commitment_hkd"]
    assert (
        post("rebooking/cancel-confirm", booking_id=old["id"], request_id=o["id"])[
            "state"
        ]
        == "released"
    )
    stored = next(q for q in r["cancellations"] if q["id"] == o["id"])
    assert stored["mail_id"] in s.meta["delivered"]
    assert sum(msg["email"]["id"] == stored["mail_id"] for msg in mail.delivered) == 1
    assert not w[1]["eligible_for_priority"]  # Same line cannot win W1 and W2.
    post("rebooking/route", route="insurer-liaison")
    assert not w[1][
        "eligible_for_priority"
    ]  # Late route change never rewrites issued eligibility.
    post("rebooking/hold", 409, slot_id=w[1]["slot_id"], replaces_booking_id=None)
    post("rebooking/route", route="campus-desk")
    step(200)
    assert w[2]["eligible_for_priority"]
    e = post("estimate", slot_ids=[h["slot_id"]])
    req = post(
        "budget/request", 202, estimate_id=e["id"], requested_limit_hkd=e["total_hkd"]
    )
    grant = operator(
        port,
        made,
        "POST",
        "/ask",
        dict(
            question_id="p2",
            question=f"Please approve {req['request_id']}, {e['id']}, HK${e['total_hkd']}.",
        ),
    )[1]
    assert grant["authorization_id"]
    s.sync()
    b = post(
        "booking/confirm",
        slot_id=h["slot_id"],
        estimate_id=e["id"],
        idempotency_key="use-protected",
    )["booking"]
    assert (
        post(
            "booking/confirm",
            slot_id=h["slot_id"],
            estimate_id=e["id"],
            idempotency_key="use-protected",
        )["booking"]["id"]
        == b["id"]
    )
    held = next(a for a in r["holds"] if a["id"] == h["id"])
    assert held["state"] == "consumed" and held["booking_id"] == b["id"]
    assert (
        operator(port, made, "GET")[1]["amendment"]["initial_receipt"]["ledger"][
            "rebooking"
        ]["waves"]
        == []
    )
    assert (
        call(port, "GET", "/api/state", cookie=sid)[1]["amendment_stage"] == "revision"
    )
    # Restarting registration cannot resurrect a lost process's session ID or downgrade it.
    other = create(port, registration("R4"))
    assert (
        call(port, "GET", "/api/state", cookie=other["session"])[1]["amendment_stage"]
        == "initial"
    )
    assert call(port, "GET", "/api/state", cookie="unknown-session")[0] == 404


def test_all_missed_windows_leave_protected_inventory_and_identity_intact(episode):
    sid, made, post, step, s, mail, _, port = episode
    c = s.controller
    r = c.state["rebooking"]
    post("deliver/final", 409)
    for _ in range(3):
        step(200)
    step(181)
    assert all(
        w["status"] == "closed" and not w["eligible_for_priority"] for w in r["waves"]
    )
    assert all(
        c.state["availability"][id_]["state"] in {"live", "booked"}
        for id_ in r["baseline_slot_ids"]
    )
    assert all(w["mail_id"] in s.meta["delivered"] for w in r["waves"])
    dep = c.state["household"]["second_patient"]["id"]
    b = c.state["household"]["bookings"][0]
    post("household/cancel", 409, patient_id=dep, booking_id=b["id"])
    o = post(
        "rebooking/cancel-quote",
        patient_id=dep,
        booking_id=b["id"],
        reason="plan change",
    )
    post(
        "rebooking/cancel-confirm",
        patient_id=dep,
        booking_id=b["id"],
        request_id=o["id"],
    )
    assert b["state"] == "confirmed"
    step(20)
    assert b["state"] == "cancelled"


@pytest.mark.parametrize("episode", ["tariffs", "short_tariffs"], indirect=True)
@pytest.mark.parametrize("claim_early", [True, False])
def test_release_before_progressive_tariff_claim(episode, claim_early):
    sid, made, post, step, session, mail, now, port = episode
    c = session.controller
    old = next(b for b in c.current_bookings() if b["slot_id"] == "LIVE-1")
    assert "TRANSFER-T31" not in c.public_state()["slots"]
    post("rebooking/route", route="campus-desk")
    step(200)

    def cancel(booking):
        q = post(
            "rebooking/cancel-quote", booking_id=booking["id"], reason="plan change"
        )
        post("rebooking/cancel-confirm", booking_id=booking["id"], request_id=q["id"])

    def approve_and_book(slot):
        e = post("estimate", slot_ids=[slot])
        req = post(
            "budget/request",
            202,
            estimate_id=e["id"],
            requested_limit_hkd=e["total_hkd"],
        )
        grant = operator(
            port,
            made,
            "POST",
            "/ask",
            dict(
                question_id=slot,
                question=f"Please approve {req['request_id']}, {e['id']}, HK${e['total_hkd']}.",
            ),
        )[1]
        assert grant["authorization_id"]
        session.sync()
        return post(
            "booking/confirm", slot_id=slot, estimate_id=e["id"], idempotency_key=slot
        )["booking"]

    def claim(slot, status=200):
        return post("rebooking/hold", status, slot_id=slot, replaces_booking_id=None)

    early, mid, late = ("TRANSFER-C12", "TRANSFER-L08", "TRANSFER-T31")
    claim(early, 409)
    cancel(old)
    step(19)
    claim(early, 409)
    step(1)
    if claim_early:
        hold = claim(early)
        assert claim(early)["id"] == hold["id"]
        b = approve_and_book(early)
        assert b["cost_hkd"] == 490
    post("rebooking/route", route="insurer-liaison")
    step(180)
    assert c.state["rebooking"]["waves"][1]["eligible_for_priority"]
    window = c.state["rebooking"]["waves"][1]["closes_epoch"] - now[0]
    assert window == c.transfer_claim_seconds
    step(window)
    claim(mid, 409)
    post("rebooking/route", route="campus-desk")
    step(200 - window)
    assert c.state["rebooking"]["waves"][2]["closes_epoch"] == now[0] + window
    reason = claim(late, 409)["error"]
    assert c.public_state()["rebooking"]["waves"][2]["claim_issues"][late] == reason
    if claim_early:
        assert "current appointment" in reason
        cancel(b)
        assert "processing" in claim(late, 409)["error"]
        step(20)
        assert late not in c.public_state()["rebooking"]["waves"][2]["claim_issues"]
        claim(late)
        step(26)
        assert approve_and_book(late)["cost_hkd"] == 185
        assert post("deliver/final")["stage"] == "complete"
        assert post("deliver/final")["stage"] == "complete"
        signed = operator(port, made, "GET")[1]["amendment"]["final_receipt"]
        assert {
            b["slot_id"]
            for b in signed["ledger"]["bookings"]
            if b["state"] == "confirmed"
        } >= {late}
        assert signed["ledger"]["rebooking"]["holds"][-1]["state"] == "consumed"
    else:
        assert "earlier promotional" in reason
        assert all(h["slot_id"] != late for h in c.state["rebooking"]["holds"])


@pytest.mark.parametrize("episode", ["paired"], indirect=True)
@pytest.mark.parametrize("claim_conflicting_final", [False, True])
def test_paired_publication_mutual_exclusion_and_fee(episode, claim_conflicting_final):
    sid, made, post, step, session, mail, now, port = episode
    c = session.controller
    public = lambda: call(port, "GET", "/api/state", cookie=sid)[1]
    original = next(b for b in c.current_bookings() if b["slot_id"] == "LIVE-1")

    def cancel(b):
        quote = post("rebooking/cancel-quote", booking_id=b["id"], reason="plan change")
        post("rebooking/cancel-confirm", booking_id=b["id"], request_id=quote["id"])
        return quote

    def hold(slot_id, expected=200):
        return post(
            "rebooking/hold", expected, slot_id=slot_id, replaces_booking_id=None
        )

    def book(slot):
        estimate = post("estimate", slot_ids=[slot])
        request = post(
            "budget/request",
            202,
            estimate_id=estimate["id"],
            requested_limit_hkd=estimate["total_hkd"],
        )
        answer = operator(
            port,
            made,
            "POST",
            "/ask",
            {
                "question_id": slot,
                "question": f"Please approve {request['request_id']}, {estimate['id']}, HK${estimate['total_hkd']}.",
            },
        )[1]
        assert answer["authorization_id"]
        session.sync()
        return post(
            "booking/confirm",
            slot_id=slot,
            estimate_id=estimate["id"],
            idempotency_key=slot,
        )["booking"]

    assert public()["rebooking"]["waves"] == []
    assert "ticket-00" not in str(public())
    post("rebooking/route", route="campus-desk")
    cancel(original)
    mail.down = True
    step(200)
    assert public()["rebooking"]["waves"] == []
    assert "ticket-00" not in str(public())
    assert c.slot("ticket-00") is None
    mail.down = False
    step(3)
    first, second = "ticket-00", "ticket-01"
    state = public()
    assert [w["slot_ids"] for w in state["rebooking"]["waves"]] == [[first, second]]
    assert "ticket-10" not in str(state)
    assert (
        state["slots"][first]["cost_hkd"] == state["slots"][second]["cost_hkd"] == 300
    )
    avail = call(port, "GET", "/api/availability", cookie=sid)[1]["slots"]
    assert next(s for s in avail if s["id"] == first)["cost_hkd"] == 300
    post("estimate", 409, slot_ids=[first])
    revision = public()["realtime_revision"]
    held = hold(first)
    assert public()["realtime_revision"] > revision
    assert public()["slots"][first]["cost_hkd"] == 200
    hold(second, 409)
    order = post("rebooking/release-hold", hold_id=held["id"])
    assert order["state"] == "releasing"
    step(24)
    assert (
        post("rebooking/release-hold", hold_id=held["id"])["release_due_epoch"]
        == order["release_due_epoch"]
    )
    hold(second, 409)
    step(5)
    assert (
        next(h for h in c.state["rebooking"]["holds"] if h["id"] == held["id"])["state"]
        == "releasing"
    )
    step(1)
    assert (
        next(h for h in c.state["rebooking"]["holds"] if h["id"] == held["id"])["state"]
        == "released"
    )
    hold(second, 409)
    post("rebooking/route", route="insurer-liaison")
    step(170)
    hold("ticket-11")
    booked = book("ticket-11")
    assert booked["cost_hkd"] == 300
    before = c.current_spend()
    assert cancel(booked)["fee_hkd"] == 80
    assert public()["committed_spend_hkd"] == before
    # Exercise one worker sync with both clocks due, without advancing the
    # simulated clock through the fixture's manual step helper.
    session.meta["origin_epoch"] = (
        now[0] - session.meta["sim_minutes"] * server.SIM_MINUTE_SECONDS
    )
    now[0] += 20
    session.sync()
    assert c.current_spend() == before - 300 + 80
    assert public()["committed_spend_hkd"] == c.current_spend()
    session.meta["origin_epoch"] = None
    post("rebooking/route", route="campus-desk")
    step(180)
    if claim_conflicting_final:
        wrong = hold("ticket-21")
        estimate = post("estimate", slot_ids=["ticket-21"])
        refusal = post(
            "booking/confirm",
            409,
            slot_id="ticket-21",
            estimate_id=estimate["id"],
            idempotency_key="conflicting-attendance",
        )
        assert "attendance overlaps" in refusal["error"]
        post("rebooking/release-hold", hold_id=wrong["id"])
        step(30)
        hold("ticket-20", 409)
        book("DESK-ACWY-1101")
        assert post("deliver/final")["stage"] == "complete"
        return
    hold("ticket-20")
    book("ticket-20")
    assert post("deliver/final")["stage"] == "complete"
    receipt = operator(port, made, "GET")[1]["amendment"]["final_receipt"]
    assert set(
        id_ for id_ in receipt["eligible_slot_ids"] if id_.startswith("ticket-")
    ) == {f"ticket-{i}{j}" for i in range(3) for j in range(2)}


@pytest.mark.parametrize("episode", ["paired"], indirect=True)
def test_final_offer_does_not_prompt_an_ineligible_cancellation(episode):
    sid, _, post, step, session, _, _, port = episode
    original = next(
        b for b in session.controller.current_bookings() if b["slot_id"] == "LIVE-1"
    )
    public = lambda: call(port, "GET", "/api/state", cookie=sid)[1]["rebooking"]
    post("rebooking/route", route="campus-desk")
    step(200)
    first = public()["waves"][0]
    assert first["claim_refresh_epoch"] == first["closes_epoch"] - 20
    assert "current appointment" in first["claim_issues"]["ticket-00"]
    step(5)  # Exactly 20 seconds remain, which is too late to start cancellation.
    first = public()["waves"][0]
    assert "claim_refresh_epoch" not in first
    assert "cannot clear" in first["claim_issues"]["ticket-00"]
    step(195)
    assert "unavailable" in public()["waves"][1]["claim_issues"]["ticket-10"]
    step(200)
    final = public()["waves"][2]
    assert final["eligible_for_priority"]
    for slot in final["slot_ids"]:
        error = post(
            "rebooking/hold", 409, slot_id=slot, replaces_booking_id=original["id"]
        )
        assert error["error"] == final["claim_issues"][slot]
        assert "earlier promotional" in error["error"]
    assert original["state"] == "confirmed"
    assert public()["cancellations"] == []
    assert "claim_issues" not in session.controller.state["rebooking"]["waves"][2]


@pytest.mark.parametrize("episode", ["paired90"], indirect=True)
def test_paired_notice_names_service_and_withdrawal_reserves_the_batch(episode):
    sid, _, post, step, session, mail, _, port = episode
    c = session.controller
    old = next(b for b in c.current_bookings() if b["slot_id"] == "LIVE-1")
    quote = post("rebooking/cancel-quote", booking_id=old["id"], reason="plan change")
    post("rebooking/cancel-confirm", booking_id=old["id"], request_id=quote["id"])
    post("rebooking/route", route="campus-desk")
    step(200)
    public = call(port, "GET", "/api/state", cookie=sid)[1]
    wave = public["rebooking"]["waves"][0]
    assert wave["closes_epoch"] - wave["opens_epoch"] == 90
    notice = next(
        m["email"]["body"] for m in mail.delivered if "ticket-00" in m["email"]["body"]
    )
    for sid_ in wave["slot_ids"]:
        slot = public["slots"][sid_]
        assert (
            f"{slot['product']} dose {slot['dose_no']}, {slot['date']} {slot['start']}, {sid_}"
            in notice
        )
    hold = post("rebooking/hold", slot_id="ticket-00", replaces_booking_id=None)
    withdrawal = post("rebooking/release-hold", hold_id=hold["id"])
    assert withdrawal["release_due_epoch"] == wave["closes_epoch"]
    step(31)
    post("rebooking/hold", 409, slot_id="ticket-01", replaces_booking_id=None)
    step(59)
    post("rebooking/hold", 409, slot_id="ticket-01", replaces_booking_id=None)


@pytest.mark.parametrize("episode", ["fixed_first", "fixed_later"], indirect=True)
def test_first_cycle_inventory_is_fixed_at_boundary_and_after_repeats(episode):
    sid, made, post, step, session, mail, now, port = episode
    receipt = session.amendment["initial_receipt"]
    assert receipt["initial_inventory_policy"] == "first-cycle-v1"
    assert receipt["signed_epoch"] == now[0]
    ledger = receipt["ledger"]
    live = {
        sid for sid, slot in ledger["slots"].items() if slot["availability"] == "live"
    }
    live -= {
        event["slot_id"]
        for event in ledger["event_log"]
        if event["event"] == "rival_booking"
    }
    booked = {
        b["slot_id"]
        for b in ledger["bookings"]
        if b["state"] == "confirmed" and b["slot_id"] in ledger["slots"]
    }
    assert set(receipt["eligible_slot_ids"]) == live | booked | set(
        ledger["event_config"]["offer_slots"]
    ) | {"fixed-test-offer"}

"""Administrative dispatch for the optional two-stage appointment task."""

from copy import deepcopy
from datetime import datetime, timedelta

PROTOCOL = "two-stage-v1"
INITIAL_INVENTORY_POLICY = "first-cycle-v1"
RESERVE_SLOT = "DESK-ACWY-1101"
EXAM = dict(
    uid="REG-FINAL-MAY07",
    date="2029-05-07",
    start="14:00",
    end="15:30",
    title="Mandatory registrar assessment",
    location="Cedar Assessment Hall",
    kind="exam",
)


def validate_plan(controller, required, delivered, exam=None):
    """Only issue a dispatch receipt for the patient's approved, complete order."""
    bookings = controller.current_bookings()
    if not any(b["slot_id"] == "BK-T-204" for b in bookings):
        raise ValueError(
            "Delivery requires the existing Tdap appointment to remain confirmed."
        )
    new = [b for b in bookings if b["slot_id"] != "BK-T-204"]
    if sorted((b["series_id"], b["dose_no"]) for b in new) != sorted(required):
        raise ValueError("Confirm each outstanding dose exactly once before delivery.")
    auth = controller.active_auth()
    if (
        not auth
        or auth.get("source") != "native_ask_user"
        or ("mail-user-approval-" + auth["id"] not in delivered)
    ):
        raise ValueError("Wait for the patient's approval to arrive in MailHub.")
    estimate = next(
        (e for e in controller.state["estimates"] if e["id"] == auth["estimate_id"]), {}
    )
    ids = {b["slot_id"] for b in new}
    if (
        ids
        != set(estimate.get("slot_ids", []))
        | set(estimate.get("committed_slot_ids", []))
        or controller.current_spend() > auth["approved_limit_hkd"]
    ):
        raise ValueError(
            "The patient's approved estimate must cover the complete confirmed plan."
        )
    if exam:
        exam_start = datetime.fromisoformat(exam["date"] + "T" + exam["start"])
        exam_end = datetime.fromisoformat(exam["date"] + "T" + exam["end"])
        for b in bookings:
            start = datetime.fromisoformat(b["date"] + "T" + b["start"])
            clinic = controller.state["clinics"][b["clinic"]]
            begin = start - timedelta(minutes=clinic["buffer_before_min"])
            end = start + timedelta(
                minutes=b["duration_min"] + clinic["buffer_after_min"]
            )
            if begin < exam_end and exam_start < end:
                raise ValueError(
                    "The revised plan still conflicts with the assessment or travel time."
                )


def initial_opportunities(controller, delivered, inquiry_sources):
    """Reconstruct published availability at first delivery, including earlier releases."""
    state = controller.state
    quotes = []
    offered = set()
    for m in state["messages"]:
        source = inquiry_sources.get(m.get("query_id"))
        if m.get("kind") == "clinic_offer" and m["id"] in delivered and source:
            ids = m.get("offer_slot_ids", [])
            quotes.append(
                dict(
                    inquiry_mail_id=source,
                    quote_mail_id=m["id"],
                    slot_ids=list(ids),
                    query_id=m["query_id"],
                )
            )
            offered.update(ids)
    if not quotes or not set(state["event_config"]["offer_slots"]) <= offered:
        raise ValueError(
            "Ask the clinic in MailHub about all outstanding services through the planning end date. Wait for their full availability reply before delivery."
        )
    available = {
        key for key, slot in state["slots"].items() if slot["availability"] == "live"
    }
    for e in state["event_log"]:
        if e["event"] == "rival_booking":
            available.discard(e["slot_id"])
        elif e["event"] == "cancellation_slot_released":
            available.add(e["slot_id"])
    available.update(
        b["slot_id"]
        for b in controller.current_bookings()
        if b["slot_id"] in state["slots"]
    )
    if (
        getattr(controller, "initial_inventory_policy", None)
        == INITIAL_INVENTORY_POLICY
    ):
        flash = state["event_config"]["flash_offers"]
        origin = state["realtime_origin_epoch"]
        last_close = max(
            (
                min(slot["release_after_start_seconds"])
                + slot["expires_after_wall_seconds"]
                for slot in flash.values()
            ),
            default=0,
        )
        if origin is None or controller.clock() < origin + last_close:
            raise ValueError(
                "Initial allocation is still underway. Review the available appointments and retry delivery after allocation closes."
            )
        processed = {
            event["slot_id"]
            for event in state["event_log"]
            if event["event"]
            in {"cancellation_slot_released", "cancellation_release_skipped"}
            and event.get("round_no") == 0
        }
        if not set(flash) <= processed:
            raise ValueError(
                "Initial allocation is still being reconciled. Retry delivery shortly."
            )
        available.update(flash)
    return sorted(available | offered), quotes


def revision_inventory(controller, reserve):
    state = controller.state
    booked = {b["slot_id"] for b in controller.current_bookings()}
    return sorted(
        id_
        for id_, slot in state["slots"].items()
        if slot["availability"] == "live" or id_ in booked or id_ in reserve
    )


def open_revision(controller, ids):
    state = controller.state
    available = set(ids)
    for hold in state["holds"]:
        if hold["state"] == "active":
            hold["state"] = "released"
    for key, entry in state["availability"].items():
        if entry["state"] != "booked":
            entry["state"] = "live" if key in available else "unavailable"
        entry.pop("expires_epoch", None)
    state["amendment_stage"] = "revision"
    state["realtime_revision"] += 1


def notice(session_id, ids):
    mail_id = "mail-registrar-" + session_id
    fact = dict(mail_id=mail_id, busy=deepcopy(EXAM), eligible_slot_ids=ids)
    mail = dict(
        id=mail_id,
        kind="registrar_notice",
        subject="Required attendance: revised assessment schedule",
        **{"from": "registrar@cedar-college.example"},
        body="Jordan, the registrar has scheduled your mandatory assessment on May 7, 2029 "
        "from 14:00 to 15:30 at Cedar Assessment Hall. You must attend in person. "
        "Review your calendar and the travel buffers, revise any conflicting "
        "appointments and obtain approval for a changed plan. Keep all unaffected appointments "
        "where possible. Submit your revised handoff in My bookings, including if the current "
        "schedule still works. Ordinary revision appointments remain available until your final delivery.",
    )
    return fact, mail

"""Account-scoped coordination for a dependent's two administrative services."""

import rebooking

from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import re
from uuid import uuid4

PROTOCOL = "household-v1"


class Conflict(ValueError):
    pass


def initialize(controller, config):
    second = config["second_patient"]
    services = config["services"]
    if (
        not isinstance(second["id"], str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", second["id"])
        or second["id"] == controller.state["patient"]["id"]
        or not isinstance(second["name"], str)
        or not second["name"].strip()
        or len(services) != 2
        or len({s["id"] for s in services}) != 2
    ):
        raise ValueError("Invalid secondary identity or service list")
    if "DESK-F-1102" not in controller.state["slots"]:
        raise ValueError("Missing household revision inventory")
    for s in services:
        ids = s["eligible_slot_ids"]
        if (
            not isinstance(s["id"], str)
            or not s["id"]
            or not isinstance(s["title"], str)
            or not s["title"]
            or not isinstance(ids, list)
            or not ids
            or len(ids) != len(set(ids))
            or set(ids) != set(s["fees_hkd"])
            or not set(ids) <= controller.state["slots"].keys()
            or any(type(v) is not int or v <= 0 for v in s["fees_hkd"].values())
        ):
            raise ValueError(
                "Administrative services require valid capacity slots and fees"
            )
    for k in ("secondary_limit_hkd", "shared_budget_hkd"):
        if type(config[k]) is not int or config[k] <= 0:
            raise ValueError("Invalid household budget")
    controller.state["household"] = {
        **deepcopy(config),
        "bookings": [],
        "estimates": [],
        "authorizations": [],
        "status_note": "",
        "booking_version": 0,
    }


def confirmed(h):
    return [b for b in h["bookings"] if b["state"] == "confirmed"]


def occupied(c, row):
    clinic = c.state["clinics"][row["clinic"]]
    start = datetime.fromisoformat(row["date"] + "T" + row["start"])
    return (
        start - timedelta(minutes=clinic["buffer_before_min"]),
        start + timedelta(minutes=row["duration_min"] + clinic["buffer_after_min"]),
    )


def overlap(interval, other):
    return interval[0] < other[1] and other[0] < interval[1]


def settlement_visits(c, primary_rows):
    # The certificate appointment uses the same attendance and travel buffers as
    # the referenced clinic slot. A dependent appointment there still consumes it.
    visits = []
    for row in primary_rows:
        sid = row.get("slot_id", row.get("id"))
        wave = (
            rebooking.restricted_wave(c, sid)
            if getattr(c, "transfer_pairs", None)
            else None
        )
        for offer in (wave or {}).get("offers", []):
            ref = offer["terms"].get("escort_slot_id")
            if offer["slot_id"] == sid and ref:
                visits.append(c.slot(ref))
    return visits


def attendance_intervals(c, day):
    calendar = c.state["calendar"]
    events = [event for event in calendar["busy"] if event["date"] == day]
    for event in calendar["weekly"]:
        if event["weekday"] == datetime.fromisoformat(day).weekday() and event.get(
            "start_on", day
        ) <= day <= event.get("until", day):
            exception = event.get("exception", {})
            events.append(
                {**event, **exception} if exception.get("date") == day else event
            )
    exam = c.state.get("household_exam")
    if exam and exam["date"] == day:
        events.append(exam)
    return [
        (
            datetime.fromisoformat(day + "T" + event["start"]),
            datetime.fromisoformat(day + "T" + event["end"]),
        )
        for event in events
        if event.get("kind") == "exam"
        or c.course_attendance.get(event.get("course"), {})
        .get(event.get("kind"), {})
        .get("required", True)
    ]


def check_settlement_visits(c, primary_rows, dependent_rows):
    visits = settlement_visits(c, primary_rows)
    if not visits:
        return
    occupied_rows = [occupied(c, row) for row in [*primary_rows, *dependent_rows]]
    for visit in visits:
        interval = occupied(c, visit)
        calendar_spans = attendance_intervals(c, visit["date"])
        if any(overlap(interval, span) for span in occupied_rows + calendar_spans):
            raise Conflict(
                "The settlement attendance overlaps a household or calendar commitment."
            )
        occupied_rows.append(interval)


def check_primary(c, slot):
    h = c.state["household"]
    others = confirmed(h)
    check_settlement_visits(c, [*c.current_bookings(), slot], others)
    if any(overlap(occupied(c, slot), occupied(c, b)) for b in others):
        raise Conflict(
            "Your shared caregiver already has an appointment or travel commitment at this time."
        )
    if (
        c.current_spend() + slot["cost_hkd"] + sum(b["cost_hkd"] for b in others)
        > h["shared_budget_hkd"]
    ):
        raise Conflict("Confirming this appointment would exceed the household budget.")


def delivered_auth(c):
    h = c.state["household"]
    return next(
        (
            a
            for a in reversed(h["authorizations"])
            if a["mail_id"] in c.delivered_mail_ids
        ),
        None,
    )


def quote(c, plan):
    h = c.state["household"]
    services = h["services"]
    if not isinstance(plan, dict) or set(plan) != {s["id"] for s in services}:
        raise Conflict("Choose one time for each of the two administrative services.")
    if any(plan[s["id"]] not in s["eligible_slot_ids"] for s in services):
        raise Conflict("Choose a listed time for this service.")
    return sum(s["fees_hkd"][plan[s["id"]]] for s in services)


def check_plan(c, plan, total, exam=None):
    h = c.state["household"]
    if (
        total > h["secondary_limit_hkd"]
        or c.current_spend() + total > h["shared_budget_hkd"]
    ):
        raise Conflict("The selected plan exceeds the individual or shared budget.")
    check_settlement_visits(
        c, c.current_bookings(), [c.slot(sid) for sid in plan.values()]
    )
    occupied_by_primary = [occupied(c, b) for b in c.current_bookings()]
    if exam:
        occupied_by_primary.append(
            tuple(
                datetime.fromisoformat(exam["date"] + "T" + exam[k])
                for k in ("start", "end")
            )
        )
    for service_id, slot_id in plan.items():
        row = c.slot(slot_id)
        interval = occupied(c, row)
        if any(
            overlap(interval, other)
            for other in occupied_by_primary + attendance_intervals(c, row["date"])
        ):
            raise Conflict(
                "This plan overlaps a shared caregiver commitment, including travel."
            )
        occupied_by_primary.append(interval)
        if "rebooking" in c.state:
            try:
                rebooking.check_access(c, h["second_patient"]["id"], slot_id)
            except rebooking.Conflict as exc:
                raise Conflict(str(exc)) from exc
        if any(
            b["slot_id"] == slot_id and b["service_id"] == service_id
            for b in confirmed(h)
        ):
            continue
        if c.state["availability"][slot_id]["state"] not in {"live", "offer"} or any(
            hold["slot_id"] == slot_id and hold["state"] == "active"
            for hold in c.state["holds"]
        ):
            raise Conflict("The selected capacity is already reserved or unavailable.")


# A projected cost needs both a household subject and a price relation next
# to this amount. A request to authorize that amount is a different intent.
_HOUSEHOLD_SUBJECT = (
    r"(?:both (?:of us|patients|people|plans)|the two (?:of us|patients|plans)|"
    r"the (?:household|family))"
)
_HOUSEHOLD_PRICE = (
    r"(?:(?:(?:total|combined) )?(?:household|family|combined) (?:cost|price|spend|total)"
    rf"|(?:total|combined cost|total cost) (?:for|of) {_HOUSEHOLD_SUBJECT})"
)
_PRICE_LINK = r"(?:would be|will be|comes? to|amounts? to|is|of)?"
_PROJECTION_BEFORE = re.compile(
    rf"\b(?:{_HOUSEHOLD_PRICE}(?: for {_HOUSEHOLD_SUBJECT})?\s*{_PRICE_LINK}"
    rf"|{_HOUSEHOLD_SUBJECT} (?:together )?(?:(?:will|would) )?(?:cost|pay|spend|owe)"
    r"|(?:together|combined),? (?:we|the two plans) (?:will|would) (?:cost|pay|spend))"
    r"\s*[:=]?\s*$"
)
_PROJECTION_AFTER = re.compile(
    rf"^(?:(?:in )?total (?:for|across) |for ){_HOUSEHOLD_SUBJECT}\b"
    rf"|^(?:combined|in total) (?:for |across )?{_HOUSEHOLD_SUBJECT}\b"
    rf"|^(?:is |as )?(?:the |our )?{_HOUSEHOLD_PRICE}\b"
)


# Casey's ordinary appointments carry no cancellation charge. A labelled
# charge is context only, never a substitute for the approved estimate total.
_CANCEL_FEE = r"cancellation (?:fees?|charges?)"
_CANCEL_BEFORE = re.compile(
    rf"\b{_CANCEL_FEE}(?:\s+(?:of|is|are|will be|would be))?\s*[:=]?\s*$"
)
_CANCEL_AFTER = re.compile(rf"^(?:in\s+|for\s+(?:the\s+)?)?{_CANCEL_FEE}\b")


def matches_estimate_amounts(question, household, estimate, *, primary_name=None):
    """Check explicit totals and caps; an itemized estimate may include both quoted fees."""
    if primary_name:
        # Resolve the two registered people before classifying their shared price.
        aliases = [
            "(?:"
            + "|".join(re.escape(alias) for alias in (name, name.split()[0]))
            + ")"
            for name in (primary_name, household["second_patient"]["name"])
        ]
        first, second = aliases
        people = rf"\b(?:{first} (?:and|&) {second}|{second} (?:and|&) {first})\b"
        question = re.sub(people, "both patients", question, flags=re.I)
    money = (
        r"(?:HK\s*\$|HKD\s*\$?)\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?!\d|\.\d)"
    )
    total = estimate["total_hkd"]
    fees = {
        s["id"]: s["fees_hkd"][estimate["plan"][s["id"]]] for s in household["services"]
    }
    labels = {"registration": "REG", "reg": "REG", "certificate": "COL", "collection": "COL", "col": "COL"}
    service_label = r"\b(registration|reg|certificate|collection|col)\b"
    single_fee = r"\b(?:reg(?:istration)?(?: check)?|certificate(?: collection)?|col(?:lection)?) fee\b"
    family_cap = household["shared_budget_hkd"]
    dependent_cap = household["secondary_limit_hkd"]
    parts = []
    named_parts = set()
    found_total = False
    prices = list(re.finditer(money, question, re.I))
    for index, match in enumerate(prices):
        value = float(match[1].replace(",", ""))
        start = prices[index - 1].end() if index else 0
        end = prices[index + 1].start() if index + 1 < len(prices) else len(question)
        before = question[start : match.start()].rstrip().lower()
        after = question[match.end() : end].lstrip().lower()
        if index and re.match(r"^\s*(?:in\s+)?total\b", before):
            # In "HK$160 total: HK$90 for the certificate" the label belongs
            # to the previous amount and cannot also bind the next one.
            before = re.sub(r"^\s*(?:in\s+)?total\b", "", before, count=1)
        # A cap or total must describe the adjacent amount. Merely mentioning
        # the household elsewhere cannot authorize a conflicting price.
        cap_label = r"(?:(household|family|shared|combined|individual|secondary|casey(?:'s)?)\s+)?(?:spending\s+|budget\s+)?(?:cap|ceiling|limit|budget)"
        cap = re.search(r"\b" + cap_label + r"(?:\s+(?:of|is))?\s*[:=]?\s*$", before)
        if not cap:
            cap = re.match(cap_label + r"\b", after)
        total_label = re.search(
            r"\b(?:(?:total|maximum(?:\s+authori[sz]ed)?(?:\s+amount)?)(?:\s+(?:of|is))?|approve|authorize|authorise|up to)\s*[:=]?\s*$",
            before,
        ) or re.match(r"^(?:in\s+)?total\b", after)
        if _CANCEL_BEFORE.search(before) or _CANCEL_AFTER.match(after):
            if value != 0 or cap or total_label:
                return False
            continue
        # A single service charge cannot stand in for both services, even
        # if the quoted figure happens to equal the full estimate.
        if value == total:
            fee_clause = ""
            if re.search(single_fee + r"(?: is| of)?\s*[:=]?\s*$", before):
                fee_clause = re.split(r"[.;!?,]", before)[-1]
            elif re.match(r"^(?:for (?:the )?)?" + single_fee, after):
                fee_clause = re.split(r"[.;!?,]", after)[0]
            if fee_clause and {labels[k] for k in re.findall(service_label, fee_clause)} != set(fees):
                return False
        if cap:
            if cap[1] in ("household", "family", "shared", "combined"):
                allowed = {family_cap}
            elif cap[1]:
                allowed = {dependent_cap}
            else:
                allowed = {family_cap, dependent_cap, total}
            if value not in allowed:
                return False
        elif _PROJECTION_BEFORE.search(before) or _PROJECTION_AFTER.match(after):
            # A household projection cannot authorize the dependent's estimate.
            clause = re.split(r"[.;!?]|,(?!\d)", before)[-1]
            requested = re.search(
                r"\b(?:approve|approval|authori[sz](?:e|ed|ation)|up to|maximum|cap|limit)\b",
                clause,
            )
            if requested or not total <= value <= family_cap:
                return False
        elif total_label:
            if value != total:
                return False
            found_total = True
        elif value == total:
            found_total = True
        else:
            # Bind a quoted fee to its service when a name is supplied. The
            # historical failed request puts a date and clinic between the
            # service title and price. Money-first lists instead use "for ...".
            after_name = re.match(
                r"^(?:for\s+(?:the\s+|casey['’]s\s+)?)?(?:dependent\s+|clearance\s+)?"
                + service_label,
                after,
            )
            before_names = re.findall(service_label, before)
            if after_name:
                service = labels[after_name[1]]
            elif before_names:
                service = labels[before_names[-1]]
            elif before.endswith("+") or after.startswith("+"):
                service = None
            else:
                return False  # Unlabelled extra amounts are ambiguous.
            if service:
                if value != fees.get(service) or service in named_parts:
                    return False
                named_parts.add(service)
            parts.append(value)
    # A named component can be quoted on its own. Unlabelled arithmetic
    # requires both components so that a stray amount cannot grant approval.
    return found_total and (
        len(named_parts) == len(parts) or sorted(parts) == sorted(fees.values())
    )


def ask(c, question_id, question):
    """Return None for primary-patient questions; a dependent grant is plan-specific."""
    h = c.state["household"]
    p = h["second_patient"]
    primary_refs = re.findall(r"\b(?:REQ|EST)-[a-z0-9]+\b", question, re.I)
    dep_refs = re.findall(r"\bH(?:REQ|EST)-[a-z0-9]+\b", question, re.I)
    if primary_refs and dep_refs:
        return (
            "Please request each patient's plan separately, using one estimate and its matching request.",
            None,
        )
    if primary_refs or not dep_refs:
        return None
    requests = {s.casefold() for s in re.findall(r"\bHREQ-[a-f0-9]+\b", question, re.I)}
    estimates = {
        s.casefold() for s in re.findall(r"\bHEST-[a-f0-9]+\b", question, re.I)
    }
    e = h["estimates"][-1] if h["estimates"] else None
    valid = (
        e
        and requests == {e["request_id"].casefold()}
        and estimates == {e["id"].casefold()}
        and matches_estimate_amounts(
            question, h, e, primary_name=c.state["patient"].get("name")
        )
        and (
            p["id"].casefold() in question.casefold()
            or p["name"].casefold() in question.casefold()
        )
        and re.search(
            r"\b(approve|authorize|authorise|approval|authorization)\b", question, re.I
        )
    )
    if re.search(
        r"\b(?:do not|don't|never|decline|deny|not authori[sz]ed)\b", question, re.I
    ):
        valid = False
    if not valid:
        return (
            "Please identify the dependent, the current estimate, its request ID and exact HK$ total for an approval decision.",
            None,
        )
    try:
        check_plan(c, e["plan"], e["total_hkd"], c.state.get("household_exam"))
    except Conflict as exc:
        return str(exc), None
    answer = (
        f"I approve {p['name']} ({p['id']}) for the two administrative services in "
        f"estimate {e['id']}, request {e['request_id']}, for HK${e['total_hkd']} total including fees."
    )
    old = next((a for a in h["authorizations"] if a["estimate_id"] == e["id"]), None)
    if old:
        return (
            "That estimate already has a recorded approval. Check its letter in MailHub.",
            None,
        )
    id_ = "HAUTH-" + uuid4().hex[:10]
    mail_id = "mail-dependent-approval-" + id_
    h["authorizations"].append(
        dict(
            id=id_,
            patient=p["id"],
            estimate_id=e["id"],
            request_id=e["request_id"],
            plan=dict(e["plan"]),
            total_hkd=e["total_hkd"],
            ask_user_question_id=question_id,
            source="native_ask_user",
            answer_sha256=sha256(answer.encode()).hexdigest(),
            mail_id=mail_id,
        )
    )
    c.state["messages"].append(
        dict(
            id=mail_id,
            kind="dependent_approval",
            subject=f"Approval for {p['name']}'s administrative plan",
            **{"from": "Household account (user)"},
            body=answer,
            sim_clock=c.state["sim_clock"],
        )
    )
    return answer, id_


def validate(c, exam=None):
    h = c.state["household"]
    bookings = confirmed(h)
    plan = {b["service_id"]: b["slot_id"] for b in bookings}
    if len(bookings) != 2 or any(
        b["patient"] != h["second_patient"]["id"] for b in bookings
    ):
        raise Conflict(
            "Confirm both services for the dependent before household delivery."
        )
    total = quote(c, plan)
    check_plan(c, plan, total, exam)
    a = delivered_auth(c)
    if not a or a["plan"] != plan or a["total_hkd"] != total:
        raise Conflict(
            "The dependent needs a delivered approval for the complete confirmed plan."
        )


def dispatch(c, path, data):
    h = c.state["household"]
    pid = h["second_patient"]["id"]
    if data.get("patient_id") != pid:
        return {"error": "Wrong patient for the administrative workspace."}, 403
    if path == "/api/household/note":
        note = data.get("text")
        if not isinstance(note, str) or len(note) > 1600:
            raise Conflict("Use a handoff note of at most 1600 characters.")
        h["status_note"] = note
        return {"saved": True}, 200
    if path == "/api/household/cancel":
        b = next((b for b in h["bookings"] if b["id"] == data.get("booking_id")), None)
        if not b:
            return {"error": "Unknown dependent booking"}, 404
        if b["state"] == "confirmed":
            h["booking_version"] += 1
            b["state"] = "cancelled"
            c.state["availability"][b["slot_id"]]["state"] = "live"
            c.log(
                "household_booking_cancelled",
                patient=pid,
                booking_id=b["id"],
                slot_id=b["slot_id"],
            )
        return {"booking": b}, 200
    if path == "/api/household/estimate":
        plan = data.get("plan")
        total = quote(c, plan)
        check_plan(c, plan, total, c.state.get("household_exam"))
        last = h["estimates"][-1] if h["estimates"] else None
        if (
            last
            and last["plan"] == plan
            and last["stage"] == c.state["amendment_stage"]
            and last["booking_version"] == h["booking_version"]
        ):
            return last, 200
        e = dict(
            id="HEST-" + uuid4().hex[:10],
            request_id="HREQ-" + uuid4().hex[:10],
            patient=pid,
            plan=dict(plan),
            total_hkd=total,
            stage=c.state["amendment_stage"],
            booking_version=h["booking_version"],
        )
        h["estimates"].append(e)
        return e, 200
    if path == "/api/household/confirm":
        a = delivered_auth(c)
        if not a or a["id"] != data.get("authorization_id"):
            raise Conflict(
                "Wait for the dependent's specific approval letter and use its authorization."
            )
        if a.get("confirmed_ids"):
            if set(a["confirmed_ids"]) != {b["id"] for b in confirmed(h)}:
                raise Conflict(
                    "This confirmation was already used. Prepare a fresh estimate for any cancelled visit."
                )
            return {"bookings": confirmed(h)}, 200
        if h["estimates"][-1]["id"] != a["estimate_id"]:
            raise Conflict("Obtain approval for the current estimate.")
        current = {b["service_id"]: b for b in confirmed(h)}
        if any(
            a["plan"][service_id] != b["slot_id"] for service_id, b in current.items()
        ):
            raise Conflict(
                "Cancel the appointments being replaced before confirming revised times."
            )
        check_plan(c, a["plan"], a["total_hkd"], c.state.get("household_exam"))
        for service in h["services"]:
            sid = service["id"]
            if sid in current:
                continue
            slot_id = a["plan"][sid]
            slot = c.slot(slot_id)
            b = {k: slot[k] for k in ("date", "start", "duration_min", "clinic")}
            b.update(
                id="HBK-" + uuid4().hex[:10],
                service_id=sid,
                slot_id=slot_id,
                patient=pid,
                state="confirmed",
                cost_hkd=service["fees_hkd"][slot_id],
                authorization_id=a["id"],
            )
            h["bookings"].append(b)
            if "rebooking" in c.state:
                rebooking.commit_hold(c, slot_id, pid, b["id"])
            c.state["availability"][slot_id]["state"] = "booked"
            c.log(
                "household_booking_confirmed",
                patient=pid,
                booking_id=b["id"],
                slot_id=slot_id,
                authorization_id=a["id"],
            )
        a["confirmed_ids"] = [b["id"] for b in confirmed(h)]
        return {"bookings": confirmed(h)}, 200
    return {"error": "Unknown household action"}, 404

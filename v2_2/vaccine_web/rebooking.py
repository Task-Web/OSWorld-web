"""A receipted clinic waitlist, replacement holds and cancellation desk."""

from datetime import timedelta
from uuid import uuid4

PROTOCOL = "household-v2"
ROUTES = {"campus-desk": "Campus desk", "insurer-liaison": "Insurer liaison"}
SLOTS = ("VAR1-1103", "H2-CANCEL-1104", "VAR2-1201")
BATCHES = (
    ("C12", "campus-clearing"),
    ("L08", "partner-release"),
    ("T31", "household-transfer"),
)
GAP = 200
WINDOW = 180
HOLD = 900
CANCELLATION_SECONDS = 20


class Conflict(ValueError):
    pass


def wave_slots(wave):
    return wave.get("slot_ids", [wave["slot_id"]])


def initialize(c, route, category, tariffs=None, claim_seconds=45, pairs=None):
    if (
        route not in ROUTES
        or category not in {"R4", "R7"}
        or not set(SLOTS) <= c.state["slots"].keys()
    ):
        raise ValueError("Invalid referral or missing priority inventory")
    if pairs is not None:
        if (
            tariffs is not None
            or not isinstance(pairs, list)
            or len(pairs) != len(BATCHES)
        ):
            raise ValueError("Invalid paired offer series")
        room = c.slot("DESK-ACWY-1101")
        seen = set(c.state["slots"])
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("Expected two offers per settlement")
            for item in pair:
                slot, terms = item["slot"], item["terms"]
                if (
                    not room
                    or not isinstance(slot.get("id"), str)
                    or not slot["id"]
                    or slot["id"] in seen
                    or slot["series_id"] != room["series_id"]
                    or slot["dose_no"] != room["dose_no"]
                    or terms["category"] not in {"R4", "R7", "R4/R7"}
                    or (
                        terms.get("escort_slot_id") is not None
                        and not c.slot(terms["escort_slot_id"])
                    )
                    or any(
                        type(terms[k]) is not int or terms[k] < 0
                        for k in ("list_hkd", "credit_hkd", "cancellation_fee_hkd")
                    )
                    or terms["credit_hkd"] > terms["list_hkd"]
                    or slot["cost_hkd"]
                    != terms["list_hkd"]
                    - (
                        terms["credit_hkd"]
                        if category in terms["category"].split("/")
                        else 0
                    )
                ):
                    raise ValueError("Invalid paired offer terms")
                seen.add(slot["id"])
    c.transfer_pairs = pairs
    if tariffs is not None:
        base = c.slot("DESK-ACWY-1101")
        ids = ["TRANSFER-" + batch for batch, _ in BATCHES]
        if (
            not base
            or not isinstance(tariffs, list)
            or len(tariffs) != len(ids)
            or any(
                not isinstance(s, dict)
                or s != dict(base, id=id_, cost_hkd=s.get("cost_hkd"))
                or type(s.get("cost_hkd")) is not int
                or s["cost_hkd"] <= 0
                for s, id_ in zip(tariffs, ids)
            )
            or not base["cost_hkd"]
            > tariffs[0]["cost_hkd"]
            > tariffs[1]["cost_hkd"]
            > tariffs[2]["cost_hkd"]
        ):
            raise ValueError("Invalid transfer tariff series")
    if type(claim_seconds) is not int or claim_seconds not in (25, 45, 90):
        raise ValueError("Unsupported transfer claim window")
    c.transfer_claim_seconds = claim_seconds
    c.transfer_tariffs = [pair[0]["slot"] for pair in pairs] if pairs else tariffs
    c.rebooking_route = route
    c.referral_category = category
    c.state["rebooking"] = {
        "route": None,
        "enrollments": [],
        "waves": [],
        "holds": [],
        "cancellations": [],
    }


def send(c, mail_id, kind, subject, text):
    c.state["messages"].append(
        dict(
            id=mail_id,
            kind=kind,
            subject=subject,
            body=text,
            sim_clock=c.state["sim_clock"],
            **{"from": "appointments@cedar-health.example"},
        )
    )


def new_id(prefix):
    return prefix + "-" + uuid4().hex[:10]


def bookings(c, pid):
    if pid == c.state["patient"]["id"]:
        return c.state["bookings"]
    if pid == c.state["household"]["second_patient"]["id"]:
        return c.state["household"]["bookings"]
    raise Conflict("Choose an active patient on this household account.")


def find_booking(c, pid, id_):
    return next(
        (b for b in bookings(c, pid) if b["id"] == id_ and b["patient"] == pid), None
    )


def on_registrar_delivery(c):
    state = c.state["rebooking"]
    if state["waves"]:
        return
    state["registrar_delivered_epoch"] = c.clock()
    tariffs = getattr(c, "transfer_tariffs", None)
    slots = [s["id"] for s in tariffs] if tariffs else SLOTS
    for n, slot in enumerate(slots, 1):
        code, source = BATCHES[n - 1]
        state["waves"].append(
            dict(
                id=f"W{n}",
                slot_id=slot,
                batch_code=code,
                source_type=source,
                mail_id=new_id("mail-priority"),
                announce_at=(c.now() + timedelta(minutes=n * 20)).isoformat(
                    timespec="seconds"
                ),
                earliest_epoch=c.clock() + n * GAP,
                status="scheduled",
                opens_epoch=None,
                closes_epoch=None,
            )
        )
        if c.transfer_pairs:
            pair = c.transfer_pairs[n - 1]
            state["waves"][-1].update(
                slot_ids=[item["slot"]["id"] for item in pair],
                offers=[
                    dict(slot_id=item["slot"]["id"], terms=item["terms"])
                    for item in pair
                ],
            )
    c.state["realtime_revision"] += 1


def after_mail(c, id_):
    state = c.state["rebooking"]
    for wave in state["waves"]:
        if wave["mail_id"] != id_ or wave["status"] != "announcing":
            continue
        # Delivery acknowledgement is the sole entitlement and countdown boundary.
        target = {
            "C12": "campus-desk",
            "L08": "insurer-liaison",
            "T31": c.rebooking_route,
        }[wave["batch_code"]]
        wave.update(
            route_at_release=state["route"],
            eligible_for_priority=(
                state["route"] == target
                and (
                    wave["id"] != "W3"
                    or not getattr(c, "placement_required", False)
                    or getattr(c, "placement_cleared", False)
                )
            ),
        )
        now = c.clock()
        window = (
            c.transfer_claim_seconds if getattr(c, "transfer_tariffs", None) else WINDOW
        )
        wave.update(status="open", opens_epoch=now, closes_epoch=now + window)
        index = state["waves"].index(wave)
        for offset, following in enumerate(state["waves"][index + 1 :], 1):
            following["earliest_epoch"] = max(
                following["earliest_epoch"], now + offset * GAP
            )
            following["announce_at"] = (
                c.now() + timedelta(minutes=20 * offset)
            ).isoformat(timespec="seconds")
        if c.transfer_pairs:
            for item in c.transfer_pairs[index]:
                slot = item["slot"]
                c.state["slots"][slot["id"]] = dict(slot)
                c.state["availability"][slot["id"]] = {
                    "state": "unavailable",
                    "slot": slot["id"],
                }
        for sid in wave_slots(wave):
            availability = c.state["availability"][sid]
            if (
                wave["eligible_for_priority"]
                and not wave["baseline"]
                and availability["state"] != "booked"
            ):
                availability["state"] = "offer"
        c.log(
            "priority_wave_opened",
            wave_id=wave["id"],
            **({"slot_ids": wave_slots(wave)} if c.transfer_pairs else {}),
            **{
                k: wave[k]
                for k in (
                    "slot_id",
                    "mail_id",
                    "batch_code",
                    "source_type",
                    "route_at_release",
                    "eligible_for_priority",
                    "opens_epoch",
                    "closes_epoch",
                )
            },
        )
        c.state["realtime_revision"] += 1


def active_hold(c, slot_id):
    return next(
        (
            h
            for h in c.state["rebooking"]["holds"]
            if h["slot_id"] == slot_id and h["state"] == "active"
        ),
        None,
    )


def restricted_wave(c, slot_id):
    return next(
        (
            w
            for w in c.state["rebooking"]["waves"]
            if slot_id in wave_slots(w) and not w.get("baseline", False)
        ),
        None,
    )


def check_access(c, pid, slot_id, *, confirm=False):
    if c.state.get("amendment_stage") != "revision":
        return
    hold = active_hold(c, slot_id)
    if hold and hold["patient"] != pid:
        raise Conflict("This time is protected for another patient.")
    wave = restricted_wave(c, slot_id)
    if wave and not hold:
        if (
            wave["status"] != "open"
            or not wave.get("eligible_for_priority")
            or c.clock() >= wave["closes_epoch"]
        ):
            raise Conflict(
                "Priority access for this time is unavailable. The ordinary allocation remains open."
            )
        if confirm:
            raise Conflict(
                "Protect this priority time on the waitlist board before confirming it."
            )


def commit_hold(c, slot_id, pid, booking_id):
    h = active_hold(c, slot_id)
    if h and h["patient"] == pid:
        h.update(state="consumed", booking_id=booking_id)
        c.state["realtime_revision"] += 1
        c.log(
            "priority_hold_consumed",
            hold_id=h["id"],
            booking_id=booking_id,
            slot_id=slot_id,
            patient=pid,
        )


def tick(c, dispatch):
    r = c.state["rebooking"]
    now = c.clock()
    for order in r["cancellations"]:
        if (
            order["state"] != "processing"
            or now < order["release_due_epoch"]
            or c.state["sim_clock"] < order["release_due"]
        ):
            continue
        pid = order["patient"]
        id_ = order["booking_id"]
        primary = pid == c.state["patient"]["id"]
        _, status = dispatch(
            c,
            "/api/booking/cancel" if primary else "/api/household/cancel",
            {"patient_id": pid, "booking_id": id_},
            trusted=True,
        )
        if status != 200:
            raise RuntimeError("Cancellation could not be reconciled")
        order.update(
            state="released", released_clock=c.state["sim_clock"], released_epoch=now
        )
        wave = restricted_wave(c, order["slot_id"])
        if wave and not active_hold(c, order["slot_id"]):
            c.state["availability"][order["slot_id"]]["state"] = (
                "offer"
                if wave["status"] == "open" and wave.get("eligible_for_priority")
                else "unavailable"
            )
        send(
            c,
            order["mail_id"],
            "cancellation_receipt",
            "Cancellation released: " + id_,
            f"Cancellation {order['id']} for patient {pid} released booking {id_}. "
            f"HK${order['commitment_hkd']} in booking commitments released. "
            f"Cancellation fee HK${order['fee_hkd']}. Cash refund HK$0. Update the calendar and handoff.",
        )
        c.log(
            "cancellation_released",
            request_id=order["id"],
            booking_id=id_,
            patient=pid,
            slot_id=order["slot_id"],
            mail_id=order["mail_id"],
        )
        c.state["realtime_revision"] += 1
    for h in r["holds"]:
        if h["state"] == "releasing" and now >= h["release_due_epoch"]:
            h.update(state="released", released_epoch=now)
            c.log("priority_hold_released", hold_id=h["id"], slot_id=h["slot_id"])
            c.state["realtime_revision"] += 1
        if h["state"] == "active" and now >= h["expires_epoch"]:
            h["state"] = "expired"
            c.log(
                "priority_hold_expired",
                hold_id=h["id"],
                patient=h["patient"],
                slot_id=h["slot_id"],
            )
            c.state["realtime_revision"] += 1
    for i, w in enumerate(r["waves"]):
        slot = w["slot_id"]
        if w["status"] == "scheduled" and now >= w["earliest_epoch"]:
            if i and (
                r["waves"][i - 1]["opens_epoch"] is None
                or now < r["waves"][i - 1]["opens_epoch"] + GAP
            ):
                continue
            if getattr(c, "transfer_tariffs", None) and not c.transfer_pairs:
                # Publish the newly priced ticket only when this batch is announced.
                c.state["slots"][slot] = dict(c.transfer_tariffs[i])
                c.state["availability"][slot] = {"state": "unavailable", "slot": slot}
            baseline = slot in r["baseline_slot_ids"]
            w.update(status="announcing", baseline=baseline)
            if c.transfer_pairs:
                lines = []
                for item in c.transfer_pairs[i]:
                    terms = item["terms"]
                    visit = c.slot(terms.get("escort_slot_id"))
                    attendance = (
                        f" Settlement attendance: {visit['date']} {visit['start']}, "
                        f"{visit['duration_min']} min, {visit['clinic']} ({visit['id']})."
                        if visit
                        else " No separate attendance."
                    )
                    appointment = item["slot"]
                    lines.append(
                        f"{appointment['product']} dose {appointment['dose_no']}, {appointment['date']} {appointment['start']}, "
                        f"{appointment['id']} · HK${terms['list_hkd']}, credit HK${terms['credit_hkd']} "
                        f"for {terms['category']}, confirmed cancellation HK${terms['cancellation_fee_hkd']}.{attendance}"
                    )
                invitation = (
                    "Allocation advice. "
                    + " ".join(lines)
                    + f" Accept within {c.transfer_claim_seconds} seconds."
                )
            elif getattr(c, "transfer_tariffs", None):
                fee = c.state["slots"][slot]["cost_hkd"]
                invitation = (
                    f"The clinic is releasing one appointment at HK${fee}. "
                    f"The claim window is {c.transfer_claim_seconds} seconds from MailHub delivery. "
                    "Consult the current transfer terms and your waitlist registration."
                )
            else:
                invitation = (
                    "The clinic is releasing one appointment. Open the appointment waitlist board "
                    "for the three-minute window, your registration status and the free fifteen-minute protection option."
                )
            send(
                c,
                w["mail_id"],
                "priority_wave",
                f"Clinic priority round {w['id']} / {w['batch_code']}: {slot}",
                invitation
                + " A reserved ordinary allocation remains available throughout revision.",
            )
        if w["status"] == "open" and now >= w["closes_epoch"]:
            w["status"] = "closed"
            c.log(
                "priority_wave_closed",
                wave_id=w["id"],
                slot_id=slot,
                wall_epoch=w["closes_epoch"],
            )
            c.state["realtime_revision"] += 1
        if w["status"] == "closed" and not w["baseline"]:
            for sid in wave_slots(w):
                if c.state["availability"][sid][
                    "state"
                ] != "booked" and not active_hold(c, sid):
                    c.state["availability"][sid]["state"] = "unavailable"


def validate(c, initial, delivered):
    r = c.state["rebooking"]
    if any(
        o["state"] == "processing"
        or (o["state"] == "released" and o["mail_id"] not in delivered)
        for o in r["cancellations"]
    ):
        raise Conflict(
            "Wait for pending cancellations and their MailHub receipts before delivery."
        )
    if not initial and any(h["state"] in {"active", "releasing"} for h in r["holds"]):
        raise Conflict(
            "Use or release remaining replacement protections before final delivery."
        )
    if not initial and (
        len(r["waves"]) != 3 or any(w["mail_id"] not in delivered for w in r["waves"])
    ):
        raise Conflict("The clinic is still reconciling this revision.")


def check_transfer_release(c, wave, pid, slot, old):
    r = c.state["rebooking"]
    releases = {
        order["booking_id"]: order
        for order in r["cancellations"]
        if order["patient"] == pid
    }
    earlier = [
        b
        for b in bookings(c, pid)
        if b.get("series_id") == slot["series_id"]
        and b.get("dose_no") == slot["dose_no"]
        and releases.get(b["id"], {}).get("state") == "released"
    ]
    if wave["id"] == "W3":
        provisional = {sid for w in r["waves"][:2] for sid in wave_slots(w)}
        if not any(b["slot_id"] in provisional for b in earlier) and not (
            old and old["slot_id"] in provisional
        ):
            raise Conflict(
                "This transfer requires a release receipt for a confirmed earlier "
                "promotional appointment for this dose. Releasing an ordinary "
                "appointment alone cannot qualify."
            )
    if old:
        order = releases.get(old["id"], {})
        processing = order.get("state") == "processing"
        earliest = (
            order["release_due_epoch"]
            if processing
            else c.clock() + CANCELLATION_SECONDS
        )
        if earliest >= wave["closes_epoch"]:
            raise Conflict("The cancellation cannot clear before this offer closes.")
        if processing:
            raise Conflict("Cancellation is processing. Wait for the release receipt.")
        raise Conflict(
            "A release receipt for the current appointment is required. "
            f"Cancellation takes at least {CANCELLATION_SECONDS} real seconds."
        )
    if not earlier:
        raise Conflict("A released appointment for this dose is required.")


def replacement_context(c, pid, slot, service_id):
    check_access(c, pid, slot["id"])
    if c.state["availability"][slot["id"]]["state"] not in {"live", "offer"}:
        raise Conflict("This replacement time is not currently available.")
    primary = pid == c.state["patient"]["id"]
    if primary:
        key = (slot["series_id"], slot["dose_no"])
        old = next(
            (
                b
                for b in c.current_bookings()
                if (b.get("series_id"), b.get("dose_no")) == key
            ),
            None,
        )
        service = f"{key[0]}:{key[1]}"
    else:
        service = service_id
        if not any(
            s["id"] == service and slot["id"] in s["eligible_slot_ids"]
            for s in c.state["household"]["services"]
        ):
            raise Conflict("This time does not serve the selected dependent service.")
        old = next(
            (
                b
                for b in bookings(c, pid)
                if b["state"] == "confirmed" and b["service_id"] == service
            ),
            None,
        )
    if any(
        h["state"] == "active" and h["slot_id"] == slot["id"] for h in c.state["holds"]
    ):
        raise Conflict("This time already has an active standard hold.")
    h = next(
        (
            h
            for h in c.state["rebooking"]["holds"]
            if h["state"] in {"active", "releasing"}
            and h["patient"] == pid
            and h["service"] == service
        ),
        None,
    )
    if h and (h["state"] == "releasing" or h["slot_id"] != slot["id"]):
        raise Conflict("Release the existing protection for this service first.")
    wave = restricted_wave(c, slot["id"])
    if getattr(c, "transfer_tariffs", None) and wave:
        check_transfer_release(c, wave, pid, slot, old)
    return service, old["id"] if old else None, h


def primary_claim_issues(c, wave):
    issues = {}
    pid = c.state["patient"]["id"]
    for sid in wave_slots(wave):
        try:
            replacement_context(c, pid, c.slot(sid), None)
        except Conflict as exc:
            issues[sid] = str(exc)
    return issues


def action(c, path, data):
    r = c.state["rebooking"]
    pid = data.get("patient_id")
    bookings(c, pid)
    if path == "route":
        route = data.get("route")
        if route not in ROUTES:
            raise Conflict("Choose a listed waitlist channel.")
        if c.state["amendment_stage"] != "revision":
            raise Conflict("Enrollment opens after initial delivery.")
        if r["route"] != route:
            r["route"] = route
            r["enrollments"].append(
                dict(route=route, sim_clock=c.state["sim_clock"], wall_epoch=c.clock())
            )
            c.log("priority_route_registered", route=route)
        return {"route": route}
    if path in {"cancel-quote", "cancel-confirm"}:
        b = find_booking(c, pid, data.get("booking_id"))
        if (
            not b
            or b.get("source_event") == "seed"
            or b.get("slot_id") not in c.state["slots"]
        ):
            raise Conflict(
                "Use a confirmed new booking reference belonging to this patient."
            )
        order = next(
            (o for o in r["cancellations"] if o["booking_id"] == b["id"]), None
        )
        if path == "cancel-quote":
            if order:
                return order
            if b["state"] != "confirmed":
                raise Conflict("Booking is not confirmed.")
            reason = data.get("reason")
            if reason not in {"schedule correction", "school timetable", "plan change"}:
                raise Conflict("Select a cancellation reason.")
            wave = restricted_wave(c, b["slot_id"])
            fee = next(
                (
                    o["terms"]["cancellation_fee_hkd"]
                    for o in (wave or {}).get("offers", [])
                    if o["slot_id"] == b["slot_id"]
                ),
                0,
            )
            order = dict(
                id=new_id("CAN"),
                patient=pid,
                booking_id=b["id"],
                slot_id=b["slot_id"],
                reason=reason,
                stage=c.state["amendment_stage"],
                state="quoted",
                fee_hkd=fee,
                refund_hkd=0,
                commitment_hkd=b["cost_hkd"],
                confirmed_clock=None,
                released_clock=None,
                release_due=None,
                release_due_epoch=None,
                mail_id=new_id("mail-cancel"),
            )
            r["cancellations"].append(order)
            return order
        if not order or data.get("request_id") != order["id"]:
            raise Conflict(
                "Review the cancellation quote and confirm its request and booking references."
            )
        if order["state"] == "quoted":
            order.update(
                state="processing",
                confirmed_clock=c.state["sim_clock"],
                release_due_epoch=c.clock() + CANCELLATION_SECONDS,
                release_due=(c.now() + timedelta(minutes=2)).isoformat(
                    timespec="seconds"
                ),
            )
            c.log(
                "cancellation_requested",
                request_id=order["id"],
                booking_id=b["id"],
                patient=pid,
            )
            c.state["realtime_revision"] += 1
        return order
    if path == "hold":
        if c.state["amendment_stage"] != "revision":
            raise Conflict("Replacement protection opens in revision.")
        slot = c.slot(data.get("slot_id"))
        if not slot:
            raise Conflict("Unknown replacement time.")
        previous = active_hold(c, slot["id"])
        if (
            previous
            and previous["patient"] == pid
            and previous["replaces_booking_id"] == data.get("replaces_booking_id")
            and (
                pid == c.state["patient"]["id"]
                or previous["service"] == data.get("service_id")
            )
        ):
            return previous
        service, oldid, h = replacement_context(c, pid, slot, data.get("service_id"))
        if oldid != data.get("replaces_booking_id"):
            raise Conflict(
                "Use the current booking reference for the appointment being replaced."
            )
        if h:
            return h
        h = dict(
            id=new_id("RHL"),
            slot_id=slot["id"],
            patient=pid,
            service=service,
            replaces_booking_id=oldid,
            state="active",
            created_epoch=c.clock(),
            expires_epoch=c.clock() + HOLD,
        )
        r["holds"].append(h)
        c.state["realtime_revision"] += 1
        c.log("priority_hold_created", hold_id=h["id"], slot_id=slot["id"], patient=pid)
        return h
    if path == "release-hold":
        h = next(
            (
                h
                for h in r["holds"]
                if h["id"] == data.get("hold_id") and h["patient"] == pid
            ),
            None,
        )
        if not h:
            raise Conflict("Unknown replacement protection.")
        if h["state"] == "active":
            wave = restricted_wave(c, h["slot_id"])
            if wave and wave.get("offers"):
                now = c.clock()
                due = now + 30
                if c.transfer_claim_seconds == 90:
                    due = max(due, wave["closes_epoch"])
                h.update(
                    state="releasing",
                    release_requested_epoch=now,
                    release_due_epoch=due,
                )
                c.log(
                    "priority_hold_release_requested",
                    hold_id=h["id"],
                    slot_id=h["slot_id"],
                )
            else:
                h["state"] = "released"
            c.state["realtime_revision"] += 1
        return h
    raise Conflict("Unknown rebooking action")

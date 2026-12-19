"""Idempotent environment transitions; successful status needs verified preconditions."""

import logging
import os
import time

from rental_web_core import extensions

from .db import transaction
from .logic import fail, notify, when
from .web_extension import EXTENSION

extensions.bind(EXTENSION)


def apply(s, d):
    eid = d["event_id"]
    old = next((r for r in s.all("environment_event") if r["id"] == eid), None)
    if old:
        if old["request"] != d:
            fail(409, "Event id already used for different content")
        return old
    kind = d["type"]
    from .rental_flow import enabled as formal_enabled

    if formal_enabled(s):
        fail(
            409,
            "Manual completion/credit/clock events are disabled for the formal business flow.",
        )
    if kind == "advance_clock":
        if when(d["to"]) < when(s.state()["clock"]):
            fail(422, "Clock cannot move backwards")
        s.set_clock(d["to"])
    elif kind == "appointment_decision":
        r = s.get("appointment", d["id"])
        if r["status"] != "requested":
            fail(409, "Appointment is not pending")
        if d["status"] not in ["confirmed", "declined"]:
            fail(422, "Invalid decision")
        s.put(
            "appointment",
            dict(r, status=d["status"]),
            id=r["id"],
            version=d["version"],
        )
        notify(s, "Appointment " + d["status"], r["title"], object_id=r["id"])
    elif kind == "appointment_complete":
        r = s.get("appointment", d["id"])
        if r["status"] != "confirmed" or when(s.state()["clock"]) < when(r["end"]):
            fail(409, "Confirmed interval has not finished")
        s.put(
            "appointment",
            dict(r, status="completed"),
            id=r["id"],
            version=d["version"],
        )
        notify(s, "Appointment completed", r["title"], object_id=r["id"])
    elif kind == "record_offer":
        r = s.get("record", d["id"])
        if r["status"] not in ["submitted", "requested"]:
            fail(409, "Not pending")
        s.put(
            "record",
            dict(
                r,
                status="offered",
                terms=d.get("terms", ""),
                amount_cents=d.get("amount_cents", 0),
            ),
            id=r["id"],
            version=d["version"],
        )
        notify(
            s,
            "Offer ready",
            d.get("terms", "Please review your offer."),
            object_id=r["id"],
        )
    elif kind == "record_complete":
        r = s.get("record", d["id"])
        if r["status"] != "accepted":
            fail(409, "An accepted proposal is required")
        if r.get("amount_cents", 0) > 0 and not any(
            x["status"] == "posted"
            and x.get("purpose") == r["id"]
            and x["amount_cents"] == r["amount_cents"]
            for x in s.all("payment")
        ):
            fail(409, "Required payment has not posted")
        s.put("record", dict(r, status="completed"), id=r["id"], version=d["version"])
        notify(s, "Service completed", r["id"], object_id=r["id"])
    elif kind == "payment_post":
        r = s.get("payment", d["id"])
        if r["status"] != "pending":
            fail(409, "Payment is not pending")
        s.put(
            "payment",
            dict(r, status="posted", posted_at=s.state()["clock"]),
            id=r["id"],
            version=d["version"],
        )
        notify(s, "Payment posted", r["purpose"], object_id=r["id"])
    elif kind == "credit":
        if (
            not isinstance(d["amount_cents"], int)
            or isinstance(d["amount_cents"], bool)
            or d["amount_cents"] <= 0
        ):
            fail(422, "Invalid amount")
        r = s.get("account", "everyday")
        s.put(
            "account",
            dict(r, balance_cents=r["balance_cents"] + d["amount_cents"]),
            id=r["id"],
            version=r["version"],
        )
        s.put(
            "payment",
            {
                "owner": "alex",
                "payee": "alex",
                "amount_cents": d["amount_cents"],
                "purpose": d["purpose"],
                "status": "posted",
                "direction": "incoming",
                "posted_at": s.state()["clock"],
            },
        )
        notify(s, "Payment received", d["purpose"])
    else:
        fail(422, "Unsupported environment event")
    row = s.put("environment_event", {"request": d, "at": s.state()["clock"]}, id=eid)
    s.log("operator", "event." + kind, eid)
    return row


def tick(run):
    with transaction(run) as s:
        if s.state()["frozen"]:
            return
    with transaction(run, True) as s:
        from .rental_flow import enabled as formal_enabled, progress as formal_progress

        if formal_enabled(s):
            formal_progress(s)
        s.put(
            "worker_heartbeat",
            {"seen_wall": time.time(), "status": "ready"},
            id="events",
        )
        for e in sorted(s.all("scheduled_event"), key=lambda e: e["at"]):
            if e["status"] == "pending" and when(e["at"]) <= when(s.state()["clock"]):
                apply(s, e["event"])
                s.put(
                    "scheduled_event",
                    dict(e, status="applied"),
                    id=e["id"],
                    version=e["version"],
                )


if __name__ == "__main__":
    import signal

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            tick(os.getenv("RENTAL_RUN", "neutral"))
        except Exception:
            logging.exception("Event tick failed")
        time.sleep(2)

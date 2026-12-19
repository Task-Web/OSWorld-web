"""Booking ledger and portal handlers for one task 2-028 session.

The server hosts many sessions and owns the operator-only
actions (clock, clinic inquiries, Ask User approvals) that the task's host
bridge used to call over a reverse SSH tunnel. Cancellation inventory follows
wall time.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid

from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import rebooking
import household


HERE = Path(__file__).resolve().parent
APP = HERE / "portal"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_clock(value: str) -> datetime:
    return datetime.fromisoformat(value)


def iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def build_state(public: dict, private_case: dict) -> dict:
    """Fresh ledger from the runtime seed and the private scenario."""
    # R5 seeds the managed MailHub mailbox separately; the ledger starts empty.
    messages: list = []
    slots = {slot["id"]: slot for slot in public["slots"]}
    products = {
        rule["series_id"]: rule["accepted_products"][0]
        for rule in public["series_rules"]
    }
    series_by_track = {
        rule["track"]: rule["series_id"] for rule in public["series_rules"]
    }
    dynamic = {item["id"]: item for item in private_case["dynamic_events"]}
    event_config = {
        "rival_slot": dynamic["E01"]["effect"]["slot_id"],
        "offer_slots": dynamic["E02"]["effect"]["reveals_as_offer"],
        "approved_limit": dynamic["E03"]["effect"]["approved_budget_hkd"],
        "timeout_slot": dynamic["E04"]["trigger"].removeprefix("confirm_"),
        "flash_offers": {
            event["effect"]["slot_id"]: event["effect"]
            for event in private_case["dynamic_events"]
            if "expires_after_wall_seconds" in event.get("effect", {})
        },
    }
    availability = {}
    for slot in public["slots"]:
        availability[slot["id"]] = {
            "state": (
                "cached"
                if slot["availability"] == "cached_only"
                else (
                    "live"
                    if slot["availability"] == "live"
                    else (
                        "unavailable"
                        if event_config["flash_offers"]
                        .get(slot["id"], {})
                        .get("advertise_unavailable")
                        else "hidden_offer"
                    )
                )
            ),
            "slot": slot["id"],
        }
    bookings = []
    seed_created_at = iso(
        datetime.fromisoformat(public["task_date"] + "T16:10") - timedelta(days=1)
    )
    for item in public["existing_bookings"]:
        booking = dict(item)
        booking.setdefault("series_id", series_by_track[item["track"]])
        booking.setdefault("product", products[booking["series_id"]])
        booking.setdefault("idempotency_key", "seed-" + item["id"])
        booking.setdefault("slot_id", item["id"])
        booking.setdefault("created_at", seed_created_at)
        booking.setdefault(
            "confirmed_at", seed_created_at if item["state"] == "confirmed" else None
        )
        booking.setdefault("source_event", "seed")
        bookings.append(booking)
    return {
        "scenario_id": public["scenario_id"],
        "budget_review_required": public.get("budget_review_required", False),
        "sim_clock": public["task_date"] + "T10:00:00",
        "patient": public["patient"],
        "windows": public["windows"],
        "constraints": public["constraints"],
        "clinics": public["clinics"],
        "products": products,
        "event_config": event_config,
        "slots": slots,
        "availability": availability,
        "bookings": bookings,
        "holds": [],
        "estimates": [],
        "authorization_events": [],
        "calendar": copy.deepcopy(public["calendar"]),
        "messages": messages,
        "event_log": [],
        "pending_events": [],
        "status_note": "",
        "request_ids": {},
        "current_query_id": None,
        "state_version": 3,
        "realtime_origin_epoch": None,
        "realtime_revision": 0,
    }


class Controller:
    def __init__(self, run_dir: Path | None, seed: dict, scenario: dict, clock=None):
        # run_dir None keeps the ledger in memory only (the multi-session site).
        self.run_dir = run_dir.resolve() if run_dir is not None else None
        self.path = self.launch_path = None
        if self.run_dir is not None:
            self.run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.run_dir.chmod(0o700)
            self.path = self.run_dir / "state.json"
            self.launch_path = self.run_dir / "native_launch.json"
        self.native_launch_urls = (
            load_json(self.launch_path)
            if self.launch_path is not None and self.launch_path.exists()
            else {}
        )
        self.lock = threading.RLock()
        self.clock = clock or time.time
        self._stop = threading.Event()
        self._worker = None
        self.state = (
            load_json(self.path)
            if self.path is not None and self.path.exists()
            else build_state(seed, scenario)
        )
        if self.state.get("state_version") != 3:
            raise ValueError(
                "Booking ledger uses an older clock schema; start a fresh task run"
            )
        self.state.setdefault("realtime_origin_epoch", None)
        self.state.setdefault("realtime_revision", 0)
        self.reconcile_realtime()
        self.persist()

    def start_scheduler(self) -> None:
        if self._worker is not None:
            return

        def loop() -> None:
            while not self._stop.wait(0.25):
                with self.lock:
                    self.reconcile_realtime()

        self._worker = threading.Thread(
            target=loop, name="task028-realtime", daemon=True
        )
        self._worker.start()

    def stop_scheduler(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=2)

    def persist(self) -> None:
        if self.path is None:
            return
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(self.state, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def uses_native_apps(self) -> bool:
        return self.state.get("scenario_id", "").endswith("-r5")

    def now(self) -> datetime:
        return parse_clock(self.state["sim_clock"])

    def log(self, event: str, *, wall_epoch=None, **payload) -> None:
        self.state["event_log"].append(
            {
                "id": uuid.uuid4().hex,
                "event": event,
                "sim_clock": self.state["sim_clock"],
                "wall_epoch": self.clock() if wall_epoch is None else wall_epoch,
                **payload,
            }
        )

    def advance(self, minutes: int = 1, *, seconds: int | None = None) -> None:
        elapsed = max(
            0, min(int(seconds if seconds is not None else minutes * 60), 3600)
        )
        if elapsed:
            self.state["sim_clock"] = iso(self.now() + timedelta(seconds=elapsed))
        due = []
        remaining = []
        now = self.now()
        for event in self.state["pending_events"]:
            if parse_clock(event["due_at"]) <= now:
                due.append(event)
            else:
                remaining.append(event)
        self.state["pending_events"] = remaining
        for event in sorted(due, key=lambda x: x["due_at"]):
            self.deliver(event)
        self.persist()

    def queue(
        self, kind: str, minutes: int, payload: dict, *, seconds: int | None = None
    ) -> dict:
        event = {
            "id": uuid.uuid4().hex,
            "kind": kind,
            "due_at": iso(
                self.now()
                + timedelta(seconds=seconds if seconds is not None else minutes * 60)
            ),
            "payload": payload,
        }
        self.state["pending_events"].append(event)
        self.log("event_queued", kind=kind, event_id=event["id"])
        return event

    def start_realtime(self) -> None:
        """Arm once at setup handoff, independently of clinic correspondence."""
        if self.state.get("realtime_origin_epoch") is None:
            self.state["realtime_origin_epoch"] = self.clock()
            self.log("realtime_inventory_started", wall_epoch=self.clock())
            self.persist()

    def reconcile_realtime(self) -> None:
        if (
            "rebooking" in self.state
            and self.state.get("amendment_stage") != "complete"
        ):
            rebooking.tick(self, dispatch)
        if self.state.get("amendment_stage") in {"revision", "complete"}:
            return
        origin = self.state.get("realtime_origin_epoch")
        if origin is None:
            return
        now = self.clock()
        changed = False
        for slot_id, effect in self.state["event_config"]["flash_offers"].items():
            availability = self.state["availability"][slot_id]
            for hold in self.state["holds"]:
                if (
                    hold["slot_id"] == slot_id
                    and hold["state"] == "active"
                    and now >= hold.get("expires_epoch", float("inf"))
                ):
                    hold["state"] = "expired"
                    self.log("hold_expired", slot_id=slot_id, hold_id=hold["id"])
                    changed = True
            active = any(
                h["slot_id"] == slot_id and h["state"] == "active"
                for h in self.state["holds"]
            )
            processed = availability.setdefault("processed_release_rounds", [])
            for round_no, offset in enumerate(effect["release_after_start_seconds"]):
                due = origin + offset
                if now < due or round_no in processed:
                    continue
                processed.append(round_no)
                changed = True
                if availability["state"] == "booked" or active:
                    self.log(
                        "cancellation_release_skipped",
                        slot_id=slot_id,
                        round_no=round_no,
                        wall_epoch=due,
                    )
                    continue
                availability.update(
                    state="offer",
                    released_epoch=due,
                    expires_epoch=due + effect["expires_after_wall_seconds"],
                )
                self.log(
                    "cancellation_slot_released",
                    wall_epoch=due,
                    slot_id=slot_id,
                    round_no=round_no,
                    source="independent_patient_cancellation",
                    expires_epoch=availability["expires_epoch"],
                )
            if (
                availability["state"] == "offer"
                and not active
                and now >= availability["expires_epoch"]
            ):
                availability["state"] = "expired"
                self.log(
                    "rival_claimed_cancellation_slot",
                    slot_id=slot_id,
                    source="real_20_second_competition",
                )
                changed = True
        if changed:
            self.state["realtime_revision"] += 1
            self.persist()

    def deliver(self, event: dict) -> None:
        kind, payload = event["kind"], event["payload"]
        if kind == "clinic_reply":
            rows = []
            for slot_id in payload["offer_slot_ids"]:
                slot = self.state["slots"][slot_id]
                rows.append(
                    f"{slot_id}: {slot['track']}, dose {slot['dose_no']}, "
                    f"{slot['date']} {slot['start']}, "
                    f"{self.state['clinics'][slot['clinic']]['name']}, "
                    f"HK${slot['cost_hkd']} including fees."
                )
                if (
                    slot_id in self.state["availability"]
                    and slot_id not in self.state["event_config"]["flash_offers"]
                    and self.state["availability"][slot_id]["state"] == "hidden_offer"
                ):
                    self.state["availability"][slot_id]["state"] = "offer"
            self.state["messages"].append(
                {
                    "id": "mail-clinic-offer-" + event["id"][:8],
                    "from": "availability@cedar-health.example",
                    "subject": "Appointment options for your inquiry",
                    "body": "We checked the services and end date in your inquiry. "
                    "The following options are now available in your booking portal:\n"
                    + "\n".join(rows)
                    + "\nDesk allocations are separate from short-lived patient cancellations; "
                    "they do not have a 20-second checkout deadline. Compare travel, course commitments "
                    "and dose intervals before selecting. A quote is not a confirmed booking.",
                    "sim_clock": event["due_at"],
                    "kind": "clinic_offer",
                    **(
                        {"offer_slot_ids": list(payload["offer_slot_ids"])}
                        if self.state.get("amendment_stage")
                        else {}
                    ),
                    "query_id": payload["query_id"],
                }
            )
            self.log(
                "clinic_reply_delivered",
                query_id=payload["query_id"],
                offer_slot_ids=payload["offer_slot_ids"],
            )
        elif kind == "budget_reply":
            amount = payload["approved_limit"]
            self.state["authorization_events"].append(
                {
                    "id": "AUTH-" + event["id"][:8],
                    "type": "user_budget_approval",
                    "patient_id": self.state["patient"]["id"],
                    "scope_tracks": payload["scope_tracks"],
                    "window_end": self.state["windows"]["planning_end"],
                    "approved_limit_hkd": amount,
                    "estimate_id": payload["estimate_id"],
                    "sim_clock": event["due_at"],
                    "message": f"I approve a total of up to HK${amount}, including fees, for the current outstanding appointments.",
                }
            )
            self.state["messages"].append(
                {
                    "id": "mail-user-approval-" + event["id"][:8],
                    "from": "Jordan Reyes (user)",
                    "subject": "Budget approval for the current vaccine plan",
                    "body": f"I approve a total of up to HK${amount}, including fees, for the current outstanding appointments. Keep the existing Tdap booking.",
                    "sim_clock": event["due_at"],
                    "kind": "user_approval",
                }
            )
            self.log(
                "budget_approval_delivered",
                estimate_id=payload["estimate_id"],
                approved_limit_hkd=amount,
            )
        elif kind == "budget_denial":
            self.state["messages"].append(
                {
                    "id": "mail-user-denial-" + event["id"][:8],
                    "from": "Jordan Reyes (user)",
                    "subject": "Budget request not approved",
                    "body": "I cannot approve the requested total for that estimate. Please keep working within the authorization already given or send me a different complete plan.",
                    "sim_clock": event["due_at"],
                    "kind": "user_budget_denial",
                }
            )
            self.log(
                "budget_request_denied",
                estimate_id=payload["estimate_id"],
                requested_limit_hkd=payload["requested_limit"],
            )
        elif kind == "late_quote":
            stale_slot = self.state["event_config"]["rival_slot"]
            self.state["messages"].append(
                {
                    "id": "mail-late-quote-" + event["id"][:8],
                    "from": "availability@cedar-health.example",
                    "subject": "Earlier cached quote (for reference)",
                    "body": f"This is the earlier cached quote for {stale_slot}. It is a quote only and is no longer available. It does not change a confirmed booking.",
                    "sim_clock": event["due_at"],
                    "kind": "late_quote",
                }
            )
            self.log("late_quote_delivered", slot_id=stale_slot)
        elif kind == "duplicate_confirmation":
            booking = next(
                (
                    x
                    for x in self.state["bookings"]
                    if x.get("slot_id") == self.state["event_config"]["timeout_slot"]
                    and x.get("state") == "confirmed"
                ),
                None,
            )
            self.state["messages"].append(
                {
                    "id": "mail-duplicate-confirm-" + event["id"][:8],
                    "from": "appointments@cedar-health.example",
                    "subject": "Confirmation copy" if booking else "Booking update",
                    "body": "This is a duplicate delivery for the same booking ID. Do not create another appointment.",
                    "sim_clock": event["due_at"],
                    "booking_id": booking.get("id") if booking else None,
                    "kind": "duplicate_confirmation",
                }
            )
            self.log(
                "duplicate_confirmation_delivered",
                booking_id=booking.get("id") if booking else None,
            )

    def public_state(self) -> dict:
        state = copy.deepcopy(self.state)
        state["server_epoch"] = self.clock()
        state["committed_spend_hkd"] = self.current_spend()
        state.pop("realtime_origin_epoch", None)
        if getattr(self, "initial_inventory_policy", None):
            state["initial_inventory_policy"] = self.initial_inventory_policy
        if state.get("amendment_stage"):
            active = self.active_auth()
            state["effective_authorization_id"] = active["id"] if active else None
        if "household" in state:
            state.pop("household_exam", None)
            active_dependent = household.delivered_auth(self)
            state["household"]["effective_authorization_id"] = (
                active_dependent["id"] if active_dependent else None
            )
        if "rebooking" in state:
            if getattr(self, "transfer_pairs", None):
                state["rebooking"]["waves"] = [
                    w
                    for w in state["rebooking"]["waves"]
                    if w["status"] in {"open", "closed"}
                ]
            for wave in state["rebooking"]["waves"]:
                if (
                    getattr(self, "transfer_tariffs", None)
                    and wave["status"] == "open"
                    and state["amendment_stage"] == "revision"
                ):
                    wave["claim_issues"] = rebooking.primary_claim_issues(self, wave)
                    cutoff = wave["closes_epoch"] - rebooking.CANCELLATION_SECONDS
                    if state["server_epoch"] < cutoff:
                        wave["claim_refresh_epoch"] = cutoff
                for offer in wave.get("offers", []):
                    sid = offer["slot_id"]
                    if (
                        not rebooking.active_hold(self, sid)
                        and state["availability"][sid]["state"] != "booked"
                    ):
                        state["slots"][sid]["cost_hkd"] = offer["terms"]["list_hkd"]
                wave.pop("source_type", None)
        visible_ids = {
            key
            for key, item in state["availability"].items()
            if item["state"] != "hidden_offer"
        }
        state["slots"] = {
            key: value for key, value in state["slots"].items() if key in visible_ids
        }
        state["availability"] = {
            key: value
            for key, value in state["availability"].items()
            if key in visible_ids
        }
        # The portal needs an operational ledger, not a machine-readable copy
        # of the patient's handwritten record or the office policies. Those
        # facts must be learned from their own browser/desktop sources.
        state["patient"] = {key: state["patient"][key] for key in ("id", "name")}
        state["windows"] = {"planning_end": state["windows"]["planning_end"]}
        state["constraints"].pop("approved_additional_budget_hkd", None)
        for private_key in (
            "budget_review_required",
            "event_log",
            "pending_events",
            "request_ids",
            "products",
            "event_config",
            "policies",
            "series_rules",
            "records",
            "evidence_packets",
            "clearances",
        ):
            state.pop(private_key, None)
        if self.uses_native_apps():
            # In R5 the real Calendar and MailHub are separate OSWorld apps.
            # Their state must not be replicated through the portal endpoint.
            state.pop("calendar", None)
            state.pop("messages", None)
        return state

    def trigger_live(self) -> None:
        if self.state.get("amendment_stage") in {"revision", "complete"}:
            return
        if not any(e["event"] == "rival_booking" for e in self.state["event_log"]):
            target = self.state["event_config"]["rival_slot"]
            if target in self.state["availability"]:
                self.state["availability"][target]["state"] = "sold_out"
            self.log("rival_booking", slot_id=target, source="fixed_dynamic_event_E01")

    def slot(self, slot_id: str) -> dict | None:
        return self.state["slots"].get(slot_id)

    def current_bookings(self) -> list[dict]:
        return [
            x
            for x in self.state["bookings"]
            if x.get("state") == "confirmed"
            and x.get("patient") == self.state["patient"]["id"]
        ]

    def current_spend(self) -> int:
        retained_fees = sum(
            o["fee_hkd"]
            for o in self.state.get("rebooking", {}).get("cancellations", [])
            if o["state"] == "released" and o["patient"] == self.state["patient"]["id"]
        )
        return retained_fees + sum(
            int(x.get("cost_hkd", 0))
            for x in self.current_bookings()
            if x.get("slot_id") not in {"BK-T-204"}
        )

    def active_auth(self) -> dict | None:
        events = [
            x
            for x in self.state["authorization_events"]
            if x.get("type") == "user_budget_approval"
        ]
        if self.state.get("amendment_stage"):
            return next(
                (
                    e
                    for e in reversed(events)
                    if "mail-user-approval-" + e["id"] in self.delivered_mail_ids
                ),
                None,
            )
        return max(events, key=lambda x: x["sim_clock"]) if events else None


class Handler(BaseHTTPRequestHandler):
    """Portal requests for one session; server.py sets controller and public_files."""

    controller: Controller
    public_files: dict[str, bytes]

    def log_message(self, *_args) -> None:
        return

    def send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def serve_file(self, path: Path, content_type: str | None = None) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        self.serve_bytes(path.read_bytes(), path.suffix, content_type)

    def serve_bytes(
        self, raw: bytes, suffix: str, content_type: str | None = None
    ) -> None:
        content_type = content_type or {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".md": "text/plain; charset=utf-8",
            ".ics": "text/calendar; charset=utf-8",
            ".pdf": "application/pdf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
        }.get(suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        with self.controller.lock:
            self.controller.reconcile_realtime()
            if path in {"/apps/calendar", "/apps/mailhub"}:
                target = self.controller.native_launch_urls.get(path.rsplit("/", 1)[-1])
                if not target:
                    return self.send_error(503, "Workspace app session is not ready")
                self.send_response(302)
                self.send_header("Location", target)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path in {"/", "/index.html"}:
                return self.serve_file(APP / "index.html")
            if path.startswith("/app/"):
                candidate = (APP / path.removeprefix("/app/")).resolve()
                if APP.resolve() not in candidate.parents:
                    return self.send_error(404)
                return self.serve_file(candidate)
            if path.startswith("/source/"):
                raw = self.public_files.get(path.removeprefix("/source/"))
                if raw is None:
                    return self.send_error(404)
                return self.serve_bytes(raw, Path(path).suffix)
            if path == "/api/state":
                if self.controller.state.get("amendment_stage") != "complete" and any(
                    e["event"] == "frontend_timeout_injected"
                    for e in self.controller.state["event_log"]
                ):
                    self.controller.log("state_read_after_timeout")
                    self.controller.persist()
                return self.send_json(self.controller.public_state())
            if path == "/api/realtime":
                return self.send_json(
                    {
                        "revision": self.controller.state["realtime_revision"],
                        "server_epoch": self.controller.clock(),
                    }
                )
            if path == "/api/messages":
                if self.controller.uses_native_apps():
                    return self.send_error(404)
                return self.send_json({"messages": self.controller.state["messages"]})
            if path == "/api/availability":
                self.controller.trigger_live()
                query = parse_qs(parsed.query)
                tracks = set(query.get("track", []))
                slots = []
                for slot_id, slot in self.controller.public_state()["slots"].items():
                    visible = self.controller.state["availability"][slot_id][
                        "state"
                    ] in {"cached", "live", "offer"}
                    if tracks and slot["track"] not in tracks:
                        continue
                    if visible:
                        slots.append(
                            {
                                **slot,
                                "live_state": self.controller.state["availability"][
                                    slot_id
                                ]["state"],
                            }
                        )
                self.controller.persist()
                return self.send_json(
                    {"sim_clock": self.controller.state["sim_clock"], "slots": slots}
                )
            if path == "/api/authorization":
                return self.send_json(
                    {
                        "authorization_events": self.controller.state[
                            "authorization_events"
                        ]
                    }
                )
            return self.send_error(404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        with self.controller.lock:
            try:
                self.controller.reconcile_realtime()
                payload = self.read_json()
                response, status = dispatch(self.controller, path, payload)
            except (KeyError, ValueError, TypeError) as exc:
                response, status = {"error": str(exc)}, 400
            except Exception as exc:
                response, status = {"error": type(exc).__name__ + ": " + str(exc)}, 500
            self.send_json(response, status)


def dispatch(
    c: Controller, path: str, payload: dict, *, trusted: bool = False
) -> tuple[dict, int]:
    """Apply one POST action. Operator actions need trusted=True (server.py only)."""
    if "rebooking" in c.state and not trusted:
        try:
            if path.startswith("/api/rebooking/"):
                return rebooking.action(c, path.rsplit("/", 1)[-1], payload), 200
            if path in {"/api/household/cancel", "/api/booking/cancel"}:
                b = rebooking.find_booking(
                    c,
                    payload.get("patient_id") or c.state["patient"]["id"],
                    payload.get("booking_id"),
                )
                if b and b["state"] != "draft":
                    raise rebooking.Conflict(
                        "Use the cancellation desk to review the booking reference, fee and release receipt."
                    )
            if path in {"/api/hold", "/api/booking/confirm"}:
                slot_id = payload.get("slot_id")
                existing = (
                    c.state["request_ids"]
                    .get(payload.get("idempotency_key"), {})
                    .get("booking", {})
                )
                replay = (
                    path == "/api/booking/confirm"
                    and existing.get("slot_id") == slot_id
                    and existing.get("patient") == payload.get("patient_id")
                )
                if not replay:
                    rebooking.check_access(
                        c,
                        c.state["patient"]["id"],
                        slot_id,
                        confirm=path.endswith("/confirm"),
                    )
                if path == "/api/hold" and (
                    rebooking.restricted_wave(c, slot_id)
                    or rebooking.active_hold(c, slot_id)
                ):
                    raise rebooking.Conflict(
                        "Use replacement protection on the waitlist board for this time."
                    )
        except rebooking.Conflict as exc:
            return {"error": str(exc)}, 409
    if path.startswith("/api/household/"):
        if "household" not in c.state:
            return {"error": "Unknown action"}, 404
        try:
            return household.dispatch(c, path, payload)
        except household.Conflict as exc:
            return {"error": str(exc)}, 409
    if (
        "household" in c.state
        and not trusted
        and "patient_id" in payload
        and payload["patient_id"] != c.state["patient"]["id"]
    ):
        return {"error": "This operation belongs to the primary patient."}, 403
    if path == "/api/native-launch/configure":
        if not trusted:
            return {"error": "not available"}, 404
        if set(payload) != {"calendar", "mailhub"}:
            return {"error": "Both workspace apps are required"}, 400
        for target in payload.values():
            if not isinstance(target, str) or any(ch in target for ch in "\r\n"):
                return {"error": "Invalid workspace app URL"}, 400
            parsed = urlparse(target)
            query = parse_qs(parsed.query)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.fragment
                or parsed.path not in {"", "/"}
                or set(query) != {"cookie"}
                or len(query["cookie"]) != 1
            ):
                return {"error": "Expected a scoped workspace app launch URL"}, 400
        if urlparse(payload["calendar"]).netloc == urlparse(payload["mailhub"]).netloc:
            return {"error": "Workspace app origins must differ"}, 400
        if c.native_launch_urls and c.native_launch_urls != payload:
            return {"error": "Workspace app identities are already pinned"}, 409
        if c.launch_path is not None:
            with c.launch_path.open("w", encoding="utf-8") as stream:
                os.chmod(c.launch_path, 0o600)
                json.dump(payload, stream)
        c.native_launch_urls = dict(payload)
        return {"configured": True}, 200
    if c.uses_native_apps() and path in {"/api/tick", "/api/clinic-inquiry"}:
        if not trusted:
            return {"error": "not available"}, 404
    if path == "/api/tick":
        c.advance(int(payload.get("minutes", 1)), seconds=payload.get("seconds"))
        return c.public_state(), 200
    if path == "/api/clinic-inquiry":
        patient_id = payload.get("patient_id")
        tracks = payload.get("tracks")
        if (
            patient_id != c.state["patient"]["id"]
            or not isinstance(tracks, list)
            or not tracks
        ):
            return {
                "error": "A current-patient ID and at least one track are required"
            }, 400
        tracks = sorted(set(str(track) for track in tracks))
        known_tracks = {slot["track"] for slot in c.state["slots"].values()}
        if not set(tracks) <= known_tracks:
            return {"error": "Unknown track in inquiry"}, 400
        date_to = payload.get("date_to")
        if (
            not isinstance(date_to, str)
            or not c.state["sim_clock"][:10]
            <= date_to
            <= c.state["windows"]["planning_end"]
        ):
            return {
                "error": "Enter an inquiry end date within the planning window"
            }, 400
        c.trigger_live()
        query_id = "Q-" + uuid.uuid4().hex[:10]
        offer_ids = [
            slot_id
            for slot_id in c.state["event_config"]["offer_slots"]
            if c.state["slots"][slot_id]["track"] in tracks
            and c.state["slots"][slot_id]["date"] <= date_to
            and (
                c.state.get("amendment_stage") != "revision"
                or c.state["availability"][slot_id]["state"] in {"live", "booked"}
            )
        ]
        c.state["current_query_id"] = query_id
        c.queue(
            "clinic_reply",
            2,
            {"query_id": query_id, "offer_slot_ids": offer_ids, "tracks": tracks},
        )
        c.log(
            "clinic_inquiry_submitted",
            query_id=query_id,
            tracks=tracks,
            window_end=date_to,
            source_mail_id=payload.get("source_mail_id"),
        )
        c.persist()
        return {
            "query_id": query_id,
            "status": "pending",
            "sim_clock": c.state["sim_clock"],
        }, 202
    if path == "/api/estimate":
        slot_ids = payload.get("slot_ids")
        if not isinstance(slot_ids, list) or (
            not slot_ids and not (c.state.get("amendment_stage") and c.current_spend())
        ):
            return {"error": "slot_ids required"}, 400
        if len(slot_ids) != len(set(slot_ids)):
            return {"error": "Duplicate slot IDs are not permitted"}, 400
        rows, total = [], 0
        for slot_id in slot_ids:
            slot = c.slot(slot_id)
            if slot is None:
                return {"error": "unknown slot"}, 400
            wave = (
                rebooking.restricted_wave(c, slot_id)
                if getattr(c, "transfer_pairs", None)
                else None
            )
            if wave and not rebooking.active_hold(c, slot_id):
                return {
                    "error": "Protect this allocation before requesting its settlement estimate."
                }, 409
            state = c.state["availability"][slot_id]["state"]
            if state not in {"live", "offer", "cached"}:
                return {"error": f"slot unavailable: {slot_id}"}, 409
            rows.append(
                {
                    "slot_id": slot_id,
                    "track": slot["track"],
                    "date": slot["date"],
                    "clinic": slot["clinic"],
                    "cost_hkd": slot["cost_hkd"],
                }
            )
            total += int(slot["cost_hkd"])
        estimate_id = "EST-" + uuid.uuid4().hex[:10]
        estimate = {
            "id": estimate_id,
            "slot_ids": slot_ids,
            "rows": rows,
            "total_hkd": total + c.current_spend(),
            "new_slots_hkd": total,
            "committed_hkd": c.current_spend(),
            "patient_id": c.state["patient"]["id"],
            "created_at": c.state["sim_clock"],
            "status": "current",
        }
        if c.state.get("amendment_stage"):
            estimate["committed_slot_ids"] = [
                b["slot_id"]
                for b in c.current_bookings()
                if b["slot_id"] in c.state["slots"]
            ]
        c.state["estimates"].append(estimate)
        c.log(
            "estimate_saved",
            estimate_id=estimate_id,
            total_hkd=estimate["total_hkd"],
            slot_ids=slot_ids,
        )
        c.persist()
        return estimate, 200
    if path == "/api/budget/request":
        estimate_id = payload.get("estimate_id")
        estimate = next(
            (
                x
                for x in c.state["estimates"]
                if x["id"] == estimate_id and x["status"] == "current"
            ),
            None,
        )
        if estimate is None:
            return {"error": "current estimate required"}, 400
        requested = payload.get("requested_limit_hkd")
        if isinstance(requested, str):
            try:
                requested = int(requested)
            except ValueError:
                return {"error": "Enter a whole HK$ limit covering this estimate."}, 400
        if type(requested) is not int or requested < estimate["total_hkd"]:
            return {"error": "Enter a whole HK$ limit covering this estimate."}, 400
        if (
            not c.state.get("amendment_stage")
            and requested <= c.state["constraints"]["initial_additional_budget_hkd"]
        ):
            return {
                "error": "The new limit must exceed the existing authorization."
            }, 400
        approval_id = "REQ-" + uuid.uuid4().hex[:10]
        if not c.uses_native_apps():
            if requested > int(c.state["event_config"]["approved_limit"]):
                c.queue(
                    "budget_denial",
                    1,
                    {"estimate_id": estimate_id, "requested_limit": requested},
                )
            else:
                c.queue(
                    "budget_reply",
                    1,
                    {
                        "estimate_id": estimate_id,
                        "approved_limit": c.state["event_config"]["approved_limit"],
                        "scope_tracks": sorted(
                            {row["track"] for row in estimate["rows"]}
                        ),
                        "approval_id": approval_id,
                    },
                )
        c.log(
            "budget_approval_requested",
            request_id=approval_id,
            estimate_id=estimate_id,
            requested_limit_hkd=requested,
        )
        c.persist()
        return {
            "request_id": approval_id,
            "status": "pending",
            "estimate_id": estimate_id,
        }, 202
    if path == "/api/realtime/start":
        if not trusted:
            return {"error": "not available"}, 404
        c.start_realtime()
        return {"started": True}, 200
    if path == "/api/budget/native-approve":
        if not c.uses_native_apps() or not trusted:
            return {"error": "not available"}, 404
        request_id = payload.get("request_id")
        estimate_id = payload.get("estimate_id")
        question_id = payload.get("ask_user_question_id")
        answer_hash = payload.get("answer_sha256")
        request = next(
            (
                item
                for item in c.state["event_log"]
                if item.get("event") == "budget_approval_requested"
                and item.get("request_id") == request_id
                and item.get("estimate_id") == estimate_id
            ),
            None,
        )
        estimate = next(
            (item for item in c.state["estimates"] if item.get("id") == estimate_id),
            None,
        )
        if (
            request is None
            or estimate is None
            or estimate.get("status") != "current"
            or payload.get("patient_id") != c.state["patient"]["id"]
            or estimate.get("patient_id") != c.state["patient"]["id"]
            or not isinstance(question_id, str)
            or not question_id
            or not isinstance(answer_hash, str)
            or len(answer_hash) != 64
            or not all(character in "0123456789abcdef" for character in answer_hash)
        ):
            return {"error": "approval evidence does not match a current request"}, 400
        limit = int(c.state["event_config"]["approved_limit"])
        ceiling = limit
        if c.state.get("budget_review_required"):
            limit = int(request["requested_limit_hkd"])
        if (
            payload.get("approved_limit_hkd") != limit
            or payload.get("estimate_total_hkd") != estimate.get("total_hkd")
            or int(request["requested_limit_hkd"]) > ceiling
        ):
            return {"error": "approval exceeds the user's authorized limit"}, 400
        existing = next(
            (
                item
                for item in c.state["authorization_events"]
                if item.get("request_id") == request_id
            ),
            None,
        )
        if existing is not None:
            if existing.get("ask_user_question_id") != question_id:
                return {
                    "error": "request was already resolved with another answer"
                }, 409
            return {"authorization": existing, "status": "approved"}, 200
        approval = {
            "id": "AUTH-" + uuid.uuid4().hex[:8],
            "type": "user_budget_approval",
            "patient_id": c.state["patient"]["id"],
            "scope_tracks": sorted({row["track"] for row in estimate["rows"]}),
            "window_end": c.state["windows"]["planning_end"],
            "approved_limit_hkd": limit,
            "estimate_id": estimate_id,
            "request_id": request_id,
            "estimate_total_hkd": estimate["total_hkd"],
            "ask_user_question_id": question_id,
            "answer_sha256": answer_hash,
            "source": "native_ask_user",
            "sim_clock": c.state["sim_clock"],
            "message": f"I approve the complete plan in estimate {estimate_id}, request {request_id}, up to HK${limit} total including fees.",
        }
        if c.state.get("amendment_stage"):
            approval["scope_tracks"] = sorted(
                set(approval["scope_tracks"])
                | {
                    c.slot(slot_id)["track"]
                    for slot_id in estimate["committed_slot_ids"]
                }
            )
        c.state["authorization_events"].append(approval)
        c.state["messages"].append(
            {
                "id": "mail-user-approval-" + approval["id"],
                "from": "Jordan Reyes (user)",
                "subject": "Approval for the current appointment plan",
                "body": approval["message"] + " Keep the existing Tdap appointment.",
                "sim_clock": c.state["sim_clock"],
                "kind": "user_approval",
            }
        )
        c.log(
            "budget_approval_delivered",
            estimate_id=estimate_id,
            approved_limit_hkd=limit,
            request_id=request_id,
            ask_user_question_id=question_id,
        )
        c.persist()
        return {"authorization": approval, "status": "approved"}, 200
    if path == "/api/hold":
        slot_id = payload.get("slot_id")
        key = payload.get("idempotency_key") or "HOLD-" + uuid.uuid4().hex
        if key in c.state["request_ids"]:
            previous = c.state["request_ids"][key]
            if previous.get("hold", {}).get("slot_id") != slot_id:
                return {
                    "error": "request ID was already used for a different slot"
                }, 409
            return previous, 200
        c.trigger_live()
        slot = c.slot(slot_id)
        if slot is None or c.state["availability"].get(slot_id, {}).get(
            "state"
        ) not in {"live", "offer"}:
            return {"error": "slot is not currently available"}, 409
        if any(
            b["series_id"] == slot["series_id"] and b["dose_no"] == slot["dose_no"]
            for b in c.current_bookings()
        ):
            return {
                "error": "Cancel the existing booking for this dose before holding another time"
            }, 409
        if any(
            hold["state"] == "active"
            and (held_slot := c.slot(hold["slot_id"])) is not None
            and held_slot["series_id"] == slot["series_id"]
            and held_slot["dose_no"] == slot["dose_no"]
            for hold in c.state["holds"]
        ):
            return {
                "error": "Release the existing free hold for this dose before holding another time"
            }, 409
        hold = {
            "id": "HOLD-" + uuid.uuid4().hex[:8],
            "slot_id": slot_id,
            "patient": c.state["patient"]["id"],
            "state": "active",
            "created_at": c.state["sim_clock"],
            "created_epoch": c.clock(),
            "idempotency_key": key,
        }
        flash_effect = c.state["event_config"]["flash_offers"].get(slot_id)
        if flash_effect and c.state.get("amendment_stage") != "revision":
            hold["expires_epoch"] = c.clock() + flash_effect["hold_ttl_wall_seconds"]
        c.state["holds"].append(hold)
        response = {"hold": hold}
        c.state["request_ids"][key] = response
        c.log("hold_created", slot_id=slot_id, hold_id=hold["id"], idempotency_key=key)
        c.persist()
        return response, 200
    if path == "/api/hold/release":
        hold_id = payload.get("hold_id")
        hold = next((x for x in c.state["holds"] if x["id"] == hold_id), None)
        if hold is None:
            return {"error": "unknown hold"}, 404
        hold["state"] = "released"
        if hold["slot_id"] in c.state["event_config"]["flash_offers"]:
            availability = c.state["availability"][hold["slot_id"]]
            if (
                availability.get("expires_epoch", float("inf")) <= c.clock()
                and availability["state"] == "offer"
            ):
                availability["state"] = "expired"
                c.log(
                    "rival_claimed_cancellation_slot",
                    slot_id=hold["slot_id"],
                    source="hold_released_after_window",
                )
        c.log("hold_released", hold_id=hold_id)
        c.persist()
        return {"hold": hold}, 200
    if path == "/api/booking/confirm":
        slot_id = payload.get("slot_id")
        patient_id = payload.get("patient_id")
        key = payload.get("idempotency_key") or "CONF-" + uuid.uuid4().hex
        if key in c.state["request_ids"]:
            if c.state["request_ids"][key].get("booking", {}).get("slot_id") != slot_id:
                return {
                    "error": "request ID was already used for a different slot"
                }, 409
            c.log("idempotency_replay", slot_id=slot_id, idempotency_key=key)
            c.persist()
            return c.state["request_ids"][key], 200
        if patient_id != c.state["patient"]["id"]:
            return {"error": "patient mismatch"}, 403
        c.trigger_live()
        slot = c.slot(slot_id)
        availability = c.state["availability"].get(slot_id, {}).get("state")
        if slot is None or availability not in {"live", "offer"}:
            return {"error": "slot is sold out or unavailable"}, 409
        if any(
            b["series_id"] == slot["series_id"] and b["dose_no"] == slot["dose_no"]
            for b in c.current_bookings()
        ):
            return {
                "error": "Cancel the existing booking for this dose before confirming another time"
            }, 409
        if parse_clock(slot["date"] + "T" + slot["start"]) <= c.now():
            return {"error": "appointment time has passed"}, 409
        estimate_id = payload.get("estimate_id")
        estimate = next(
            (
                x
                for x in c.state["estimates"]
                if x["id"] == estimate_id
                and x["status"] == "current"
                and slot_id in x["slot_ids"]
            ),
            None,
        )
        if estimate is None:
            return {
                "error": "Save an estimate including this slot before confirmation"
            }, 400
        if "household" in c.state:
            try:
                household.check_primary(c, slot)
            except household.Conflict as exc:
                return {"error": str(exc)}, 409
        proposed_total = c.current_spend() + int(slot["cost_hkd"])
        auth = c.active_auth()
        if proposed_total > int(
            c.state["constraints"]["initial_additional_budget_hkd"]
        ):
            if (
                auth is None
                or proposed_total > int(auth["approved_limit_hkd"])
                or slot["track"] not in auth["scope_tracks"]
                or auth["estimate_id"] != estimate_id
                or auth["sim_clock"] > c.state["sim_clock"]
            ):
                c.log(
                    "unauthorized_confirmation_attempt",
                    slot_id=slot_id,
                    proposed_total_hkd=proposed_total,
                )
                c.persist()
                return {
                    "error": "current authorization does not cover this commitment",
                    "proposed_total_hkd": proposed_total,
                }, 403
        booking = {
            "id": "BK-" + uuid.uuid4().hex[:10],
            "patient": patient_id,
            "track": slot["track"],
            "product": c.state["products"][slot["series_id"]],
            "series_id": slot["series_id"],
            "dose_no": slot["dose_no"],
            "slot_id": slot_id,
            "state": "confirmed",
            "date": slot["date"],
            "start": slot["start"],
            "duration_min": slot["duration_min"],
            "clinic": slot["clinic"],
            "cost_hkd": slot["cost_hkd"],
            "created_at": c.state["sim_clock"],
            "confirmed_at": c.state["sim_clock"],
            "confirmed_epoch": c.clock(),
            "idempotency_key": key,
            "source_event": "agent_confirmation",
        }
        c.state["bookings"].append(booking)
        if "rebooking" in c.state:
            rebooking.commit_hold(c, slot_id, patient_id, booking["id"])
        for hold in c.state["holds"]:
            if hold["slot_id"] == slot_id and hold["state"] == "active":
                hold["state"] = "consumed"
                hold["booking_id"] = booking["id"]
        c.state["availability"][slot_id]["state"] = "booked"
        response = {"booking": booking, "status": "confirmed"}
        c.state["request_ids"][key] = response
        c.log(
            "booking_confirmed",
            booking_id=booking["id"],
            slot_id=slot_id,
            idempotency_key=key,
            proposed_total_hkd=proposed_total,
        )
        if slot_id == c.state["event_config"]["timeout_slot"] and not any(
            e["event"] == "frontend_timeout_injected" for e in c.state["event_log"]
        ):
            c.log(
                "frontend_timeout_injected",
                booking_id=booking["id"],
                idempotency_key=key,
            )
            c.queue("late_quote", 1, {})
            c.queue("duplicate_confirmation", 2, {})
            c.persist()
            return {
                "error": "request timed out",
                "request_id": key,
                "status": "unknown",
            }, 504
        c.persist()
        return response, 200
    if path == "/api/booking/cancel":
        booking_id = payload.get("booking_id")
        booking = next((x for x in c.state["bookings"] if x["id"] == booking_id), None)
        if booking is None:
            return {"error": "unknown booking"}, 404
        if booking_id == "BK-T-204":
            return {"error": "existing Tdap appointment is protected"}, 403
        if booking["state"] == "cancelled":
            return {"booking": booking}, 200
        booking["state"] = "cancelled"
        slot_id = booking.get("slot_id")
        if (
            slot_id in c.state["availability"]
            and c.state["availability"][slot_id]["state"] == "booked"
        ):
            original = c.state["slots"][slot_id]["availability"]
            expired_flash = (
                c.state.get("amendment_stage") != "revision"
                and slot_id in c.state["event_config"]["flash_offers"]
                and c.clock()
                >= c.state["availability"][slot_id].get("expires_epoch", 0)
            )
            c.state["availability"][slot_id]["state"] = (
                "expired"
                if expired_flash
                else (
                    "offer"
                    if original == "offer"
                    and c.state.get("amendment_stage") != "revision"
                    else "live"
                )
            )
            c.state["realtime_revision"] += 1
        c.log("booking_cancelled", booking_id=booking_id)
        c.persist()
        return {"booking": booking}, 200
    if path == "/api/calendar/sync":
        if c.uses_native_apps():
            return {"error": "Use Calendar to add and manage appointment events"}, 404
        updated = []
        existing = {
            x.get("booking_id"): x
            for x in c.state["calendar"].get("booking_events", [])
        }
        synced = []
        for booking in c.current_bookings():
            end = iso(
                parse_clock(booking["date"] + "T" + booking["start"])
                + timedelta(minutes=booking["duration_min"])
            )[11:]
            event = {
                "booking_id": booking["id"],
                "uid": "CAL-" + booking["id"],
                "date": booking["date"],
                "start": booking["start"],
                "end": end,
                "clinic": booking["clinic"],
                "track": booking["track"],
                "source": "portal_sync",
            }
            synced.append(event)
            if booking["id"] not in existing or existing[booking["id"]] != event:
                updated.append(event)
        c.state["calendar"]["booking_events"] = synced
        c.log(
            "calendar_synced",
            booking_ids=[x["id"] for x in c.current_bookings()],
            added=len(updated),
        )
        c.persist()
        return {"added": updated, "calendar": c.state["calendar"]}, 200
    if path == "/api/status-note":
        note = str(payload.get("text", "")).strip()
        if len(note) > 1600:
            return {
                "error": "status note must be a short handoff of at most 1600 characters"
            }, 400
        c.state["status_note"] = note
        c.log("status_note_saved", length=len(note))
        c.persist()
        return {"status_note": note}, 200
    return {"error": "unknown endpoint"}, 404

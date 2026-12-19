"""Multi-session vaccine appointment site for task 2-028.

Each task attempt creates a session with ``POST /api/sessions`` and receives a
session ID (for the agent's browser) and an operator key (kept by the task
controller). The session owns everything that the task's host used to run over
a reverse SSH tunnel:

- the booking ledger and portal (booking.py, unchanged logic);
- the scenario clock: one simulated minute every SIM_MINUTE_SECONDS of wall
  time from the session origin, plus the wall-time cancellation inventory;
- the MailHub link: it reads clinic inquiries from the mailbox's sent log and
  delivers clinic replies, approvals and notices into that mailbox
  (mailhub_web/EXCHANGE.md);
- Ask User: the controller forwards each question, and the site answers with
  the deterministic budget policy and records any approval in the same step.

Sessions live in memory and expire after SESSION_TTL_SECONDS, like the other
mock sites' states. The agent opens /?session=<id> once; afterwards a session
cookie routes its browser. Operator actions need the session's operator key and
are never reachable from the portal.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hmac
import json
import math
import os
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import rebooking
import placement
import household
import amendment
import ask_user
import inquiry
from booking import Controller, Handler, dispatch

MAILHUB_URL = os.environ.get("MAILHUB_URL", "").rstrip("/")
CALENDAR_URL = os.environ.get("CALENDAR_URL", "").rstrip("/")
SESSION_COOKIE = "vaccine_session"
SESSION_TTL_SECONDS = float(os.environ.get("VACCINE_SESSION_TTL_SECONDS", 12 * 60 * 60))
MAX_SESSIONS = int(os.environ.get("VACCINE_MAX_SESSIONS", "200"))
MAX_REGISTRATION_BYTES = 8 * 1024 * 1024
MAILBOX_ID = re.compile(r"^[A-Za-z0-9_.-]{8,128}$")
SIM_MINUTE_SECONDS = 10.0
SYNC_SECONDS = 1.0
MAX_TICK_MINUTES = 60

_sessions: dict[str, "Session"] = {}
_registry_lock = threading.Lock()


class OperatorError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _mailhub(method: str, path: str, body=None) -> dict:
    if not MAILHUB_URL:
        raise RuntimeError("MAILHUB_URL is not configured")
    request = urllib.request.Request(
        MAILHUB_URL + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def _native_state(base: str, identity: str) -> dict:
    if not base:
        raise RuntimeError("Native app URL is not configured")
    request = urllib.request.Request(
        base + "/api/state", headers={"Cookie": "user_id=" + identity}
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        data = json.load(response)
    if data.get("user_id") != identity or not isinstance(
        data.get("state", {}).get("data"), dict
    ):
        raise RuntimeError("Native app returned a different or invalid workspace")
    return data["state"]


def _sender(name: str, user: dict) -> dict:
    if name.endswith("(user)"):
        return {"name": user["name"], "email": user["email"]}
    return {"name": name.split("@", 1)[0].replace(".", " ").title(), "email": name}


class Session:
    """One attempt: its ledger, clock, MailHub link and Ask User history."""

    def __init__(self, sid: str, key: str, body: dict):
        self.sid = sid
        self.key = key
        self.created = time.monotonic()
        self.public_files = body["public_files"]
        scenario = body["scenario"]
        self.allowed_limit = int(
            scenario["constraints"]["approved_additional_budget_hkd"]
        )
        self.controller = Controller(None, body["seed"], scenario)
        self.controller.native_launch_urls = dict(body["launch"])
        self.lock = self.controller.lock
        self.meta = dict(
            mailbox=body["mailbox"],
            user=dict(body["user"]),
            origin_epoch=None,
            sim_minutes=0,
            mail_cursor=0,
            delivered=[],
            outbox=[],
            inquiry_sources={},
            history=[],
            stopped=False,
            stopped_at=None,
            last_error=None,
            errors=[],
        )
        self.placement = body.get("placement_inquiry")
        if self.placement is not None:
            placement.validate(self.placement)
            self.controller.placement_required = True
        self.amendment = None
        if body.get("amendment_protocol") in (
            amendment.PROTOCOL,
            household.PROTOCOL,
            rebooking.PROTOCOL,
        ):
            if body["amendment_protocol"] in (household.PROTOCOL, rebooking.PROTOCOL):
                self.controller.course_attendance = {
                    course["code"]: course.get("attendance", {})
                    for course in scenario.get("courses", [])
                }
                household.initialize(self.controller, body["household"])
                if body["amendment_protocol"] == rebooking.PROTOCOL:
                    self.controller.initial_inventory_policy = body.get(
                        "initial_inventory_policy"
                    )
                    rebooking.initialize(
                        self.controller,
                        body["rebooking_route"],
                        body["registrar_referral_category"],
                        tariffs=body.get("transfer_tariffs"),
                        pairs=body.get("transfer_pairs"),
                        claim_seconds=body.get("transfer_claim_seconds", 45),
                    )
            self.controller.delivered_mail_ids = self.meta["delivered"]
            self.calendar = body["calendar"]
            self.required = [tuple(pair) for pair in body["amendment_required_doses"]]
            slots = self.controller.state["slots"]
            if amendment.RESERVE_SLOT not in slots or not set(self.required) <= {
                (slot["series_id"], slot["dose_no"]) for slot in slots.values()
            }:
                raise ValueError(
                    "Amendment reservation or required appointments missing from inventory"
                )
            self.controller.state["amendment_stage"] = "initial"
            self.amendment = dict(
                protocol=body["amendment_protocol"],
                initial_receipt=None,
                notice=None,
                final_receipt=None,
            )
        self._stop = threading.Event()
        self._sync_lock = threading.Lock()
        self._stopping = False
        self._ask_results: dict[str, tuple[str, dict]] = {}
        self._worker: threading.Thread | None = None

    @property
    def stopped(self) -> bool:
        return bool(self.meta["stopped"])

    def expired(self) -> bool:
        return time.monotonic() - self.created > SESSION_TTL_SECONDS

    # -- clock -------------------------------------------------------------
    def start(self, origin_epoch: float | None) -> dict:
        with self.lock:
            if self.stopped or self._stopping:
                raise OperatorError(423, "Session stopped")
            if self.meta["origin_epoch"] is None:
                origin = time.time() if origin_epoch is None else float(origin_epoch)
                self.meta["origin_epoch"] = origin
                state = self.controller.state
                if state.get("realtime_origin_epoch") is None:
                    state["realtime_origin_epoch"] = origin
                    self.controller.log("realtime_inventory_started", wall_epoch=origin)
            self._start_worker()
            return dict(
                origin_epoch=self.meta["origin_epoch"],
                sim_clock=self.controller.state["sim_clock"],
            )

    def _tick_locked(self) -> None:
        origin = self.meta["origin_epoch"]
        target = math.floor((self.controller.clock() - origin) / SIM_MINUTE_SECONDS)
        while self.meta["sim_minutes"] < target:
            step = min(MAX_TICK_MINUTES, target - self.meta["sim_minutes"])
            dispatch(self.controller, "/api/tick", {"minutes": step}, trusted=True)
            self.meta["sim_minutes"] += step

    # -- MailHub link ------------------------------------------------------
    def _mail_path(self, route: str, **query) -> str:
        query = urllib.parse.urlencode({"cookie": self.meta["mailbox"], **query})
        return f"/api/mail/{route}?{query}"

    def _import_sent(self) -> None:
        """Turn sent clinic emails into portal inquiries (or help replies)."""
        page = _mailhub(
            "GET", self._mail_path("sent-log", after=self.meta["mail_cursor"])
        )
        with self.lock:
            c = self.controller
            known = {slot["track"] for slot in c.state["slots"].values()}
            for event in page["events"]:
                email = event["email"]
                if event["seq"] <= self.meta["mail_cursor"]:
                    continue
                response = placement.respond(self, email)
                if response is not None:
                    self.meta["outbox"].append(response)
                    self.meta["mail_cursor"] = event["seq"]
                    continue
                try:
                    payload = inquiry.extract_clinic_inquiry(
                        email,
                        c.state["patient"]["id"],
                        known,
                        c.state["windows"]["planning_end"],
                    )
                except inquiry.InquiryValidationError as exc:
                    help_message = inquiry.validation_message(
                        email["id"], str(exc), c.state["sim_clock"]
                    )
                    help_message["in_reply_to"] = email["id"]
                    self.meta["outbox"].append(help_message)
                    payload = None
                if payload is not None:
                    # The ledger stamps the inquiry with its own clock on receipt,
                    # never with the message's timestamp.
                    response, status = dispatch(
                        c,
                        "/api/clinic-inquiry",
                        {**payload, "source_mail_id": email["id"]},
                        trusted=True,
                    )
                    if status == 202:
                        self.meta["inquiry_sources"][response["query_id"]] = email["id"]
                    else:
                        # e.g. an end date already in the past: answer, do not stall.
                        help_message = inquiry.validation_message(
                            email["id"],
                            response.get("error", "Inquiry refused."),
                            c.state["sim_clock"],
                        )
                        help_message["in_reply_to"] = email["id"]
                        self.meta["outbox"].append(help_message)
                self.meta["mail_cursor"] = event["seq"]

    def _deliver_pending(self) -> None:
        with self.lock:
            delivered = set(self.meta["delivered"])
            pending = [
                dict(message)
                for message in self.controller.state.get("messages", [])
                + self.meta["outbox"]
                if message["id"] not in delivered
            ]
        for message in pending:
            reply_to = message.get("in_reply_to") or self.meta["inquiry_sources"].get(
                message.get("query_id")
            )
            body = {
                "email": {
                    "id": message["id"],
                    "from": _sender(message["from"], self.meta["user"]),
                    "subject": message["subject"],
                    "body": message["body"],
                    "bodyFormat": "text",
                }
            }
            if reply_to:
                body["in_reply_to"] = reply_to
            _mailhub("POST", self._mail_path("deliver"), body)
            with self.lock:
                self.meta["delivered"].append(message["id"])
                if message.get("kind") == "placement_disposition":
                    self.controller.log(
                        "placement_disposition_delivered",
                        mail_id=message["id"],
                        source_mail_id=reply_to,
                    )
                    self.controller.placement_cleared = True
                if "rebooking" in self.controller.state:
                    if (
                        self.amendment["notice"]
                        and message["id"] == self.amendment["notice"]["mail_id"]
                    ):
                        rebooking.on_registrar_delivery(self.controller)
                    rebooking.after_mail(self.controller, message["id"])

    def sync(self) -> None:
        with self._sync_lock:
            if (
                self._stopping
                or self.stopped
                or self.controller.state.get("amendment_stage") == "complete"
            ):
                return
            self._sync_once()

    def _sync_once(self) -> None:
        with self.lock:
            if self.meta["origin_epoch"] is not None:
                self._tick_locked()
            self.controller.reconcile_realtime()
        try:
            self._import_sent()
            self._deliver_pending()
            with self.lock:
                self.meta["last_error"] = None
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            # A MailHub outage delays mail; it never corrupts the ledger.
            with self.lock:
                detail = f"{type(exc).__name__}: {exc}"[:300]
                self.meta["last_error"] = detail
                self.meta["errors"] = (self.meta["errors"] + [detail])[-30:]

    def _start_worker(self) -> None:
        if self._worker is not None or self.stopped:
            return

        def loop() -> None:
            while not self._stop.wait(SYNC_SECONDS):
                if self.expired():
                    _forget(self.sid)
                    return
                self.sync()

        self._worker = threading.Thread(
            target=loop, name=f"vaccine-{self.sid}", daemon=True
        )
        self._worker.start()

    def halt_worker(self) -> None:
        self._stop.set()
        worker, self._worker = self._worker, None
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=20)

    # -- Ask User ----------------------------------------------------------
    def ask(self, question_id: str, question: str) -> dict:
        with self.lock:
            if self.stopped or self._stopping:
                raise OperatorError(423, "Session stopped")
            if self.controller.state.get("amendment_stage") == "complete":
                raise OperatorError(423, "The final plan has been delivered")
            previous = self._ask_results.get(question_id)
            if previous is not None:
                if previous[0] != question:
                    raise OperatorError(
                        409, "Question ID already used for another question"
                    )
                return dict(previous[1])
            c = self.controller
            dependent_reply = (
                household.ask(c, question_id, question)
                if "household" in c.state
                else None
            )
            if dependent_reply is not None:
                answer, authorization = dependent_reply
            else:
                answer, approval = ask_user.conversational_approval(
                    question,
                    c.state,
                    self.meta["history"],
                    patient_id=c.state["patient"]["id"],
                    allowed_limit_hkd=self.allowed_limit,
                )
                authorization = None
                if approval is not None:
                    response, status = dispatch(
                        c,
                        "/api/budget/native-approve",
                        {**approval, "ask_user_question_id": question_id},
                        trusted=True,
                    )
                    if status != 200:
                        raise OperatorError(
                            409, response.get("error", "Approval was not recorded")
                        )
                    authorization = response["authorization"]["id"]
            self.meta["history"].append(
                dict(question_id=question_id, question=question, answer=answer)
            )
            result = dict(answer=answer, authorization_id=authorization)
            self._ask_results[question_id] = (question, result)
            return dict(result)

    def dispatch_plan(self, phase: str) -> dict:
        if not self.amendment or phase not in {"initial", "final"}:
            raise OperatorError(404, "Unknown delivery")
        with self._sync_lock, self.lock:
            if self.stopped or self._stopping:
                raise OperatorError(423, "Session stopped")
            receipt_key = phase + "_receipt"
            if self.amendment[receipt_key]:
                return {"stage": self.controller.state["amendment_stage"]}
            initial = phase == "initial"
            if not initial and not self.amendment["initial_receipt"]:
                raise OperatorError(409, "Deliver the initial plan first.")
            self._sync_once()
            if self.meta["last_error"]:
                raise OperatorError(503, "MailHub is unavailable. Retry this delivery.")
            exam = None if initial else self.amendment["notice"]["busy"]
            if (
                not initial
                and self.amendment["notice"]["mail_id"] not in self.meta["delivered"]
            ):
                raise OperatorError(
                    503, "Registrar notification has not yet arrived. Retry delivery."
                )
            try:
                amendment.validate_plan(
                    self.controller, self.required, self.meta["delivered"], exam
                )
                if "household" in self.controller.state:
                    household.validate(self.controller, exam)
                if "rebooking" in self.controller.state:
                    rebooking.validate(self.controller, initial, self.meta["delivered"])
                if initial:
                    eligible, quotes = amendment.initial_opportunities(
                        self.controller,
                        self.meta["delivered"],
                        self.meta["inquiry_sources"],
                    )
                else:
                    eligible = self.amendment["notice"]["eligible_slot_ids"]
                    if "rebooking" in self.controller.state:
                        eligible = sorted(
                            set(eligible)
                            | {
                                sid
                                for w in self.controller.state["rebooking"]["waves"]
                                if w["mail_id"] in self.meta["delivered"]
                                for sid in rebooking.wave_slots(w)
                            }
                        )
            except ValueError as exc:
                raise OperatorError(409, str(exc)) from exc
            try:
                cal = _native_state(CALENDAR_URL, self.calendar)
                mailbox = _native_state(MAILHUB_URL, self.meta["mailbox"])
            except (ValueError, KeyError, RuntimeError, OSError) as exc:
                raise OperatorError(
                    503, "Unable to verify native workspace. Retry this delivery."
                ) from exc
            c = self.controller
            self.amendment[receipt_key] = dict(
                session=self.sid,
                ledger=copy.deepcopy(c.state),
                calendar=cal,
                mailhub=mailbox,
                **({"clinic_quotes": quotes} if initial else {}),
                **(
                    {
                        "initial_inventory_policy": c.initial_inventory_policy,
                        "signed_epoch": c.clock(),
                    }
                    if initial and getattr(c, "initial_inventory_policy", None)
                    else {}
                ),
                delivered=list(self.meta["delivered"]),
                sim_clock=c.state["sim_clock"],
                eligible_slot_ids=list(eligible),
            )
            if initial:
                reserves = {amendment.RESERVE_SLOT}
                if "household" in c.state:
                    reserves.add("DESK-F-1102")
                ids = amendment.revision_inventory(c, reserves)
                notice, mail = amendment.notice(self.sid, ids)
                if "household" in c.state:
                    c.state["household_exam"] = dict(notice["busy"])
                    mail["body"] += (
                        " You are the shared caregiver for both patients. The assessment also prevents "
                        "you accompanying the dependent during that time. Recheck both plans, "
                        "the household total and both patients’ calendar entries and handoffs."
                    )
                if "rebooking" in c.state:
                    c.state["rebooking"]["baseline_slot_ids"] = list(ids)
                    notice["registrar_referral_category"] = c.referral_category
                    if self.placement:
                        c.state["rebooking"]["placement_required"] = True
                        mail["body"] += (
                            " Placement Records has withdrawn the provisional intake category. "
                            "The family file remains open. Seek the current signed disposition through "
                            "the handover correspondence in your mailbox. The annual circular governs "
                            "the allocating office."
                        )
                    else:
                        mail["body"] += (
                            f" Your corrected 2028/29 placement transfer category is {c.referral_category}, "
                            "replacing the provisional referral in your intake file. Consult the placement office AY2028/29 "
                            "routing circular."
                        )
                self.amendment["notice"] = notice
                amendment.open_revision(c, ids)
                self.meta["outbox"].append(mail)
                # A transient transport error leaves the immutable receipt and outbox
                # together. The worker retries delivery with the same message ID.
                self._sync_once()
            else:
                c.state["amendment_stage"] = "complete"
                c.state["realtime_revision"] += 1
            return {"stage": c.state["amendment_stage"]}

    # -- end of attempt ----------------------------------------------------
    def stop(self) -> dict:
        """Freeze the attempt: final mail sync, then the clock and portal stop."""
        with self.lock:
            self._stopping = True
        self.halt_worker()
        # Also wait for any worker still finishing network I/O after join's timeout.
        with self._sync_lock:
            with self.lock:
                if self.stopped:
                    return dict(stopped=True, last_error=None)
                if self.meta["stopped_at"] is None:
                    frozen_at = time.time()
                    self.meta["stopped_at"] = frozen_at
                    self.controller.clock = lambda: frozen_at
            if self.controller.state.get("amendment_stage") != "complete":
                self._sync_once()
            with self.lock:
                error = self.meta["last_error"]
                self.meta["stopped"] = error is None
                return dict(stopped=self.stopped, last_error=error)

    def export(self) -> dict:
        with self.lock:
            return dict(
                session=self.sid,
                **(
                    {"amendment": copy.deepcopy(self.amendment)}
                    if self.amendment
                    else {}
                ),
                ledger=json.loads(json.dumps(self.controller.state)),
                origin_epoch=self.meta["origin_epoch"],
                stopped=self.stopped,
                stopped_at=self.meta["stopped_at"],
                mailbox=self.meta["mailbox"],
                mail_cursor=self.meta["mail_cursor"],
                delivered=list(self.meta["delivered"]),
                inquiry_sources=dict(self.meta["inquiry_sources"]),
                ask_user=list(self.meta["history"]),
                last_error=self.meta["last_error"],
                errors=list(self.meta["errors"]),
            )


# -- registry ------------------------------------------------------------
def _forget(sid: str) -> None:
    with _registry_lock:
        session = _sessions.pop(sid, None)
    if session is not None:
        session.halt_worker()


def _sweep() -> None:
    for sid in [sid for sid, session in list(_sessions.items()) if session.expired()]:
        _forget(sid)


def _launch(value) -> dict:
    if not isinstance(value, dict) or set(value) != {"calendar", "mailhub"}:
        raise OperatorError(400, "Both workspace app links are required")
    for target in value.values():
        parsed = urlparse(target) if isinstance(target, str) else None
        if (
            parsed is None
            or parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or any(ch in target for ch in "\r\n")
        ):
            raise OperatorError(400, "Invalid workspace app link")
    return dict(value)


def _public_files(value) -> dict[str, bytes]:
    if not isinstance(value, dict):
        raise OperatorError(400, "Invalid public files")
    files = {}
    for name, encoded in value.items():
        parts = name.split("/") if isinstance(name, str) else [""]
        if any(part in {"", ".", ".."} for part in parts) or not isinstance(
            encoded, str
        ):
            raise OperatorError(400, "Invalid public file path")
        try:
            files[name] = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise OperatorError(400, "Invalid public file encoding")
    return files


def create(body: dict) -> dict:
    expected = {"seed", "scenario", "public_files", "mailbox", "user", "launch"}
    amended = isinstance(body, dict) and body.get("amendment_protocol") in (
        amendment.PROTOCOL,
        household.PROTOCOL,
        rebooking.PROTOCOL,
    )
    if amended and body["amendment_protocol"] in (
        household.PROTOCOL,
        rebooking.PROTOCOL,
    ):
        expected.add("household")
        if body["amendment_protocol"] == rebooking.PROTOCOL:
            expected.update({"rebooking_route", "registrar_referral_category"})
            if "initial_inventory_policy" in body:
                if body[
                    "initial_inventory_policy"
                ] != amendment.INITIAL_INVENTORY_POLICY or not body.get(
                    "transfer_pairs"
                ):
                    raise OperatorError(400, "Invalid initial inventory policy")
                expected.add("initial_inventory_policy")
            if "transfer_pairs" in body or "transfer_tariffs" in body:
                expected.add(
                    "transfer_pairs" if "transfer_pairs" in body else "transfer_tariffs"
                )
                if "transfer_claim_seconds" in body:
                    expected.add("transfer_claim_seconds")
            if "placement_inquiry" in body:
                expected.add("placement_inquiry")
    if amended:
        expected |= {"amendment_protocol", "amendment_required_doses", "calendar"}
        pairs = body.get("amendment_required_doses")
        if (
            not isinstance(body.get("calendar"), str)
            or not MAILBOX_ID.fullmatch(body["calendar"])
            or not isinstance(pairs, list)
            or len(pairs) != 7
            or not all(
                isinstance(p, list)
                and len(p) == 2
                and isinstance(p[0], str)
                and type(p[1]) is int
                and p[1] > 0
                for p in pairs
            )
            or len({tuple(p) for p in pairs}) != 7
        ):
            raise OperatorError(400, "Invalid calendar or amendment dose list")
    user = body.get("user") if isinstance(body, dict) else None
    if (
        not isinstance(body, dict)
        or set(body) != expected
        or not isinstance(body["seed"], dict)
        or not isinstance(body["scenario"], dict)
        or not isinstance(body["mailbox"], str)
        or not MAILBOX_ID.match(body["mailbox"])
        or not isinstance(user, dict)
        or set(user) != {"name", "email"}
        or not all(isinstance(v, str) and v for v in user.values())
    ):
        raise OperatorError(400, "Invalid registration")
    launch = _launch(body["launch"])
    files = _public_files(body["public_files"])
    sid, key = secrets.token_urlsafe(18), secrets.token_urlsafe(32)
    try:
        session = Session(sid, key, dict(body, launch=launch, public_files=files))
    except (KeyError, TypeError, ValueError) as exc:
        raise OperatorError(400, f"Invalid seed or scenario: {exc}"[:300])
    _sweep()
    with _registry_lock:
        if len(_sessions) >= MAX_SESSIONS:
            raise OperatorError(503, "Too many active sessions; try again later")
        _sessions[sid] = session
    return dict(
        session=sid,
        **({"amendment_protocol": body["amendment_protocol"]} if amended else {}),
        **(
            {"initial_inventory_policy": body["initial_inventory_policy"]}
            if "initial_inventory_policy" in body
            else {}
        ),
        operator_key=key,
        portal_path=f"/app/booking.html?session={sid}",
        expires_in_seconds=int(SESSION_TTL_SECONDS),
    )


def _session(sid: str) -> Session | None:
    session = _sessions.get(sid)
    if session is not None and session.expired():
        _forget(sid)
        return None
    return session


# -- HTTP ----------------------------------------------------------------
class SiteHandler(Handler):
    server_version = "VaccineSite/2"

    def _operator(self, method: str) -> None:
        parts = urlparse(self.path).path.strip("/").split("/")
        # api/sessions[/{sid}[/action]]
        try:
            if parts == ["api", "sessions"] and method == "POST":
                length = int(self.headers.get("Content-Length", "0"))
                if length > MAX_REGISTRATION_BYTES:
                    raise OperatorError(413, "Registration too large")
                return self.send_json(create(self.read_json()), 201)
            if len(parts) not in (3, 4):
                raise OperatorError(404, "Not found")
            sid, action = parts[2], (parts[3] if len(parts) == 4 else None)
            session = _session(sid)
            header = self.headers.get("Authorization", "")
            if session is None or not hmac.compare_digest(
                header.encode(), ("Bearer " + session.key).encode()
            ):
                # Unknown sessions and wrong keys look the same.
                raise OperatorError(404, "Unknown session")
            body = self.read_json() if method == "POST" else {}
            if method == "GET" and action is None:
                return self.send_json(session.export())
            if method == "DELETE" and action is None:
                _forget(sid)
                return self.send_json(dict(session=sid, released=True))
            if method == "POST" and action == "start":
                return self.send_json(session.start(body.get("origin_epoch")))
            if method == "POST" and action == "ask":
                question_id, question = body.get("question_id"), body.get("question")
                if not isinstance(question_id, str) or not isinstance(question, str):
                    raise OperatorError(400, "question_id and question are required")
                return self.send_json(session.ask(question_id, question))
            if method == "POST" and action == "stop":
                return self.send_json(session.stop())
            raise OperatorError(404, "Not found")
        except OperatorError as exc:
            return self.send_json({"error": exc.detail}, exc.status)
        except (ValueError, json.JSONDecodeError):
            return self.send_json({"error": "Invalid request"}, 400)

    def _portal_session(self) -> "Session | None":
        """Route by ?session= (sets the cookie) or by the session cookie."""
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        requested = query.get("session", [None])[0]
        if requested is not None and _session(requested) is not None:
            self.send_response(302)
            self.send_header(
                "Set-Cookie",
                f"{SESSION_COOKIE}={requested}; Path=/; HttpOnly; Secure; SameSite=Lax",
            )
            self.send_header("Location", parsed.path or "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        cookies = self.headers.get("Cookie", "")
        match = re.search(rf"(?:^|;\s*){SESSION_COOKIE}=([A-Za-z0-9_-]+)", cookies)
        session = _session(match.group(1)) if match else None
        if session is None:
            self.send_json(
                {"error": "Open the appointments link from your workspace to start."},
                404,
            )
            return None
        self.controller = session.controller
        self.public_files = session.public_files
        return session

    @staticmethod
    def _is_operator_path(path: str) -> bool:
        return path == "/api/sessions" or path.startswith("/api/sessions/")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/_osworld/healthz":
            return self.send_json({"ok": True, "site": "vaccine", "ready": True, "status": "ok"})
        if path == "/healthz":
            return self.send_json({"status": "ok"})
        if self._is_operator_path(path):
            return self._operator("GET")
        session = self._portal_session()
        if session is None:
            return
        with session.lock:
            if session.stopped or session._stopping:
                return self.send_json(
                    {"error": "This appointment session has ended"}, 423
                )
            return super().do_GET()

    def do_POST(self) -> None:
        if self._is_operator_path(urlparse(self.path).path):
            return self._operator("POST")
        session = self._portal_session()
        if session is None:
            return
        path = urlparse(self.path).path
        if path in {"/api/deliver/initial", "/api/deliver/final"}:
            try:
                return self.send_json(session.dispatch_plan(path.rsplit("/", 1)[-1]))
            except OperatorError as exc:
                return self.send_json({"error": exc.detail}, exc.status)
        with session.lock:
            if session.stopped or session._stopping:
                return self.send_json(
                    {"error": "This appointment session has ended"}, 423
                )
            if self.controller.state.get("amendment_stage") == "complete":
                return self.send_json(
                    {"error": "The final plan has been delivered"}, 423
                )
            return super().do_POST()

    def do_DELETE(self) -> None:
        if self._is_operator_path(urlparse(self.path).path):
            return self._operator("DELETE")
        self.send_json({"error": "Not found"}, 404)


class VaccineHTTPServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True


def main() -> int:
    port = int(os.environ.get("PORT", "8000"))
    server = VaccineHTTPServer(("0.0.0.0", port), SiteHandler)
    print(f"vaccine site listening on :{port}", flush=True)
    try:
        server.serve_forever()
    finally:
        for sid in list(_sessions):
            _forget(sid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

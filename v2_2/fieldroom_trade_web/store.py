"""Persist a single independent workspace and serialise business commits."""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

from . import personas
from .domain import Desk, Rejected, require


OPERATING_MINUTES = 10 * 480
# Allow an in-flight turn and a queued follow-up to use their full budgets.
NPC_DRAIN_SECONDS = 2 * personas.REQUEST_TIMEOUT_SECONDS + 20
NPC_UNFINISHED = {"queued", "pending"}


class Store:
    def __init__(self, path, initial, *, clock=time.time, model=personas.reply,
                 seconds_per_minute=6, preview=False, desk_type=Desk, wait_to_start=False):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.npc_changed = threading.Condition(self.lock)
        self.clock = clock
        self.seconds_per_minute = seconds_per_minute
        self.preview = preview
        self.model = model
        self.desk_type = desk_type
        self.workers = ThreadPoolExecutor(max_workers=3, thread_name_prefix="counterpart")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
            desk = self.desk_type(self.state)
            if hasattr(desk, "restore_listing_holds"):
                desk.restore_listing_holds()
        else:
            self.state = deepcopy(initial)
            self.state["started_at"] = None if wait_to_start else clock()
        for row in self.state["messages"]:
            if row.get("status") == "pending":
                row["status"] = "unavailable"
                row["provider_error"] = "Interrupted"
        self._save(self.state)
        with self.lock:
            self._start_jobs()

    def _save(self, state):
        temporary = self.path.with_suffix(".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as output:
            json.dump(state, output, ensure_ascii=False)
        temporary.replace(self.path)
        self.state = state

    def _tick(self):
        if self._closed():
            return
        elapsed = (self.state["minute"] if self.preview or self.state["started_at"] is None else
                   int((self.clock() - self.state["started_at"]) / self.seconds_per_minute))
        now = min(OPERATING_MINUTES, max(self.state["minute"], elapsed))
        if now != self.state["minute"] or not self.state["occurred"]:
            state = deepcopy(self.state)
            self.desk_type(state).advance(now)
            self._save(state)

    def tick(self):
        with self.lock:
            self._tick()

    def _closed(self):
        return (self.state.get("sealed") or "operating_minute_at_seal" in self.state
                or self.state["minute"] >= OPERATING_MINUTES)

    def channel_snapshot(self):
        with self.lock:
            self._tick()
            return {key: deepcopy(self.state[key]) for key in
                    ("contacts", "messages", "minute", "mail_cursor", "chat_cursor",
                     "channel_delivered")}

    def channel_checkpoint(self, key, value):
        with self.lock:
            if self.state.get("sealed"):
                return
            state = deepcopy(self.state)
            if key == "channel_delivered":
                if value not in state[key]:
                    state[key].append(value)
            else:
                state[key] = max(state[key], value)
            self._save(state)

    def public(self, site=None):
        with self.lock:
            self._tick()
            desk = self.desk_type(self.state)
            operating_status = ("closed" if self._closed() else
                                "waiting" if self.state["started_at"] is None else "open")
            return dict(deepcopy(desk.projection(site) if site else desk.public_state()),
                        preview=self.preview, operating_status=operating_status)

    def advance_preview(self, minute):
        with self.lock:
            require(self.preview and not self._closed(), "Preview clock is unavailable.")
            require(type(minute) is int and self.state["minute"] <= minute <= OPERATING_MINUTES,
                    "Choose a later time within the ten-day operating window.")
            state = deepcopy(self.state)
            self.desk_type(state).advance(minute)
            self._save(state)
            return minute

    def command(self, request):
        with self.lock:
            self._tick()
            action = request.get("action")
            data = request.get("data", {})
            ident = request.get("request_id")
            require(isinstance(ident, str) and 1 <= len(ident) <= 100, "A request ID is required.")
            require(isinstance(data, dict), "Invalid action parameters.")
            existing = self.state["receipts"].get(ident)
            if existing:
                require(existing["action"] == action and existing["data"] == data,
                        "This request ID was used for another action.")
                return existing["result"]
            require(not self._closed(), "The operating window is closed.")
            require(self.state["started_at"] is not None, "The operating window has not started.")
            state = deepcopy(self.state)
            desk = self.desk_type(state)
            if action == "message":
                result = self._enqueue(desk, data)
            else:
                require(isinstance(action, str) and action in desk.ACTIONS, "Unknown action.")
                try:
                    result = getattr(desk, action)(**data)
                except TypeError as exc:
                    raise Rejected("Invalid action parameters.") from exc
            state["receipts"][ident] = {"action": action, "data": data, "result": result}
            self._save(state)
            if action == "message":
                self._start_jobs()
            return result

    def _enqueue(self, desk, data):
        contact = desk.row("contacts", data.get("contact_id"))
        require(contact["mode"] in {"model", "scripted"}, "This is a one-way channel.")
        if contact.get("channel"):
            require(data.get("channel") == contact["channel"], "Use the designated contact channel.")
            desk.authorize_message(contact)
        message = data.get("text")
        require(isinstance(message, str) and 0 < len(message.strip()) <= 4000,
                "Write a message between 1 and 4000 characters.")
        if contact["mode"] == "scripted":
            outgoing = self._outgoing(desk, contact, message, "replied")
            desk.incoming(contact["id"], contact["reply"], "conversation")
            desk.state["messages"][-1]["reply_to"] = data.get("external_id")
            return outgoing["id"]
        outgoing = self._outgoing(desk, contact, message, "queued")
        outgoing["external_id"] = data.get("external_id")
        return outgoing["id"]

    def _start_jobs(self):
        if self.state.get("sealed") or self.state["started_at"] is None:
            return
        messages = self.state["messages"]
        busy = {row["contact_id"] for row in messages if row.get("status") == "pending"}
        queued = [row for row in messages if row.get("status") == "queued"]
        if not queued or len(busy) >= 3:
            return
        state = deepcopy(self.state)
        desk = self.desk_type(state)
        jobs = []
        for message in state["messages"]:
            if len(busy) >= 3:
                break
            ident = message["contact_id"]
            if message.get("status") != "queued" or ident in busy:
                continue
            message["status"] = "pending"
            busy.add(ident)
            contact = state["contacts"][ident]
            records = personas.records_for(desk, contact)
            scoped = personas.scoped_contact(desk, contact, records)
            history = [{key: row[key] for key in ("direction", "text", "at")}
                       for row in state["messages"] if row["contact_id"] == ident
                       and row["id"] != message["id"]
                       and row.get("status") not in NPC_UNFINISHED
                       and row["kind"] == "conversation"]
            history.append({key: message[key] for key in ("direction", "text", "at")})
            jobs.append((message["id"], deepcopy(scoped), history, deepcopy(records)))
        if jobs:
            self._save(state)
            for job in jobs:
                self.workers.submit(self._respond, *job)

    def channel_rejection(self, data, reason):
        with self.lock:
            if self._closed() or any(
                    row["kind"] == "delivery_failure" and row.get("reply_to") == data["external_id"]
                    and row.get("channel") == data["channel"] for row in self.state["messages"]):
                return
            state = deepcopy(self.state)
            self.desk_type(state).incoming(data["contact_id"],
                                           "Fieldroom delivery notice. " + reason,
                                           "delivery_failure")
            state["messages"][-1].update(channel=data["channel"], reply_to=data["external_id"])
            self._save(state)

    def _outgoing(self, desk, contact, message, status):
        row = {
            "id": f"MSG-{len(desk.state['messages']) + 1:04d}",
            "direction": "outgoing", "kind": "conversation",
            "contact_id": contact["id"], "text": message.strip(), "at": desk.now,
            "status": status,
        }
        desk.state["messages"].append(row)
        return row

    def _respond(self, message_id, contact, history, records):
        try:
            reply = self.model(contact, history, records)
            require(isinstance(reply, dict), "Invalid counterpart reply.")
            body = reply.get("text")
            require(isinstance(body, str) and 0 < len(body.strip()) <= 4000,
                    "Invalid counterpart reply.")
        except Exception as error:
            reply = None
            failure = type(error).__name__
        with self.lock:
            self._tick()
            if self.state.get("sealed"):
                return
            state = deepcopy(self.state)
            desk = self.desk_type(state)
            message = next(row for row in state["messages"] if row["id"] == message_id)
            if reply and not self._closed():
                try:
                    proposal = reply.get("proposal")
                    if proposal is not None:
                        require(isinstance(proposal, dict), "Invalid counterpart proposal.")
                        reference = proposal.get("reference")
                        original = next((row for row in records if row["id"] == reference), None)
                        current = next((row for row in personas.records_for(desk, contact)
                                        if row["id"] == reference), None)
                        require(original is not None and original == current,
                                "The quote changed while the counterpart was responding.")
                    personas.apply_proposal(desk, contact, proposal)
                    documents = []
                    if reply.get("evidence"):
                        require(contact.get("evidence"), "No scoped evidence is available.")
                        facts, documents = desk.release_evidence(contact, reply["evidence"])
                        if facts:
                            body += "\n\nConfirmed records\n" + "\n".join(facts)
                except Rejected:
                    state = deepcopy(self.state)
                    desk = self.desk_type(state)
                    message = next(row for row in state["messages"] if row["id"] == message_id)
                    message["status"] = "proposal_rejected"
                    desk.incoming(contact["id"], "I could not confirm these terms against the current record. Please review the latest listing or contact me about a current offer.", "conversation")
                    desk.state["messages"][-1]["reply_to"] = message.get("external_id")
                else:
                    desk.incoming(contact["id"], body.strip(), "conversation")
                    desk.state["messages"][-1].update(reply_to=message.get("external_id"),
                                                       documents=documents)
                    message["status"] = "replied"
            elif reply:
                # A finished turn after close cannot change offers or release evidence.
                message["status"] = "closed"
            else:
                message["status"] = "unavailable"
                message["provider_error"] = failure
                if contact.get("channel") and not self._closed():
                    desk.incoming(contact["id"], "I could not respond just now. Please try again while this offer is still open.", "conversation")
                    desk.state["messages"][-1]["reply_to"] = message.get("external_id")
            self._save(state)
            self._start_jobs()
            self.npc_changed.notify_all()

    def _seal(self, settle_to_close):
        if "operating_minute_at_seal" not in self.state and not self.state.get("sealed"):
            state = deepcopy(self.state)
            state["operating_minute_at_seal"] = state["minute"]
            self._save(state)

        if not self.state.get("sealed"):
            self._start_jobs()
            self.npc_changed.wait_for(
                lambda: not any(row.get("status") in NPC_UNFINISHED
                                for row in self.state["messages"]),
                timeout=NPC_DRAIN_SECONDS,
            )

        if not self.state.get("sealed"):
            state = deepcopy(self.state)
            for row in state["messages"]:
                if row.get("status") in NPC_UNFINISHED:
                    row.update(status="unavailable", provider_error="DrainTimeout")
            if settle_to_close:
                self.desk_type(state).advance(OPERATING_MINUTES)
            state["sealed"] = True
            self._save(state)
            self.npc_changed.notify_all()
        return deepcopy(self.state)

    def operator(self, action, data):
        with self.lock:
            self._tick()
            if action == "export":
                return deepcopy(self.state)
            if action == "start":
                require(not self._closed(), "The operating window is closed.")
                if self.state["started_at"] is None:
                    state = deepcopy(self.state)
                    state["started_at"] = self.clock()
                    self._save(state)
                return {"started": True, "minute": self.state["minute"]}
            if action == "seal":
                return self._seal(data.get("settle_to_close"))
            require(not self._closed(), "The operating window is closed.")
            if action == "event" and hasattr(self.desk_type, "schedule_event"):
                state = deepcopy(self.state)
                ident = self.desk_type(state).schedule_event(data)
                self._save(state)
                return ident
            require(action == "offer", "Unknown operator action.")
            state = deepcopy(self.state)
            try:
                ident = self.desk_type(state).publish_offer(data)
            except KeyError as exc:
                raise Rejected("Offer fields are incomplete.") from exc
            self._save(state)
            return ident

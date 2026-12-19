"""Private research correspondence state behind the reused character worker."""

import json
import os
import re
import secrets
import threading
import time
from .config import COLLEAGUES

ROLES = set(COLLEAGUES)
MAX_REQUESTS = 512
MAX_PENDING = 80
PHASES = {
    "workspace_ready": "research",
    "submitted:1": "initial_review",
    "reviews_released:1": "revision",
    "submitted:2": "final_review",
    "reviews_released:2": "decision",
}


class CorrespondenceStore:
    def __init__(self, publication):
        self.publication = publication
        self.root = publication.root / "characters" / "sessions"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.guard = threading.Lock()
        self.locks = {}

    def request_lock(self, path, _):
        sid = path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[a-f0-9]{24}", sid):
            raise ValueError("Invalid research workspace")
        with self.guard:
            return self.locks.setdefault(sid, threading.RLock())

    def load(self, sid):
        record = json.loads((self.root / (sid + ".json")).read_text())
        record["state"]["frozen"] |= bool(self.publication.session(sid)["frozen"])
        return record

    def save(self, sid, record):
        target = self.root / (sid + ".json")
        temporary = self.root / ("write-" + secrets.token_hex(12))
        try:
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w") as stream:
                json.dump(record, stream, ensure_ascii=False, allow_nan=False)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    def create(self, sid, roles, events=()):
        session = self.publication.session(sid)
        if not isinstance(roles, dict) or set(roles) != ROLES:
            raise ValueError("Configure the website's advisor and three student roles")
        for value in roles.values():
            if (
                not isinstance(value, dict)
                or set(value) != {"background"}
                or not isinstance(value["background"], str)
                or not 1 <= len(value["background"]) <= 16000
            ):
                raise ValueError("Each role needs its own private business background")
        if len(events) > 32:
            raise ValueError("At most 32 finite character events are supported")
        seen = set()
        for event in events:
            required = {"trigger", "role", "instruction"}
            optional = {
                "key",
                "delay_seconds",
                "while_phase",
                "channel",
                "conversation",
            }
            if (
                not isinstance(event, dict)
                or not required <= set(event)
                or set(event) - required - optional
                or not isinstance(event["role"], str)
                or event["role"] not in ROLES
                or not isinstance(event["trigger"], str)
                or event["trigger"] not in PHASES
                and event["trigger"] != "first_push"
                or not isinstance(event["instruction"], str)
                or not 1 <= len(event["instruction"]) <= 16000
            ):
                raise ValueError("Invalid staged character assignment")
            delay = event.get("delay_seconds", [0, 0])
            if (
                not isinstance(delay, (list, tuple))
                or len(delay) != 2
                or any(type(v) is not int for v in delay)
                or not 0 <= delay[0] <= delay[1] <= 28800
                or event.get("while_phase", "research") not in tuple(PHASES.values())
                or event.get("channel", "chat") not in ("chat", "mail")
                or not isinstance(event.get("conversation", "research"), str)
                or not 1 <= len(event.get("conversation", "research")) <= 200
                or not isinstance(event.get("key", "default"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", event.get("key", "default"))
            ):
                raise ValueError("Invalid delayed character assignment")
            key = (event["trigger"], event["role"], event.get("key", "default"))
            if key in seen:
                raise ValueError("Duplicate character stage")
            seen.add(key)
        with self.request_lock("/api/sessions/" + sid, ""):
            if self.publication.session(sid)["frozen"]:
                raise ValueError("Workspace is sealed")
            if (self.root / (sid + ".json")).exists():
                raise ValueError("Character roles are already configured")
            people = self.publication.issued(sid)
            history = []
            by_name = {person["name"]: role for role, person in people.items()}
            for index, message in enumerate(
                self.publication.session(sid)["context"].get("team_correspondence", [])
            ):
                sender = message.get("role") or by_name.get(message.get("author"))
                channels = (
                    ("mail", "chat")
                    if message.get("channel", "both") == "both"
                    else (message["channel"],)
                )
                for source in channels:
                    conversation = message.get(
                        "conversation",
                        "research" if source == "chat" else f"discussion-{index//3}",
                    )
                    if source == "chat" and conversation in {"research", "general"}:
                        visible = sorted(ROLES)
                    elif source == "chat" and conversation in {
                        "dm-" + role for role in COLLEAGUES
                    }:
                        if sender not in {"author", conversation[3:]}:
                            raise ValueError(
                                "Private history names an unrelated sender"
                            )
                        visible = [conversation[3:]]
                    elif source == "mail":
                        recipients = message.get("to", ["author"]) + message.get(
                            "cc", []
                        )
                        if any(r not in people for r in recipients):
                            raise ValueError("Mail history names an unknown recipient")
                        visible = sorted((set(recipients) | {sender}) & ROLES)
                    else:
                        visible = [sender] if sender in ROLES else []
                    history.append(
                        {
                            "id": f"history:{index}:{source}",
                            "role": sender,
                            "author": (
                                people[sender]["name"]
                                if sender in people
                                else message.get("author", "Colleague")
                            ),
                            "direction": "history",
                            "source": source,
                            "conversation": conversation,
                            "visible_to": visible,
                            "body": message["body"],
                            "timestamp": message.get("timestamp"),
                            "attachments": [
                                {
                                    "id": f"history:{index}:{source}:{key}",
                                    "media_key": key,
                                    "name": session["context"]["historical_media"][key][
                                        "name"
                                    ],
                                }
                                for key in message.get("image_keys", [])
                            ],
                        }
                    )
            self.save(
                sid,
                {
                    "scenario": {
                        "session": sid,
                        "roles": roles,
                        "events": list(events),
                        "research_scope": session["context"].get("research_scope", {}),
                        "directory": {
                            role: {key: person[key] for key in ("name", "email")}
                            for role, person in people.items()
                        },
                    },
                    "state": {
                        "frozen": False,
                        "phase": "setup",
                        "messages": history,
                        "persona_requests": [],
                    },
                },
            )

    def queue(
        self,
        sid,
        role,
        source,
        message_id,
        body,
        conversation,
        attachments=(),
        *,
        sender_name=None,
    ):
        if (
            role not in ROLES
            or source not in {"chat", "mail"}
            or not isinstance(body, str)
            or not body.strip()
            or len(body) > 50000
            or (
                sender_name is not None
                and (
                    not isinstance(sender_name, str) or not 1 <= len(sender_name) <= 200
                )
            )
        ):
            raise ValueError("Invalid colleague correspondence")
        request_id = source + ":" + message_id + ":" + role
        with self.request_lock("/api/sessions/" + sid, ""):
            record = self.load(sid)
            state = record["state"]
            if state["frozen"]:
                raise ValueError("Workspace is sealed")
            prior = next(
                (r for r in state["persona_requests"] if r["request_id"] == request_id),
                None,
            )
            if prior:
                original = next(m for m in state["messages"] if m["id"] == request_id)
                sender = (
                    sender_name or record["scenario"]["directory"]["author"]["name"]
                )
                if (
                    original["body"] != body
                    or original["conversation"] != conversation
                    or original["author"] != sender
                ):
                    raise ValueError("Message identity is already in use")
                return request_id
            if state.get("draining"):
                raise ValueError("Workspace correspondence is closing")
            state["messages"].append(
                {
                    "id": request_id,
                    "role": role,
                    "direction": "out",
                    "author": sender_name
                    or record["scenario"]["directory"]["author"]["name"],
                    "body": body,
                    "source": source,
                    "conversation": conversation,
                    "attachments": list(attachments),
                    "created": time.time(),
                }
            )
            error = (
                "CharacterRequestLimit"
                if len(state["persona_requests"]) >= MAX_REQUESTS
                else (
                    "CharacterQueueFull"
                    if sum(
                        j["status"] in {"queued", "running"}
                        for j in state["persona_requests"]
                    )
                    >= MAX_PENDING
                    else None
                )
            )
            state["persona_requests"].append(
                {
                    "request_id": request_id,
                    "role": role,
                    "recipient": record["scenario"]["directory"][role]["email"],
                    "status": "incomplete" if error else "queued",
                    **({"error_type": error} if error else {}),
                }
            )
            self.save(sid, record)
        return request_id

    @staticmethod
    def activate(record, job):
        assignment = job.pop("assignment")
        record["state"]["messages"].append(
            {
                "id": job["request_id"],
                "role": job["role"],
                "direction": "event",
                "source": assignment.get("channel", "chat"),
                "conversation": assignment.get("conversation", "research"),
                "body": assignment["instruction"],
            }
        )
        job["status"] = "queued"

    def trigger(self, sid, trigger):
        with self.request_lock("/api/sessions/" + sid, ""):
            try:
                record = self.load(sid)
            except FileNotFoundError:
                return []
            state = record["state"]
            if state["frozen"] or state.get("draining"):
                return []
            if trigger in PHASES:
                phases = ["setup", *PHASES.values()]
                following = PHASES[trigger]
                if phases.index(following) >= phases.index(state.get("phase", "setup")):
                    state["phase"] = following
            ids = []
            for event in record["scenario"].get("events", []):
                if event["trigger"] != trigger:
                    continue
                key = event.get("key", "default")
                request_id = (
                    "event:"
                    + trigger
                    + ":"
                    + event["role"]
                    + (":" + key if key != "default" else "")
                )
                if any(
                    j["request_id"] == request_id for j in state["persona_requests"]
                ):
                    continue
                low, high = event.get("delay_seconds", [0, 0])
                delay = low + secrets.randbelow(high - low + 1)
                job = {
                    "request_id": request_id,
                    "role": event["role"],
                    "recipient": record["scenario"]["directory"][event["role"]][
                        "email"
                    ],
                    "status": "scheduled",
                    "due": time.time() + delay,
                    "assignment": event,
                }
                state["persona_requests"].append(job)
                if delay == 0:
                    self.activate(record, job)
                ids.append(request_id)
            self.save(sid, record)
        return ids

    def due(self, sid, now=None):
        now = time.time() if now is None else now
        with self.request_lock("/api/sessions/" + sid, ""):
            record = self.load(sid)
            if record["state"]["frozen"] or record["state"].get("draining"):
                return False
            changed = False
            for job in record["state"]["persona_requests"]:
                if job["status"] != "scheduled" or job["due"] > now:
                    continue
                assignment = job["assignment"]
                phase = assignment.get("while_phase")
                if phase and phase != record["state"].get("phase"):
                    job.update(status="cancelled", error_type="PhasePassed")
                else:
                    self.activate(record, job)
                changed = True
            if changed:
                self.save(sid, record)
            return changed

    def begin_drain(self, sid):
        with self.request_lock("/api/sessions/" + sid, ""):
            try:
                record = self.load(sid)
            except FileNotFoundError:
                return
            if not record["state"]["frozen"] and not record["state"].get("draining"):
                record["state"]["draining"] = True
                self.save(sid, record)

    def freeze(self, sid):
        with self.request_lock("/api/sessions/" + sid, ""):
            try:
                record = self.load(sid)
            except FileNotFoundError:
                return
            record["state"]["frozen"] = True
            for job in record["state"]["persona_requests"]:
                if job["status"] == "scheduled":
                    job.update(status="cancelled", error_type="WorkspaceSealed")
                elif job["status"] in {"queued", "running"}:
                    error = (
                        "CharacterDrainTimeout"
                        if record["state"].get("draining")
                        else "WorkspaceSealed"
                    )
                    job.update(status="incomplete", error_type=error)
            self.save(sid, record)

    def status(self, sid, *, include_scheduled=False):
        try:
            record = self.load(sid)
        except FileNotFoundError:
            return []
        return [
            {
                "name": record["scenario"]["directory"][job["role"]]["name"],
                **({"due": job["due"]} if include_scheduled and "due" in job else {}),
                **{
                    key: job[key]
                    for key in ("request_id", "role", "status", "error_type")
                    if key in job
                },
            }
            for job in record["state"]["persona_requests"]
            if include_scheduled or job["status"] not in {"scheduled", "cancelled"}
        ]

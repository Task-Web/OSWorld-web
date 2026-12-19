"""Durable application correspondence jobs; model calls never hold a session lock."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import threading
import time

from .personas import Workbench
from . import personas
from .operator_inference import OperatorSession, PersonaUnavailable, complete_dialogue


class PersonaService:
    def __init__(
        self,
        store,
        root: Path,
        responder=None,
        workbench=None,
        operator_inference=None,
    ):
        self.store, self.root = store, root
        self.workbench = workbench or Workbench
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.responder = responder or complete_dialogue
        self.operator_inference = operator_inference
        self.pool = ThreadPoolExecutor(
            max_workers=4, thread_name_prefix="research-correspondence"
        )
        self.guard = threading.Lock()
        self.active = set()
        self.closed = False
        self.clock_stop = threading.Event()
        self.clock = None

    def lock(self, sid):
        return self.store.request_lock("/api/sessions/" + sid, "")

    def audit(self, sid, value):
        path = self.root / (sid + ".jsonl")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")

    def observations(self, sid):
        """Export action metadata without private prompts, inbox contents or tokens."""
        path = self.root / (sid + ".jsonl")
        if not path.is_file():
            return []
        records = []
        try:
            stream = path.open()
        except OSError as error:
            return [{"status": "audit_unavailable", "error_type": type(error).__name__}]
        with stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    records.append(
                        {
                            "status": (
                                "audit_tail_pending"
                                if not line.endswith("\n")
                                else "audit_record_unavailable"
                            )
                        }
                    )
                    continue
                if not value.get("request_id"):
                    continue
                item = {
                    k: value[k]
                    for k in (
                        "request_id",
                        "status",
                        "round",
                        "error_type",
                        "elapsed_seconds",
                        "model",
                        "usage",
                    )
                    if k in value
                }
                if value.get("provider"):
                    item["model"] = value["provider"].get("model")
                if value.get("status") == "tool_observation":
                    item["actions"] = []
                    for result in value.get("results", []):
                        action = result.get("action", {})
                        if not isinstance(action, dict):
                            action = {"type": "invalid_action"}
                        observation = result.get("observation", {})
                        if not isinstance(observation, dict):
                            observation = {}
                        details = {
                            k: action[k]
                            for k in (
                                "type",
                                "kind",
                                "project",
                                "ref",
                                "path",
                                "version",
                                "target",
                                "offset",
                            )
                            if k in action
                        }
                        details["result"] = {
                            k: observation[k]
                            for k in (
                                "error",
                                "access_error",
                                "accepted",
                                "byte_offset",
                                "next_offset",
                                "rendered_image",
                            )
                            if k in observation
                        }
                        if "text" in observation:
                            details["result"]["text_characters"] = len(
                                observation["text"]
                            )
                        if "files" in observation:
                            details["result"]["file_count"] = len(observation["files"])
                        item["actions"].append(details)
                records.append(item)
        return records

    def schedule(self, sid):
        with self.guard:
            if self.closed or sid in self.active:
                return
            self.active.add(sid)
        self.pool.submit(self.run, sid)

    def run(self, sid):
        try:
            while True:
                with self.lock(sid):
                    try:
                        record = self.store.load(sid)
                    except (FileNotFoundError, KeyError):
                        return
                    workbench = self.workbench(record["scenario"], record["state"])
                    if workbench.state["frozen"]:
                        return
                    job = next(
                        (
                            j
                            for j in workbench.state.get("persona_requests", [])
                            if j["status"] == "queued"
                        ),
                        None,
                    )
                    if job is None:
                        return
                    job["status"] = "running"
                    record["state"] = workbench.state
                    self.store.save(sid, record)
                    try:
                        value = personas.context(workbench, job)
                        messages = personas.prompt(value)
                        settings = OperatorSession(self.operator_inference, sid)
                    except Exception as exc:
                        job.update(status="incomplete", error_type=type(exc).__name__)
                        self.store.save(sid, record)
                        self.audit(
                            sid,
                            dict(
                                request_id=job["request_id"],
                                status="incomplete",
                                error_type=type(exc).__name__,
                            ),
                        )
                        continue
                start = time.monotonic()
                self.audit(
                    sid,
                    dict(
                        request_id=job["request_id"],
                        status="started",
                        provider=settings.public(),
                        messages=messages,
                    ),
                )
                try:
                    result = self.responder(settings, messages)
                    with self.lock(sid):
                        latest = self.store.load(sid)
                        current = self.workbench(latest["scenario"], latest["state"])
                        saved = next(
                            j
                            for j in current.state["persona_requests"]
                            if j["request_id"] == job["request_id"]
                        )
                        if current.state["frozen"] or saved["status"] != "running":
                            return
                        personas.deliver(current, saved, result)
                        latest["state"] = current.state
                        self.store.save(sid, latest)
                    self.audit(
                        sid,
                        dict(
                            request_id=job["request_id"],
                            status=saved["status"],
                            result=result,
                            elapsed_seconds=time.monotonic() - start,
                        ),
                    )
                except Exception as exc:
                    with self.lock(sid):
                        try:
                            latest = self.store.load(sid)
                        except (KeyError, FileNotFoundError):
                            return
                        saved = next(
                            j
                            for j in latest["state"]["persona_requests"]
                            if j["request_id"] == job["request_id"]
                        )
                        if saved["status"] == "running":
                            saved.update(
                                status="incomplete", error_type=type(exc).__name__
                            )
                            self.store.save(sid, latest)
                    self.audit(
                        sid,
                        dict(
                            request_id=job["request_id"],
                            status="incomplete",
                            error_type=type(exc).__name__,
                            error_detail=(
                                str(exc)
                                if isinstance(exc, PersonaUnavailable)
                                else None
                            ),
                            elapsed_seconds=time.monotonic() - start,
                        ),
                    )
        finally:
            with self.guard:
                self.active.discard(sid)
            # Cover a send racing with the worker's empty-queue check.
            try:
                with self.lock(sid):
                    record = self.store.load(sid)
                    queued = not record["state"]["frozen"] and any(
                        j["status"] == "queued"
                        for j in record["state"].get("persona_requests", [])
                    )
                if queued:
                    self.schedule(sid)
            except (KeyError, FileNotFoundError):
                pass

    def recover(self):
        for path in self.store.root.glob("*.json"):
            sid = path.stem
            with self.lock(sid):
                try:
                    record = self.store.load(sid)
                except (KeyError, FileNotFoundError):
                    continue
                for job in record["state"].get("persona_requests", []):
                    if job["status"] == "running":
                        job.update(
                            status="incomplete", error_type="InterruptedGeneration"
                        )
                self.store.save(sid, record)
            self.schedule(sid)

    def start_clock(self, on_tick=None):
        def tick():
            while not self.clock_stop.wait(5):
                if on_tick:
                    try:
                        on_tick()
                    except Exception:
                        logging.getLogger(__name__).exception("Venue clock tick failed")
                for path in self.store.root.glob("*.json"):
                    try:
                        if self.store.due(path.stem):
                            self.schedule(path.stem)
                    except (FileNotFoundError, KeyError):
                        continue

        self.clock = threading.Thread(
            target=tick, name="research-business-events", daemon=True
        )
        self.clock.start()

    def close(self):
        self.clock_stop.set()
        if self.clock:
            self.clock.join()
        with self.guard:
            self.closed = True
        self.pool.shutdown(wait=True, cancel_futures=True)

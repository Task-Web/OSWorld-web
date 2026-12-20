"""Durable application correspondence jobs; model calls never hold a session lock."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time

from .engine import Workbench
from . import personas
from .persona_provider import NPC_REQUEST_SECONDS, Settings, complete
from .persona_generation import generate


MAX_CONSENT_REFRESHES = 2
DRAIN_IDLE_SECONDS = NPC_REQUEST_SECONDS + 60


def record_failure(job, phase, error_type, provider_error=None):
    """Persist bounded diagnostic metadata without exception text or source content."""
    entry = {"phase": phase, "error_type": str(error_type)[:128],
             "at": datetime.now(timezone.utc).isoformat()}
    if provider_error:
        # Provider adapter categories contain only HTTP codes or native error
        # class names; response bodies, messages and credentials are excluded.
        entry["provider_error"] = str(provider_error)[:128]
    job.setdefault("failure_history", []).append(entry)
    return entry


class PersonaService:
    def __init__(
        self, store, root: Path, settings: Settings | None = None, responder=None
    ):
        self.store, self.root = store, root
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.settings = settings
        self.responder = responder or complete
        self.pool = ThreadPoolExecutor(
            max_workers=4, thread_name_prefix="claims-correspondence"
        )
        self.guard = threading.Lock()
        self.active = {}
        self.closed = False

    def configured(self) -> Settings:
        if self.settings is None:
            self.settings = Settings.from_env()
        return self.settings

    def lock(self, sid):
        return self.store.request_lock("/api/sessions/" + sid, "")

    def audit(self, sid, value):
        path = self.root / (sid + ".jsonl")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")

    def schedule(self, sid):
        with self.guard:
            if self.closed or sid in self.active:
                return
            self.active[sid] = 0
        self.pool.submit(self.run, sid)

    def active_turn(self, sid):
        with self.guard:
            return self.active.get(sid)

    def run(self, sid):
        try:
            while True:
                with self.lock(sid):
                    try:
                        record = self.store.load(sid)
                    except (FileNotFoundError, KeyError):
                        return
                    workbench = Workbench(record["scenario"], record["state"])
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
                        # Build the turn from the persisted request-time
                        # claim, visibility and receipt snapshots; delivery still
                        # checks the current state separately.
                        phase = "context"
                        value = personas.context(personas._request_workbench(workbench, job), job)
                        phase = "settings"
                        settings = self.configured()
                    except Exception as exc:
                        record_failure(job, phase, type(exc).__name__)
                        job.update(status="incomplete", error_type=type(exc).__name__)
                        self.store.save(sid, record)
                        try:
                            self.audit(
                                sid,
                                dict(
                                    request_id=job["request_id"],
                                    status="incomplete",
                                    error_type=type(exc).__name__,
                                ),
                            )
                        except OSError:
                            pass  # The persisted job is already incomplete.
                        continue
                start = time.monotonic()
                phase = "audit"
                try:
                    self.audit(
                        sid,
                        dict(
                            request_id=job["request_id"],
                            status="started",
                            provider=settings.public(),
                        ),
                    )
                    def audit_stage(entry):
                        nonlocal phase
                        phase = "audit"
                        self.audit(sid, dict(request_id=job["request_id"], **entry))
                        if entry["status"] == "stage_started":
                            with self.guard:
                                self.active[sid] += 1
                        phase = "generation"

                    phase = "generation"
                    result, selected_context = generate(
                        settings, value, self.responder, audit=audit_stage
                    )
                    phase = "delivery"

                    with self.lock(sid):
                        latest = self.store.load(sid)
                        current = Workbench(latest["scenario"], latest["state"])
                        saved = next(
                            j
                            for j in current.state["persona_requests"]
                            if j["request_id"] == job["request_id"]
                        )
                        if current.state["frozen"] or saved["status"] != "running":
                            return
                        personas.deliver(
                            current, saved, result, request_context=selected_context
                        )
                        latest["state"] = current.state
                        self.store.save(sid, latest)
                except personas.consent.ConsentContextChanged:
                    # Discard the undelivered reply, then rebuild from this
                    # custodian's actual updated inbox. Do not turn an unrelated
                    # customer's private conversation into a release condition.
                    with self.lock(sid):
                        latest = self.store.load(sid)
                        saved = next(j for j in latest["state"]["persona_requests"]
                                     if j["request_id"] == job["request_id"])
                        refreshes = saved.get("consent_refreshes", 0) + 1
                        saved.update(consent_refreshes=refreshes,
                                     status="queued" if refreshes <= MAX_CONSENT_REFRESHES else "incomplete")
                        if refreshes > MAX_CONSENT_REFRESHES:
                            saved["error_type"] = "RepeatedConsentUpdates"
                        self.store.save(sid, latest)
                    self.audit(sid, dict(request_id=job["request_id"],
                                         status="consent_context_refreshed",
                                         refreshes=refreshes))
                    continue
                except Exception as exc:
                    error_type = type(exc).__name__
                    provider_error = getattr(exc, "final_error", None)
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
                        if (
                            not latest["state"]["frozen"]
                            and saved["status"] == "running"
                        ):
                            record_failure(saved, phase, error_type, provider_error)
                            saved.update(status="incomplete", error_type=error_type)
                            self.store.save(sid, latest)
                    try:
                        self.audit(
                            sid,
                            dict(
                                request_id=job["request_id"],
                                status="incomplete",
                                error_type=error_type,
                                phase=phase,
                                **({"provider_error": provider_error} if provider_error else {}),
                                elapsed_seconds=time.monotonic() - start,
                            ),
                        )
                    except OSError:
                        pass  # The persisted job records the failure even if audit storage is unavailable.
        finally:
            with self.guard:
                self.active.pop(sid, None)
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
                        record_failure(job, "recovery", "InterruptedGeneration")
                        job.update(
                            status="incomplete", error_type="InterruptedGeneration"
                        )
                self.store.save(sid, record)
            self.schedule(sid)

    def close(self):
        with self.guard:
            self.closed = True
        self.pool.shutdown(wait=True, cancel_futures=True)

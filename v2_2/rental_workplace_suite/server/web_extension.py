"""Task-specific workflow extension hooks and private operator routes."""

import os
import secrets
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse
from sqlalchemy import update

from . import logic as L
from .catalog import SITES
from .cloud_quota import FREE_QUOTA_BYTES, record_usage
from .db import runs, transaction


class RentalTaskExtension:
    def authenticate_operator(self, req: Request):
        if req.url.path == "/operator/voice/event":
            key = os.getenv("VOICE_BRIDGE_KEY", "")
            supplied = req.headers.get("x-voice-key", "")
            return bool(key) and secrets.compare_digest(supplied, key)
        return None

    def disabled_sites(self, current_run: str):
        if str(current_run).startswith("formal-"):
            return (
                "chat",
                "bond",
                "services",
                "fiber",
                "connect",
                "broadband",
                "mobile",
                "energy",
            )
        return ()

    def bank_payees(self, s, actor: str):
        from .rental_flow import enabled as formal_enabled

        return s.all("rental_payee") if formal_enabled(s) else None

    def clock_running(self, s):
        from .rental_flow import enabled as formal_enabled

        if formal_enabled(s):
            return False
        return not bool(s.state()["frozen"])

    def application_progress(self, s, actor: str):
        if not s.all("rental_case"):
            return {}
        c = s.get("rental_case", "rental-move")
        out = {}
        for o in s.all("rental_order"):
            if o.get("kind") != "lease":
                continue
            out[o["id"]] = {
                "review_completed": bool(o.get("application_reviewed", False)),
                "agreement_confirmed": bool(o.get("accepted", False)),
                "move_in_completed": bool(
                    c.get("keys_released", False)
                    and c.get("lease_reference") == o["id"]
                ),
                "needs_change": o.get("status") == "needs_change",
            }
        return out

    def before_portal_action(self, s, actor: str, kind: str, data: dict):
        if s.all("rental_case"):
            from .rental_milestones import assert_editable

            assert_editable(s)

    def action(self, s, site: str, actor: str, kind: str, data: dict):
        from .rental_flow import bank_transfer, enabled as formal_enabled

        if not formal_enabled(s):
            return NotImplemented
        if kind == "pilot_transfer":
            if SITES[site][1] != "bank":
                L.fail(403, "Payment is only available in the bank")
            return bank_transfer(s, data)
        if kind in ("journey", "portal_update", "portal_document"):
            return NotImplemented
        if kind in ["record", "accept", "transfer", "request_approval"]:
            L.fail(
                409,
                "Use the actual dated provider offer, client approval and authorised bank transfer.",
            )
        L.fail(403, "This operation is not available in this application")

    def register(
        self, app, current_run: str, default_actor: str, operator: bool = False
    ):
        if not operator:

            @app.get("/api/cloud-quota")
            def cloud_quota():
                with transaction(current_run) as s:
                    usage = next(iter(s.all("cloud_quota")), {})
                used = usage.get("current_bytes", 0)
                return {
                    "used_bytes": used,
                    "quota_bytes": FREE_QUOTA_BYTES,
                    "over_quota": used > FREE_QUOTA_BYTES,
                }

            @app.get("/cloud-quota.js")
            def cloud_quota_script():
                return FileResponse(
                    Path(__file__).with_name("cloud-quota.js"),
                    media_type="application/javascript",
                )

            return

        @app.post("/operator/cloud-usage")
        async def cloud_usage(req: Request):
            payload = await req.json()
            current = (
                payload.get("current_bytes") if isinstance(payload, dict) else None
            )
            if type(current) is not int or current < 0:
                L.fail(422, "Expected a non-negative byte count")
            with transaction(current_run, True) as s:
                record_usage(s, current)
            return {"ok": True}

        @app.post("/operator/voice/event")
        async def telephone_event(req: Request):
            from .rental_voice import event

            payload = await req.json()
            with transaction(current_run, True) as s:
                return event(s, payload)

        @app.get("/operator/calendar/items")
        def calendar_items():
            with transaction(current_run) as s:
                return {
                    "run": current_run,
                    "frozen": bool(s.state()["frozen"]),
                    "cloud_current_bytes": next(iter(s.all("cloud_quota")), {}).get(
                        "current_bytes"
                    ),
                    "items": [
                        row
                        for row in s.all("appointment")
                        if row["owner"] == default_actor
                        and row["kind"] != "calendar"
                        and row["status"]
                        in [
                            "confirmed",
                            "completed",
                            "cancelled",
                            "declined",
                            "requested",
                            "needs_change",
                        ]
                    ],
                }

        @app.post("/operator/native-social/actor")
        async def social_actor(req: Request):
            from .native_social import register_actor

            d = await req.json()
            with transaction(current_run, True) as s:
                return register_actor(s, d)

        @app.post("/operator/native-social/import")
        async def social_import(req: Request):
            from .native_social import import_message

            d = await req.json()
            with transaction(current_run, True) as s:
                return import_message(s, d)

        @app.get("/operator/native-social/outbox")
        def social_outbox():
            from .native_social import pending

            with transaction(current_run) as s:
                return pending(s)

        @app.post("/operator/native-social/ack")
        async def social_ack(req: Request):
            from .native_social import ack

            d = await req.json()
            with transaction(current_run, True) as s:
                return ack(s, d)

        @app.post("/operator/native-mail/import")
        async def native_import(req: Request):
            from .native_transport import import_mail

            data = await req.json()
            with transaction(current_run, True) as s:
                return import_mail(s, data)

        @app.get("/operator/native-mail/outbox")
        def native_outbox():
            from .native_transport import pending_mail

            with transaction(current_run) as s:
                return pending_mail(s)

        @app.post("/operator/native-mail/ack")
        async def native_ack(req: Request):
            from .native_transport import ack_mail

            data = await req.json()
            with transaction(current_run, True) as s:
                return ack_mail(s, data)

        @app.get("/operator/npc/pending")
        def pending():
            from .npcs import context

            with transaction(current_run) as s:
                return [
                    {
                        "id": j["id"],
                        "context": context(s, j),
                        "knowledge_version": s.get("person", j["actor"])["version"],
                    }
                    for j in sorted(
                        s.all("npc_job"), key=lambda j: j.get("sequence", 0)
                    )
                    if j["status"] == "pending"
                ]

        @app.post("/operator/npc/resolve")
        async def npc_resolve(req: Request):
            from .npcs import resolve

            d = await req.json()
            with transaction(current_run, True) as s:
                if "knowledge_version" in d:
                    j = s.get("npc_job", d["id"])
                    if s.get("person", j["actor"])["version"] != d["knowledge_version"]:
                        L.fail(
                            409,
                            "Role knowledge changed; inference must be repeated",
                        )
                return resolve(s, d["id"], d["result"])

        @app.post("/operator/event")
        async def event(req: Request):
            from .worker import apply

            d = await req.json()
            with transaction(current_run, True) as s:
                return apply(s, d)

        @app.post("/operator/heartbeat")
        async def heartbeat(req: Request):
            d = await req.json()
            if d.get("worker") not in ["npc_model", "events"]:
                L.fail(422, "Unknown worker")
            with transaction(current_run, True) as s:
                return s.put(
                    "worker_heartbeat",
                    {"seen_wall": time.time(), "status": d.get("status", "ready")},
                    id=d["worker"],
                )


EXTENSION = RentalTaskExtension()

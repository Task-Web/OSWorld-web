from copy import deepcopy
from datetime import timedelta
from workplace_core.db import Conflict, Missing
from workplace_core.submission_policy import time_value, text, object_or_none
from activity_console_web.project import principal


def record_action(s, actor, op, d):
    from workplace_core import extensions

    if (
        extensions.invoke("staff_workflow", s, default=False)
        and actor in [principal(s, "primary"), principal(s, "secondary")]
        and op
        in [
            "open",
            "install",
            "checkin",
            "advance",
            "start_slot",
            "complete_slot",
            "return_resource",
            "settle",
        ]
    ):
        import workplace_core.domain as D

        D.fail(403, "This operation belongs to campus staff")
    import workplace_core.domain as D
    import activity_console_web.programme as P
    import activity_console_web.project as Q
    from sqlalchemy import update
    from workplace_core.db import runs

    c = Q.current(s)
    p = P.plan(s)
    if op == "approve_budget":
        D.require(D.privileged(s, actor, "department_approver"))
        r = s.get("budget_authorization", d["id"])
        D.require(actor != r["owner"])
        r = s.put(
            "budget_authorization",
            dict(r, status="approved", approver=actor),
            version=d.get("version"),
        )
        s.log(actor, "project.budget_approved", r["id"])
        return r
    if op == "review_access":
        D.require(actor == principal(s, "visit_coordinator"))
        r = s.get("event_access", d["id"])
        r = s.put(
            "event_access",
            dict(r, status="approved", reviewer=actor),
            version=d.get("version"),
        )
        s.log(actor, "project.access_approved", r["id"])
        return r
    if op == "review":
        D.require(
            actor
            in [principal(s, "primary_approver"), principal(s, "visit_coordinator")]
        )
        p.setdefault("reviews", {})[actor] = p["revision"]
        p["review_refs"] = P.fingerprint(s)
        return s.put("programme", p)
    D.require(actor in [principal(s, "primary"), principal(s, "secondary")])
    import workplace_core.submission_policy as SP

    def resolve_project(pid):
        project = object_or_none(s, "activity_project", pid)
        if project is not None:
            D.owner(s, actor, project)
            return project
        if (
            SP.enabled(s)
            and isinstance(pid, str)
            and len(pid) == 2
            and pid[0] in "CE"
            and pid[1] in "12345678"
        ):
            expected = (
                principal(s, "primary") if pid[0] == "C" else principal(s, "secondary")
            )
            D.require(actor == expected)
            return {"id": pid, "owner": expected}
        return s.get("activity_project", pid)

    if op == "material":
        project = resolve_project(d["project"])
        if d.get("file"):
            D.attachment_access(s, actor, d["file"])
        r = s.put(
            "project_material",
            dict(
                project=project["id"],
                owner=actor,
                classification=d.get("classification", ""),
                file=d.get("file", ""),
            ),
            id=project["id"] + ":" + d.get("classification", ""),
        )
        P.invalidate(s)
        s.log(actor, "programme.material_saved", r["id"])
        return r
    if op == "slot":
        project = resolve_project(d["project"])
        raw_stage = text(d.get("stage", "")).strip()
        stage = {
            "preparation": "setup",
            "preparation / setup": "setup",
            "public introduction": "public",
            "public presentation": "public",
            "public exhibition": "public",
            "controlled demonstration": "restricted",
            "restricted demonstration": "restricted",
            "panel defense": "defense",
            "defence": "defense",
            "pack-down": "clearance",
            "packdown": "clearance",
        }.get(raw_stage.lower(), raw_stage)
        id = project["id"] + ":" + stage
        old = object_or_none(s, "programme_slot", id)
        r = s.put(
            "programme_slot",
            dict(
                owner=actor,
                project=project["id"],
                stage=stage,
                **(
                    {"room": d.get("room", "")}
                    if "room" in d
                    else {"booking": d.get("booking", "")}
                ),
                start=d.get("start", ""),
                end=d.get("end", ""),
                status="planned"
            ),
            id=id,
            version=d.get("version") if old else None,
        )
        P.invalidate(s)
        s.log(actor, "programme.slot_saved", r["id"])
        return r
    if op == "delete_slot":
        old = s.get("programme_slot", d["id"])
        D.owner(s, actor, old)
        s.delete("programme_slot", old["id"])
        P.invalidate(s)
        s.log(actor, "programme.slot_deleted", old["id"])
        return {"deleted": old["id"]}
    if op == "request_review":
        p.update(review_requested=p["revision"], reviews={}, review_notes={})
        return s.put("programme", p)
    if op == "confirm":
        p.setdefault("confirmations", {})[actor] = p["revision"]
        return s.put("programme", p)
    if op == "publish":
        # Publication is a creator declaration; it neither evaluates nor advances story.
        try:
            refs = P.fingerprint(s)
        except (
            Missing,
            KeyError,
            ValueError,
            TypeError,
            __import__("fastapi").HTTPException,
        ):
            # A declaration with unresolved/malformed references still saves.
            # This is an opaque version stamp, never corrective feedback.
            import hashlib, json

            raw = {
                k: s.all(k)
                for k in [
                    "project_case",
                    "programme_slot",
                    "booking",
                    "resource_assignment",
                    "room",
                    "project_material",
                ]
            }
            refs = {
                "snapshot": hashlib.sha256(
                    json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()
            }
        p.update(published_revision=p["revision"], publication_refs=refs)
        p = s.put("programme", p)
        evidence = {
            k: s.all(k)
            for k in [
                "project_case",
                "activity_project",
                "programme_slot",
                "booking",
                "resource_assignment",
                "room",
                "room_operating_limit",
                "project_material",
                "resource",
            ]
        }
        s.put(
            "programme_publication",
            dict(
                owner=actor,
                revision=p["revision"],
                evaluation_evidence=evidence,
                at=s.state()["clock"],
            ),
        )
        if c["phase"] != "initial" and not (
            extensions.invoke("staff_workflow", s, default=False)
            and s.get("task_stage", "current")["stage"] == "final"
        ):
            s.put("project_case", dict(c, phase="ready"))
        s.log(actor, "programme.published", p["id"])
        return p
    if op == "access":
        from visitors_web.visitor_access import save

        return save(s, actor, d)
    if op == "reopen":
        c["phase"] = "itinerary_changed"
        s.put("project_case", c)
        P.invalidate(s)
        return c
    if op == "open":
        c.setdefault("opening", [])
        if actor not in c["opening"]:
            c["opening"].append(actor)
        if set(c["opening"]) == {principal(s, "primary"), principal(s, "secondary")}:
            c["phase"] = "delivery"
            if not c.get("delivery_opened_at"):
                target = max(
                    time_value(s.state()["clock"]), time_value(Q.stamp(s, "12:00"))
                )
                s.c.execute(
                    update(runs)
                    .where(runs.c.id == s.run_id)
                    .values(clock=target.isoformat())
                )
                c["delivery_opened_at"] = target.isoformat()
        s.put("project_case", c)
        s.log(actor, "project.open_recorded", c["id"])
        return c
    if op == "install":
        D.require(actor == principal(s, "secondary"))
        a = next(
            (
                a
                for a in s.all("resource_assignment")
                if a["resource"] == "technician" and a["status"] == "confirmed"
            ),
            {},
        )
        r = s.put(
            "installation",
            dict(
                owner=actor,
                booking=a.get("booking", ""),
                at=s.state()["clock"],
                note=d.get("note", ""),
            ),
            id="demo-installation",
        )
        s.log(actor, "project.installation_recorded", r["id"])
        return r
    if op == "checkin":
        project = s.get("activity_project", d["project"])
        D.owner(s, actor, project)
        r = s.put(
            "activity_checkin",
            dict(project=project["id"], owner=actor, at=s.state()["clock"]),
            id=project["id"],
        )
        s.log(actor, "project.students_checked_in", r["id"])
        return r
    if op == "advance":
        now = time_value(s.state()["clock"])
        raw = d.get("to", "")
        target = now + timedelta(minutes=5) if raw == "" else time_value(raw)
        s.put("clock_advance_request", dict(owner=actor, to=raw, at=s.state()["clock"]))
        if target is None or target < now:
            s.log(actor, "project.clock_request_recorded", c["id"])
            return {"clock": s.state()["clock"]}
        s.c.execute(
            update(runs).where(runs.c.id == s.run_id).values(clock=target.isoformat())
        )
        s.log(actor, "project.clock_advanced", c["id"], {"to": target.isoformat()})
        return {"clock": target.isoformat()}
    if op in ["start_slot", "complete_slot"]:
        r = s.get("programme_slot", d["id"])
        D.owner(s, actor, r)
        r.update(
            status="running" if op == "start_slot" else "completed",
            **{
                ("started_at" if op == "start_slot" else "completed_at"): s.state()[
                    "clock"
                ]
            }
        )
        if op == "complete_slot":
            r["completion_note"] = d.get("note", "")
        r = s.put("programme_slot", r, version=d.get("version"))
        s.log(actor, "programme." + op, r["id"])
        return r
    if op == "settle":
        # Explicit request for the supplier's account; not a completion validator.
        c["phase"] = "settlement"
        s.put("project_case", c)
        if not s.all("service_invoice"):
            Q.issue_invoice(s)
        s.log(actor, "project.settlement_requested", c["id"])
        return c
    if op == "return_resource":
        r = s.get("resource_assignment", d["id"])
        D.owner(s, actor, r)
        r = s.put(
            "resource_assignment",
            dict(r, returned=True, returned_at=s.state()["clock"]),
            version=d.get("version"),
        )
        s.log(actor, "resource.returned", r["id"])
        return r
    if op == "archive":
        import activity_console_web.archive as H
        import workplace_core.submission_policy as SP

        existing = SP.object_or_none(s, "activity_archive", "final-archive") or {}
        merged = dict(d)
        for key in ("source", "handbook", "workbook", "public_handbook"):
            if not merged.get(key) and existing.get(key):
                merged[key] = existing[key]
        if "diagram_sources" not in merged and existing.get("diagram_sources"):
            merged["diagram_sources"] = list(existing["diagram_sources"])
        # Deliberately allow wrong/missing choices. Access is checked only for selected objects.
        for fid in [
            merged.get("handbook"),
            merged.get("workbook"),
            merged.get("public_handbook"),
        ]:
            if fid:
                D.attachment_access(s, actor, fid)
        extra = H.archive(s, actor, merged)
        payload = dict(
            extra,
            owner=actor,
            handbook=merged.get("handbook", ""),
            workbook=merged.get("workbook", ""),
            programme_revision=p.get("published_revision"),
        )
        if existing and all(
            payload.get(k) == existing.get(k)
            for k in (
                "source",
                "source_file",
                "source_version",
                "handbook",
                "workbook",
                "public_handbook",
                "diagram_sources",
                "programme_revision",
            )
        ):
            return existing
        payload["confirmations"] = {}
        r = s.put("activity_archive", payload, id="final-archive")
        s.log(actor, "project.archived", r["id"])
        return r
    if op == "confirm_archive":
        r = s.get("activity_archive", "final-archive")
        r.setdefault("confirmations", {})[actor] = r["version"]
        return s.put("activity_archive", r, version=d.get("version"))
    if op == "close":
        if actor not in c["closures"]:
            c["closures"].append(actor)
        s.put("project_case", c)
        s.log(actor, "project.completion_declared", c["id"])
        return Q.project_view(s, actor)
    if op == "withdraw_close":
        c["closures"] = [u for u in c["closures"] if u != actor]
        s.put("project_case", c)
        return Q.project_view(s, actor)
    return NotImplemented

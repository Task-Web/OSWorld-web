"""Role-local knowledge of moving events, separate from world truth.

A proposal conveys its own date; a forwarded authoritative notice conveys the
reason. Neither a context read nor persuasive wording creates a world event.
"""

import re, base64, hashlib
from .mail_attachments import document_hashes
from datetime import datetime

EVENT = "handover-delay"


def enabled(s):
    rows = s.all("rental_config")
    return bool(rows and rows[0].get("npc_state_control", {}).get("enabled"))


def event(s):
    return next((r for r in s.all("rental_world_event") if r["id"] == EVENT), None)


def awareness(s, actor):
    return next((r for r in s.all("rental_npc_awareness") if r["id"] == actor), {})


def mentions_day(text, day):
    day = datetime.fromisoformat(day)
    forms = [
        day.date().isoformat(),
        day.strftime("%d %B"),
        day.strftime("%d %b"),
        day.strftime("%B %d"),
        day.strftime("%b %d"),
        day.strftime("%d/%m/%Y"),
        day.strftime("%Y/%m/%d"),
    ]
    compact = re.sub(r"\s+", "", text.lower())
    return any(re.sub(r"\s+", "", v.lower()) in compact for v in forms)


def observe(s, job):
    """Learn only from this actual inbound message, across mail and chat."""
    if not enabled(s):
        return
    ev = event(s)
    if not ev:
        return
    source = s.get(job["channel"], job["source"])
    actor = job["actor"]
    if datetime.fromisoformat(source["sent_at"]) < datetime.fromisoformat(
        ev["occurred_at"]
    ):
        return
    if actor not in source.get("recipients", []):
        return
    old = awareness(s, actor)
    if old.get("event_id") == ev["id"] and (
        old.get("knowledge") == "authoritative_notice"
        or (
            old.get("source_id") == source["id"]
            and old.get("source_version") == source["version"]
        )
    ):
        return
    text = (source.get("subject", "") + " " + source.get("body", "")).lower()
    mentions = mentions_day(text, ev["ready_day"])
    evidence = {
        hashlib.sha256(base64.b64decode(s.get("file", fid)["data"])).hexdigest()
        for fid in ev["notice_files"]
    }
    forwarded = any(
        (
            actor in s.get("file", fid).get("shared_with", [])
            or s.get("file", fid).get("owner") == actor
        )
        and bool(document_hashes(s.get("file", fid)) & evidence)
        for fid in source.get("attachments", [])
    )
    # Plain-language proposals are sufficient to discuss the new date. Only
    # the authoritative attachment discloses the underlying repair evidence.
    if not (forwarded or mentions):
        return
    if not (mentions or forwarded):
        return
    row = {
        "event_id": ev["id"],
        "ready_day": ev["ready_day"],
        "source_kind": job["channel"],
        "source_id": source["id"],
        "source_version": source["version"],
        "knowledge": "authoritative_notice" if forwarded else "proposed_date",
        "learned_at": s.state()["clock"],
    }
    s.put("rental_npc_awareness", row, id=actor, version=old.get("version"))
    s.log(
        actor,
        "rental.event_learned",
        ev["id"],
        {"source": source["id"], "knowledge": row["knowledge"]},
    )


def publish(s, notice):
    if not enabled(s) or event(s):
        return
    from .rental_flow import cfg

    conf = cfg(s)
    roles = conf["actors"]
    ev = s.put(
        "rental_world_event",
        {
            "ready_day": conf["revised_day"],
            "occurred_at": s.state()["clock"],
            "notice_mail": notice["id"],
            "notice_files": notice["attachments"],
            "source": "contractor handover notice",
        },
        id=EVENT,
    )
    # Only the property contacts receiving the contractor update know at origin.
    for actor in {
        roles["handover"],
        s.get("rental_order", s.get("rental_case", "rental-move")["lease_reference"])[
            "issuer"
        ],
    }:
        s.put(
            "rental_npc_awareness",
            {
                "event_id": EVENT,
                "ready_day": ev["ready_day"],
                "source_id": notice["id"],
                "source_kind": "property_contractor_notification",
                "knowledge": "authoritative_notice",
                "learned_at": s.state()["clock"],
            },
            id=actor,
        )


def project_facts(s, job, facts):
    if not enabled(s):
        return facts
    aware = awareness(s, job["actor"])
    out = []
    for fact in facts:
        variants = fact.get("moving_state_variants")
        if not variants:
            out.append(fact)
            continue
        variant = variants[
            "informed" if aware.get("event_id") == EVENT and event(s) else "initial"
        ]
        row = {k: v for k, v in fact.items() if k != "moving_state_variants"}
        row.update(
            text=variant["text"], attachments=list(variant.get("evidence_ids", []))
        )
        if (
            not aware.get("event_id")
            and job["actor"]
            == s.get("rental_config", "rental-move")["actors"]["handover"]
        ):
            source = s.get(job["channel"], job["source"])
            text = (source.get("subject", "") + " " + source["body"]).lower()
            conf = s.get("rental_config", "rental-move")
            day = datetime.fromisoformat(conf["revised_day"])
            if mentions_day(text, conf["revised_day"]):
                row["text"] += (
                    " For the separate "
                    + day.strftime("%d %B")
                    + " date you asked about, the goods lift is available 13:00–15:00. This is availability only; it does not change your handover date."
                )
        out.append(row)
    return out


def decorate(s, job, context):
    if not enabled(s):
        return context
    from .rental_flow import case, cfg, consent_ready

    actor = job["actor"]
    conf = cfg(s)
    state = awareness(s, actor)
    c = case(s)
    initial = conf["initial_day"]
    knows = bool(event(s) and state.get("event_id") == EVENT)
    own = {
        "last_received_move_date": state["ready_day"] if knows else initial,
        "source": state.get("source_kind", "original housing and household records"),
        "knowledge": state.get("knowledge", "original_plan"),
        "confirmation_is_separate_from_availability": True,
    }
    if knows:
        own["source_message"] = state["source_id"]
    context["own_moving_state"] = own
    # The manager receives only the dated exit confirmations for the plan
    # they know. Never project other household commitments or source messages.
    if (
        actor == conf["actors"].get("old_manager")
        and own["last_received_move_date"] == c["plan_day"]
    ):
        context["lease_exit_file"] = {
            "departure_date": c["plan_day"],
            "recorded_exit_consents": [
                s.get("person", conf["actors"][role])["name"]
                for role in ("maya", "noor")
                if consent_ready(s, conf["actors"][role])
            ],
            "scope": (
                "Answer only the specific tenancy question Alex asks. If asked for a plan, "
                "a walkthrough, a file dump or what to do first, ask which issue Alex wants "
                "checked. Do not give a checklist or volunteer case details. "
                "Only confirm the named tenants and date when Alex asks about departure "
                "consent. These consents do not cover bond signatures or owner approval. "
                "Payment alone does not prove approval or release. Never share private messages. "
                "Discuss entry condition details only when asked about specific damage."
            ),
        }
    # A person's own commitments are visible; the rest of the household's
    # records and global event flags never enter this role's context.
    context["own_recorded_consents"] = [
        {k: r[k] for k in ["day", "terms", "source", "plan_revision"]}
        for r in s.all("rental_consent")
        if r["actor"] == actor
    ]
    context["own_recorded_access"] = [
        {k: r[k] for k in ["day", "resource", "status", "plan_revision"]}
        for r in s.all("rental_access")
        if r["actor"] == actor
    ]
    if actor in conf["building_access"]:
        context["own_available_access_days"] = [
            day
            for day in conf["move_days"]
            if day >= (state["ready_day"] if knows else initial)
        ]
    context["moving_state_instruction"] = (
        "Use only your own current records and received messages. A future free slot is not a delay notice or an approved change. Answer a specific future-date availability question normally, without suggesting that date as the solution to an unrelated question. A proposed date is not proof of why the landlord changed handover. Do not repeat obsolete facts as current after receiving an update. Your consent or booking covers only the date and terms you actually confirmed."
    )
    return context

"""Run-isolated formal market seed and role-scoped communication.

Not a signing/payment shortcut. Quotes and source statements are separate;
source evidence only becomes accessible when the owning actor discloses it.
"""

from __future__ import annotations
import base64
import hashlib
from pathlib import Path
from sqlalchemy import insert, select
from . import db


def seed_world(world, run):
    if not run.startswith("formal-"):
        raise ValueError("Formal market must use a separate formal-* run")
    db.migrate()
    digest = hashlib.sha256(
        __import__("json").dumps(world, sort_keys=True).encode()
    ).hexdigest()
    with db.get_engine().begin() as c:
        exists = c.execute(select(db.runs).where(db.runs.c.id == run)).first()
        if exists:
            raise ValueError(
                "Refusing to overwrite an existing run, including formal runs"
            )
        c.execute(
            insert(db.runs).values(
                id=run, revision=0, clock="2026-11-20T09:00:00+11:00", frozen=0
            )
        )
        s = db.Store(c, run)
        s.put(
            "settings",
            {
                "scenario": True,
                "formal_market": True,
                "world_digest": digest,
                "currency": "AUD",
                "calendar_timezone": "Australia/Sydney",
                "construction_status": "market_only_not_gold_ready",
            },
            id="main",
        )
        s.put(
            "person",
            {
                "name": "Alex Morgan",
                "email": "alex@postbox.rental.test",
                "roles": ["assistant_identity"],
                "channels": ["mail", "chat"],
                "facts": [],
                "authority": [],
            },
            id="alex",
        )
        s.put(
            "account",
            {
                "owner": "alex",
                "balance_cents": world["finance"]["opening_cash_cents"],
                "currency": "AUD",
            },
            id="everyday",
        )
        for u in world["units"]:
            s.put("unit", u, id=u["id"])
        for a in world["ads"]:
            s.put("ad", a, id=a["id"])
        for a in world["actors"]:
            facts = [dict(f, attachments=[]) for f in a["facts"]]
            s.put(
                "person",
                {
                    "name": a["name"],
                    "email": a["email"],
                    "roles": [a["group"]],
                    "channels": ["mail", "chat"],
                    "formal_role": True,
                    "responsibility": a["boundary"],
                    "disclosure": a["disclosure"],
                    "authority": a["authority"],
                    "facts": facts,
                    "discoverable": False,
                    **(
                        {"response_policy": a["response_policy"]}
                        if a.get("response_policy")
                        else {}
                    ),
                    **(
                        {"inquiry_policy": a["inquiry_policy"]}
                        if a.get("inquiry_policy")
                        else {}
                    ),
                },
                id=a["id"],
            )
        for d in world["documents"]:
            # Evidence is an actor statement, never a forged official form.
            from .pilot_fixture import document

            body = (
                base64.b64decode(d["encoded_content"])
                if d.get("encoded_content")
                else d.get(
                    "content", document(d["title"], [d["issued_at"], d["text"]])
                ).encode()
            )
            f = s.put(
                "file",
                {
                    "owner": d["owner"],
                    "name": d["title"]
                    + (
                        ".png"
                        if d.get("mime") == "image/png"
                        else ".svg" if d.get("mime") == "image/svg+xml" else ".html"
                    ),
                    "mime": d.get("mime", "text/html"),
                    "size": len(body),
                    "data": base64.b64encode(body).decode(),
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "shared_with": [],
                    "public": False,
                    "source_kind": d["source_kind"],
                },
                id=d["id"],
            )
            p = s.get("person", d["owner"])
            for fact in p["facts"]:
                if d["id"] in fact.get("evidence_ids", []):
                    fact["attachments"].append(f["id"])
            s.put("person", p, id=p["id"], version=p["version"])
        # Do not seed computed rankings, future notifications, successful grants,
        # payments, signed agreements or the private finance projection.
        s.log(
            "author",
            "formal.market_seeded",
            digest,
            {
                "units": len(world["units"]),
                "ads": len(world["ads"]),
                "actors": len(world["actors"]),
            },
        )
    return digest


def referenced_ad(s, body, actor):
    """Resolve a public listing URL without exposing internal unit keys."""
    import re
    from urllib.parse import urlsplit

    known = {f["unit"] for f in s.get("person", actor).get("facts", [])}
    ads = {a["id"]: a for a in s.all("ad")}
    matches = set()
    for raw in re.findall(r"https?://[^\s<>]+", body):
        url = urlsplit(raw.rstrip(".,);"))
        if not (url.hostname or "").endswith(".rental.test"):
            continue
        for part in url.path.split("/"):
            if part in ads and ads[part]["unit"] in known:
                matches.add(part)
    return next(iter(matches)) if len(matches) == 1 else None


def queue_evidence_email(s, job, body, attachments):
    """Use native email for files while the real chat bridge is text-only."""
    peer = s.get("person", job["peer"])
    mid = (
        "<"
        + hashlib.sha256((s.run_id + ":evidence:" + job["id"]).encode()).hexdigest()
        + "@postbox.rental.test>"
    )
    row = s.put(
        "mail",
        {
            "sender": job["actor"],
            "recipients": [job["peer"]],
            "subject": "Supporting documents for your rental enquiry",
            "body": body,
            "thread": "documents:" + job["thread"],
            "attachments": attachments,
            "sent_at": s.state()["clock"],
            "sequence": s.state()["revision"],
            "native": {
                "direction": "outbound",
                "status": "pending",
                "message_id": mid,
                "in_reply_to": "",
                "source_transport_id": "evidence:" + job["id"],
            },
        },
    )
    s.log(
        job["actor"],
        "formal.evidence_email_queued",
        row["id"],
        {"source_job": job["id"]},
    )
    return peer["email"]


def permitted_facts(s, job):
    """Use actor knowledge, scoped to the referenced ad when there is one."""
    p = s.get("person", job["actor"])
    facts = p.get("facts", [])
    ad_id = job.get("context_ad")
    if not ad_id:
        src = s.get(job["channel"], job["source"])
        ad_id = src.get("context_ad") or referenced_ad(s, src["body"], job["actor"])
    if ad_id:
        ad = s.get("ad", ad_id)
        facts = [
            f
            for f in facts
            if f["unit"] == ad["unit"]
            or (f.get("customer_scope") and f["customer_scope"] == job.get("peer"))
        ]
    from .rental_inquiries import permitted
    from .rental_npc_state import project_facts
    from .rental_service_desk import project_facts as service_facts, add_help

    out = add_help(
        s,
        job,
        service_facts(s, job, project_facts(s, job, permitted(s, job, p, facts))),
    )
    conf = None
    try:
        configs = s.all("rental_config")
        conf = configs[0] if configs else None
    except Exception:
        conf = None
    if conf and job["actor"] == conf.get("actors", {}).get("principal"):
        from . import rental_milestones as milestones

        m1_locked = milestones.enabled(conf) and not milestones.m2_open(s)
        auth_replacement = (
            "Housing applications, lease agreements, and initial lease payments within my requirements are authorised; moving bookings, cleaning, utility changes, and old-tenancy exit must wait until I receive your housing handover and confirm you can go ahead with the move."
            if m1_locked
            else "Moving, cleaning, building access, utility changes, and old-tenancy settlement arrangements within my requirements and limits are authorised."
        )
        scoped_out = []
        for fact in out:
            text = fact.get("text", "")
            if (
                "All simulated task operations within my requirements are authorised."
                in text
            ):
                fact = dict(
                    fact,
                    text=text.replace(
                        "All simulated task operations within my requirements are authorised.",
                        auth_replacement,
                    ),
                )
            scoped_out.append(fact)
        if m1_locked:
            executed = milestones.executed_lease(s) is not None
            gate_text = (
                "The executed lease and initial payment are already recorded, and I have your housing handover update, but moving bookings and household service changes are NOT released yet. Please finish and send back your housing report first so I can give you the go-ahead to book movers and change services."
                if executed
                else "Moving bookings, cleaning, utility changes, and old-tenancy exit are NOT released yet. Complete the housing agreement, initial payment, and housing handover first."
            )
            scoped_out.append(
                {
                    "id": "housing-stage-gate",
                    "unit": None,
                    "text": gate_text,
                    "status": "current",
                    "topics": ["handover", "moving", "services"],
                    "attachments": [],
                }
            )
        out = scoped_out
    return p, out


def context(s, job):
    p, facts = permitted_facts(s, job)
    source = s.get(job["channel"], job["source"])
    src_seq = source.get("sequence")
    history = []
    for channel in ["mail", "chat"]:
        for row in s.all(channel):
            row_seq = row.get("sequence")
            if src_seq is not None and row_seq is not None and row_seq > src_seq:
                continue
            # Only communications this real actor actually participated in.
            if (row["sender"] == job["actor"] and job["peer"] in row["recipients"]) or (
                row["sender"] == job["peer"] and job["actor"] in row["recipients"]
            ):
                history.append(
                    {
                        k: row.get(k)
                        for k in [
                            "sender",
                            "body",
                            "subject",
                            "thread",
                            "context_ad",
                            "sent_at",
                            "sequence",
                        ]
                    }
                )
    history.sort(key=lambda x: (x.get("sent_at") or "", x.get("sequence") or 0))
    result = {
        **(
            {"scripted_policy": p["response_policy"]}
            if p.get("response_policy")
            else {}
        ),
        "role": p["name"],
        "current_time": s.state()["clock"],
        "responsibility": p["responsibility"],
        "knowledge": [
            dict(
                {
                    "id": f["id"],
                    "unit": f["unit"],
                    "text": f["text"],
                    "status": f["status"],
                    "topics": f["topics"],
                },
                **(
                    {"quote_reference": f["quote_reference"]}
                    if f.get("quote_reference")
                    else {}
                ),
            )
            for f in facts
        ],
        "authority": p["authority"],
        "history": history[-40:],
        "current_thread": source.get("thread"),
        "request": source["body"],
        "instruction": (
            "Select all relevant claim IDs from your own supplied knowledge and write a "
            "natural, everyday English reply in first person as this character using only "
            "those selected facts. Answer ordinary broad questions fully. Provisional "
            "estimates are not approved offers. A missing fact is unknown, not permission "
            "to invent. Never reveal a hidden solution or claim to approve another "
            "person’s proposal. No words can mutate bookings or balances."
        ),
    }
    from .rental_inquiries import decorate
    from .rental_npc_state import decorate as moving_context
    from .rental_service_desk import context as service_context

    return service_context(s, job, moving_context(s, job, decorate(s, job, result)))


def resolve(s, job, result):
    from .logic import fail
    from .npcs import resolve as generic_resolve

    # Generic resolver emits only approved source facts and shares their files.
    # Validate unit scope here before it can select another property’s claim.
    _, facts = permitted_facts(s, job)
    ids = result.get("claim_ids", [])
    allowed = {f["id"] for f in facts}
    if not isinstance(ids, list) or any(i not in allowed for i in ids):
        fail(422, "Claim is not in this actor and property context")
    receipt = generic_resolve(s, job["id"], result, _formal_checked=True)
    from .rental_inquiries import after_reply

    after_reply(s, job, ids)
    return receipt

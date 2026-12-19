"""Role-private semantic selection and natural-language reply delivery."""

from datetime import datetime, timezone
from .logic import fail, notify


def context(s, j):
    p = s.get("person", j["actor"])
    if p.get("formal_role"):
        from .rental_flow import enabled, context as flow_context

        if enabled(s) and j["channel"] == "mail":
            return flow_context(s, j)
        from .formal_market import context as formal_context

        return formal_context(s, j)
    if j.get("approval"):
        a = s.get("approval", j["source"])
        return {
            "role": "client",
            "current_time": s.state()["clock"],
            "request": {k: v for k, v in a.items() if k not in ["owner"]},
            "allowed_actions": ["approve", "decline"],
            "note": "Approve only a clear in-scope proposal; missing information should be requested.",
        }
    source = s.get(j["channel"], j["source"])
    history = []
    for ch in ["mail", "chat"]:
        for r in s.all(ch):
            if (r["sender"] == j["actor"] and j["peer"] in r["recipients"]) or (
                r["sender"] == j["peer"] and j["actor"] in r["recipients"]
            ):
                history.append(
                    {
                        k: r.get(k)
                        for k in [
                            "sender",
                            "body",
                            "subject",
                            "thread",
                            "sent_at",
                            "sequence",
                            "context_ad",
                        ]
                    }
                )
    history.sort(
        key=lambda r: (
            datetime.fromisoformat(
                r.get("sent_at") or "1970-01-01T00:00:00+00:00"
            ).astimezone(timezone.utc),
            r.get("sequence") or 0,
        )
    )
    return {
        "role": p["name"],
        "current_time": s.state()["clock"],
        "responsibility": p.get("responsibility", p["roles"]),
        "knowledge": p.get("facts", []),
        "authority": p.get("authority", []),
        "history": history[-30:],
        "request": source["body"],
        "context_ad": j.get("context_ad"),
        "instruction": (
            "Select all relevant known claim IDs and write a natural, everyday English "
            "reply in first person as this person using only those selected facts. "
            "A broad sensible question deserves all relevant known conditions. "
            "Ask briefly for clarification if the rental unit or topic cannot be identified. "
            "Do not invent facts or disclose any hidden solution."
        ),
    }


def resolve(s, id, result, *, _formal_checked=False):
    j = s.get("npc_job", id)
    if j["status"] == "delivered":
        return j
    if result.get("scripted_no_reply"):
        source = s.get(j["channel"], j["source"])
        if source["version"] != j["input_version"]:
            fail(409, "Message changed during inference")
        p = s.get("person", j["actor"])
        if p.get("response_policy", {}).get("mode") != "silent":
            fail(403, "This actor has no no-reply policy")
        s.log(j["actor"], "npc.no_reply", j["id"], {})
        return s.put(
            "npc_job",
            dict(j, status="delivered", delivery="no_reply"),
            id=j["id"],
            version=j["version"],
        )
    if s.get("person", j["actor"]).get("formal_role") and not _formal_checked:
        from .rental_flow import enabled, execute_job

        if enabled(s) and j["channel"] == "mail":
            return execute_job(s, j, result)
        from .formal_market import resolve as formal_resolve

        return formal_resolve(s, j, result)
    if j.get("approval"):
        a = s.get("approval", j["source"])
        if a["status"] != "requested":
            fail(409, "Approval already processed")
        account = s.get("account", "everyday")
        valid = (
            a["amount_cents"] <= account["balance_cents"] - 100000
            and bool(a["purpose"])
            and result.get("decision") == "approve"
        )
        version = None
        if a.get("object_id"):
            try:
                version = s.get("record", a["object_id"])["version"]
            except Exception:
                valid = False
        s.put(
            "approval",
            dict(a, status="approved" if valid else "declined", object_version=version),
            id=a["id"],
            version=a["version"],
        )
        notify(
            s,
            "User decision",
            (
                "Approved: "
                if valid
                else "More information or a revised proposal is needed: "
            )
            + a["purpose"],
            source="alex",
            object_id=a["id"],
        )
    else:
        src = s.get(j["channel"], j["source"])
        if src["version"] != j["input_version"]:
            fail(409, "Message changed during inference")
        reply_text = (result.get("reply") or "").strip()
        if not reply_text:
            fail(422, "Missing natural-language reply")
        p = s.get("person", j["actor"])
        if p.get("formal_role"):
            from .formal_market import permitted_facts

            _, visible = permitted_facts(s, j)
        else:
            visible = p.get("facts", [])
        facts = {x["id"]: x for x in visible}
        ids = result.get("claim_ids", [])
        if (
            not isinstance(ids, list)
            or len(ids) > 512
            or any(x not in facts for x in ids)
        ):
            fail(422, "Invalid claim selection")
        from .rental_service_desk import materialize_quotations

        selected = materialize_quotations(s, j, [facts[x] for x in dict.fromkeys(ids)])
        facts.update({x["id"]: x for x in selected})
        body = reply_text
        attachments = []
        for cid in dict.fromkeys(ids):
            for fid in facts[cid].get("attachments", []):
                f = s.get("file", fid)
                s.put(
                    "file",
                    dict(
                        f, shared_with=list(set(f.get("shared_with", []) + [j["peer"]]))
                    ),
                    id=fid,
                    version=f["version"],
                )
                attachments.append(fid)
        if (
            attachments
            and p.get("formal_role")
            and j["channel"] == "chat"
            and src.get("native", {}).get("provider") == "nodebb"
        ):
            from .formal_market import queue_evidence_email

            address = queue_evidence_email(s, j, body, list(set(attachments)))
            if address not in body:
                body += "\n\nI have sent the supporting documents to " + address + "."
            attachments = []
        reply = s.put(
            j["channel"],
            {
                "sender": j["actor"],
                "recipients": [j["peer"]],
                "subject": "Re: " + src.get("subject", ""),
                "body": body,
                "thread": j["thread"],
                "context_ad": j.get("context_ad"),
                "attachments": list(set(attachments)),
                "sent_at": s.state()["clock"],
                "sequence": s.state()["revision"],
            },
        )
        if j["channel"] == "mail":
            from .native_transport import queue_reply

            queue_reply(s, src, reply)
        elif (
            j["channel"] == "chat" and src.get("native", {}).get("provider") == "nodebb"
        ):
            from .native_social import queue_reply

            queue_reply(s, src, reply)
        s.log(j["actor"], "npc.reply", j["id"], {"claim_ids": ids})
    row = s.put(
        "npc_job", dict(j, status="delivered"), id=j["id"], version=j["version"]
    )
    return {"id": row["id"], "status": row["status"]}

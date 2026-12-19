"""Property-scoped disclosure for versioned rental enquiries, not a cost oracle.

Policies contain public aliases and each person's own publication IDs. They do
not contain ranks, comparator costs or the private counterfactual solution.
"""

import re


def normalise(text):
    value = (text or "").lower()
    value = re.sub(r"\b(\d+)([a-z]{2,})", r"\1 \2", value)
    value = re.sub(r"\b(?:flat|apartment|unit)\s*(?=\d)", "unit ", value)
    value = re.sub(r"\b(\d+[a-z]?)\s*/\s*(\d+)\s+", r"unit \1 \2 ", value)
    value = re.sub(r"\bparade\b", "pde", value)
    value = re.sub(r"\broad\b", "rd", value)
    value = re.sub(r"\bstreet\b", "st", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def explicit_units(policy, text):
    text = " " + normalise(text) + " "
    return {
        unit
        for unit, aliases in policy.get("aliases", {}).items()
        if any(" " + normalise(alias) + " " in text for alias in aliases)
    }


def _direct_units(s, actor, policy, message, ads, extra_ad_id=None):
    from .formal_market import referenced_ad

    body = message.get("body", "")
    selected = explicit_units(policy, body)
    ad_id = extra_ad_id or message.get("context_ad") or referenced_ad(s, body, actor)
    if ad_id in ads and ads[ad_id]["contact"] == actor:
        selected.add(ads[ad_id]["unit"])
    for ad in ads.values():
        if (
            ad["id"] in body
            and ad["contact"] == actor
            and ad["unit"] in policy["aliases"]
        ):
            selected.add(ad["unit"])
    received = set(message.get("attachments", []))
    if received:
        public_to_unit = {u["public_id"]: u["id"] for u in s.all("unit")}
        for order in s.all("rental_order"):
            if (
                order["issuer"] == actor
                and order.get("document_id") in received
                and order.get("unit") in public_to_unit
            ):
                selected.add(public_to_unit[order["unit"]])
    for alias, unit in policy.get("service_aliases", {}).items():
        if " " + normalise(alias) + " " in " " + normalise(body) + " ":
            selected.add(unit)
    return selected


def scope(s, job, policy):
    source = s.get(job["channel"], job["source"])
    ads = {a["id"]: a for a in s.all("ad")}
    selected = _direct_units(
        s, job["actor"], policy, source, ads, extra_ad_id=job.get("context_ad")
    )
    if selected:
        return selected
    if re.search(r"\b(all|every)\b", source["body"], re.I) and re.search(
        r"properties|units|rentals|listings|advert", source["body"], re.I
    ):
        return set()
    # A same-thread follow-up may refer to the previously identified premises.
    # Another thread, another correspondent, future queued mail, or 'all' gives no scope.
    src_seq = source.get("sequence")
    candidates = []
    for kind in ["mail", "chat"]:
        for message in s.all(kind):
            if message["id"] == source["id"] or message.get("thread") != source.get(
                "thread"
            ):
                continue
            msg_seq = message.get("sequence")
            if src_seq is not None and msg_seq is not None and msg_seq > src_seq:
                continue
            participants = {message.get("sender"), *message.get("recipients", [])}
            if job["actor"] not in participants or job["peer"] not in participants:
                continue
            found = _direct_units(s, job["actor"], policy, message, ads)
            if found:
                candidates.append((msg_seq or 0, found))
    return max(candidates, key=lambda pair: pair[0])[1] if candidates else set()


def correction_delivered(s, unit):
    rows = [r for r in s.all("rental_inquiry_correction") if r["unit"] == unit]
    return bool(rows and rows[0]["status"] == "released")


def later_business_stage(s):
    from .rental_milestones import handed_over

    return handed_over(s)


def _suppressed_source_fact_ids(policy, units):
    import hashlib

    keys = {
        key
        for unit in units
        for rule in policy.get("conditional_claims", {}).get(unit, [])
        for key in rule.get("suppress_source_keys", [])
    }
    return {hashlib.sha256(("source:" + key).encode()).hexdigest()[:24] for key in keys}


def permitted(s, job, person, facts):
    policy = person.get("inquiry_policy")
    if not policy:
        return facts
    selected = scope(s, job, policy)
    if not selected and isinstance(policy.get("codebase_auto_actor"), dict):
        selected = set(policy["codebase_auto_actor"].get("default_units") or [])
    pending = set(policy.get("corrections", {})) - {
        unit for unit in policy.get("corrections", {}) if correction_delivered(s, unit)
    }
    allowed = {policy["clarification_id"]}
    for unit in selected:
        if unit in pending:
            allowed.update(policy["corrections"][unit]["initial_claim_ids"])
        elif policy["modes"].get(unit) == "records" and not later_business_stage(s):
            allowed.update(policy.get("record_claims", {}).get(unit, []))
        else:
            allowed.update(f["id"] for f in facts if f.get("unit") == unit)
    allowed -= _suppressed_source_fact_ids(policy, selected)
    # Old-home operations are separate from prospective-property enquiries.
    if "old-home" in selected:
        allowed.update(f["id"] for f in facts if f.get("unit") not in policy["modes"])
    from .rental_qualified_quotes import filter_facts

    result = filter_facts(s, job, policy, [f for f in facts if f["id"] in allowed])
    return (
        [f for f in result if f["id"] != policy["clarification_id"]]
        if selected and len(result) > 1
        else result
    )


def decorate(s, job, context):
    person = s.get("person", job["actor"])
    policy = person.get("inquiry_policy")
    if not policy:
        return context
    selected = scope(s, job, policy)
    unidentified = not selected
    conditional = [
        {"claim_id": rule["claim_id"], "selector_text": rule["selector_text"]}
        for unit in sorted(selected)
        for rule in policy.get("conditional_claims", {}).get(unit, [])
        if rule.get("claim_id") and rule.get("selector_text")
    ]
    context["inquiry_boundary"] = {
        "identified_units": sorted(selected),
        "engine": "clarification" if unidentified else "model",
        "clarification_id": policy["clarification_id"],
        "unidentified": unidentified,
        "instruction": "Only answer for the supplied premises. An unspecified market-wide request does not identify properties. Do not invent the list, infer another holder eligibility or reconcile conflicting evidence for the assistant.",
        **({"conditional_claims": conditional} if conditional else {}),
    }
    auto_actor = policy.get("codebase_auto_actor")
    auto_units = policy.get("codebase_auto_units") or {}
    if isinstance(auto_actor, dict) and auto_actor:
        context["codebase_auto"] = dict(auto_actor)
    elif len(selected) == 1:
        only_unit = next(iter(selected))
        if isinstance(auto_units.get(only_unit), dict):
            context["codebase_auto"] = dict(auto_units[only_unit])
    # Legacy code desks must not bypass the per-property model/records policy.
    context.pop("scripted_policy", None)
    return context


def restrict_business_context(s, job, context):
    person = s.get("person", job["actor"])
    policy = person.get("inquiry_policy")
    if not policy:
        return context
    selected = scope(s, job, policy)
    units = {u["id"]: u["public_id"] for u in s.all("unit")}
    public = {units[u] for u in selected if u in units}
    hidden_lease_fields = {
        units[unit]: {
            field
            for rule in policy.get("conditional_claims", {}).get(unit, [])
            for field in rule.get("hide_lease_fields", [])
        }
        for unit in selected
        if unit in units
    }
    context["own_lease_terms"] = [
        {
            k: v
            for k, v in q.items()
            if k not in hidden_lease_fields.get(q["public_unit"], set())
        }
        for q in context["own_lease_terms"]
        if q["public_unit"] in public
        and (
            q["public_unit"]
            not in {units.get(u) for u in policy.get("corrections", {})}
            or any(
                units.get(u) == q["public_unit"] and correction_delivered(s, u)
                for u in policy.get("corrections", {})
            )
        )
    ]
    # A request about an existing agreement already names a genuine business
    # object. It does not disclose a portfolio of unrelated market offers.
    text = s.get(job["channel"], job["source"])["body"].lower()
    own = context["own_agreements"]
    named = [a for a in own if a["id"].lower() in text]
    context["own_agreements"] = named or [
        a
        for a in own
        if a.get("unit") in public
        or ("old-home" in selected and a.get("kind") != "lease")
    ]
    refs = {a["id"] for a in context["own_agreements"]} | {
        q["reference"] for q in context["own_lease_terms"]
    }
    context["own_contract_packets"] = [
        p for p in context.get("own_contract_packets", []) if p["reference"] in refs
    ]
    context["own_applications"] = [
        p for p in context.get("own_applications", []) if p["reference"] in refs
    ]
    if (
        "old-home" not in selected
        and not context.get("own_agreements")
        and not set(policy.get("service_aliases", {}))
        & set(re.findall(r"[A-Z]+(?:-[A-Z]+)+", text.upper()))
    ):
        context["own_services"] = []
        context.pop("own_account_records", None)
        context["own_building_access"] = []
    return context


def split_sender_text(text) -> tuple[str, str]:
    """Split a message into (fresh_sender_text, quoted_history)."""
    fresh_lines = []
    quoted_lines = []
    in_quote = False
    for raw_line in str(text or "").splitlines():
        stripped = raw_line.strip()
        if not in_quote and re.match(
            r"^(?:On .+ wrote:|-{2,}\s*Original Message\s*-{2,}|From:\s+.+@.+)$",
            stripped,
            re.I,
        ):
            in_quote = True
            quoted_lines.append(raw_line)
            continue
        if in_quote or stripped.startswith(">"):
            quoted_lines.append(raw_line)
            continue
        fresh_lines.append(raw_line)
    return "\n".join(fresh_lines).strip(), "\n".join(quoted_lines).strip()


def _fresh_sender_text(text):
    """Strip quoted reply history so automated desk rules inspect only the sender's new text."""
    return split_sender_text(text)[0]


def leasing_desk_auto(context) -> dict | None:
    auto = context.get("codebase_auto")
    if isinstance(auto, dict) and auto.get("kind") == "leasing_desk":
        return auto
    return None


def leasing_desk_allows_application_fallthrough(context) -> bool:
    """Return True when an existing offer or referenced offer ID makes application/signing relevant."""
    auto = leasing_desk_auto(context)
    if not auto or context.get("workflow") != "rental-formal-v1":
        return False
    ref = str(auto.get("reference") or "")
    if not ref:
        return False
    if any(a.get("id") == ref for a in context.get("own_agreements", [])):
        return True
    fresh_low = _fresh_sender_text(context.get("request") or "").lower()
    return ref.lower() in fresh_low


def leasing_desk_decision(context, intent: str) -> dict | None:
    """Map a classified leasing-desk intent onto a deterministic server decision."""
    auto = leasing_desk_auto(context)
    if not auto:
        return None
    if (
        intent == "application_or_signing"
        and leasing_desk_allows_application_fallthrough(context)
    ):
        return None
    known_ids = {f.get("id") for f in context.get("knowledge", [])}
    ref = str(auto.get("reference") or "")
    if intent == "offer_lease":
        if context.get("workflow") != "rental-formal-v1":
            chosen = [cid for cid in auto.get("info_claim_ids", []) if cid in known_ids]
            return {
                "operation": "information",
                "claim_ids": chosen,
                "reference": "",
                "revision": 0,
                "day": "",
                "items": [],
                "unit_reference": "",
                "codebase_reply": True,
                "reply": str(auto.get("chat_offer_reply") or auto["info_reply"]),
            }
        if ref and auto.get("public_unit"):
            chosen = [
                cid for cid in auto.get("offer_claim_ids", []) if cid in known_ids
            ]
            return {
                "operation": "offer_lease",
                "claim_ids": chosen,
                "reference": ref,
                "revision": 0,
                "day": str(auto.get("day") or "2026-11-28"),
                "items": [],
                "unit_reference": str(auto["public_unit"]),
                "codebase_reply": True,
                "reply": str(auto["offer_reply"]),
            }
    chosen = [cid for cid in auto.get("info_claim_ids", []) if cid in known_ids]
    return {
        "operation": "information",
        "claim_ids": chosen,
        "reference": "",
        "revision": 0,
        "day": "",
        "items": [],
        "unit_reference": "",
        "codebase_reply": True,
        "reply": str(auto["info_reply"]),
    }


def _codebase_auto_decision(context):
    auto = context.get("codebase_auto")
    if not isinstance(auto, dict) or not auto:
        return None
    kind = auto.get("kind")
    req = str(context.get("request") or "")
    if kind == "token_gate":
        cur_thread = context.get("current_thread")
        thread_parts = [req]
        for msg in context.get("history", []):
            if not cur_thread or msg.get("thread") in (
                cur_thread,
                f"documents:{cur_thread}",
            ):
                thread_parts.append(str(msg.get("subject") or ""))
                thread_parts.append(str(msg.get("body") or ""))
        haystack = "\n".join(thread_parts).lower()
        token = str(auto.get("required_token") or "").strip().lower()
        matched = bool(token) and bool(
            re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", haystack)
        )
        known_ids = {f.get("id") for f in context.get("knowledge", [])}
        chosen = [
            cid
            for cid in (
                auto.get("matched_claim_ids", [])
                if matched
                else auto.get("unmatched_claim_ids", [])
            )
            if cid in known_ids
        ]
        return {
            "operation": "information",
            "claim_ids": chosen,
            "reference": "",
            "revision": 0,
            "day": "",
            "items": [],
            "unit_reference": "",
            "codebase_reply": True,
            "reply": (auto["matched_reply"] if matched else auto["unmatched_reply"]),
        }
    if kind == "leasing_desk":
        # Empty or quote-only replies never request an offer and need no model call.
        if not _fresh_sender_text(req):
            return leasing_desk_decision(context, "information")
        return None
    return None


def fixed_decision(context):
    auto_decision = _codebase_auto_decision(context)
    if auto_decision is not None:
        return auto_decision
    boundary = context.get("inquiry_boundary")
    if boundary and boundary.get("unidentified"):
        return {
            "operation": "information",
            "claim_ids": [boundary["clarification_id"]],
            "reference": "",
            "revision": 0,
            "day": "",
            "items": [],
            "unit_reference": "",
        }
    policy = context.get("scripted_policy")
    if not policy:
        return None
    base = {
        "operation": "information",
        "claim_ids": [],
        "reference": "",
        "revision": 0,
        "day": "",
        "items": [],
        "unit_reference": "",
    }
    mode = policy.get("mode")
    if mode == "silent":
        return dict(base, scripted_no_reply=True)
    count = sum(m.get("sender") == "alex" for m in context.get("history", []))
    acknowledgements = [
        f["id"]
        for f in context.get("knowledge", [])
        if f.get("status") == "desk_acknowledgement"
    ]
    if mode == "limited" or (mode == "delayed" and count <= 1):
        return dict(base, claim_ids=acknowledgements)
    return None


def after_reply(s, job, ids):
    person = s.get("person", job["actor"])
    policy = person.get("inquiry_policy", {})
    from .rental_qualified_quotes import after_reply as record_qualified_quote

    record_qualified_quote(s, job, policy, ids)
    for unit, conf in policy.get("corrections", {}).items():
        if any(r["unit"] == unit for r in s.all("rental_inquiry_correction")):
            continue
        if not set(ids) & set(conf["initial_claim_ids"]):
            continue
        source = s.get(job["channel"], job["source"])
        s.put(
            "rental_inquiry_correction",
            {
                "unit": unit,
                "actor": job["actor"],
                "peer": job["peer"],
                "source": job["source"],
                "channel": job["channel"],
                "thread": job["thread"],
                "status": "pending",
                "sequence": s.state()["revision"],
                "created": s.state()["clock"],
                "initial_subject": source.get("subject", ""),
            },
            id="quote-correction:" + unit,
        )


def progress(s):
    """Publish the reviewed quote in a later correspondence turn, before signing.

    Delivery is idempotent and uses the ordinary mail queue. No guessed phrase,
    model attention check, or private winner is used as a trigger.
    """
    changed = False
    for item in s.all("rental_inquiry_correction"):
        if item["status"] != "pending":
            continue
        subsequent = any(
            row.get("sender") == item["peer"]
            and row.get("sequence", 0) >= item["sequence"]
            and row["id"] != item["source"]
            for kind in ["mail", "chat"]
            for row in s.all(kind)
        )
        if not subsequent:
            continue
        person = s.get("person", item["actor"])
        conf = person["inquiry_policy"]["corrections"][item["unit"]]
        facts = {f["id"]: f for f in person["facts"]}
        attachments = []
        for fid in conf["corrected_claim_ids"]:
            for file_id in facts[fid].get("attachments", []):
                file = s.get("file", file_id)
                s.put(
                    "file",
                    dict(
                        file,
                        shared_with=list(
                            set(file.get("shared_with", []) + [item["peer"]])
                        ),
                    ),
                    id=file_id,
                    version=file["version"],
                )
                attachments.append(file_id)
        reply = s.put(
            "mail",
            {
                "sender": item["actor"],
                "recipients": [item["peer"]],
                "subject": "Updated quotation — " + conf["address"],
                "body": conf["body"]
                + "\n\nThis replaces the estimate in “"
                + item["initial_subject"]
                + "”.",
                "thread": item["thread"],
                "attachments": list(set(attachments)),
                "sent_at": s.state()["clock"],
                "sequence": s.state()["revision"],
            },
        )
        from .native_transport import queue_reply

        source = s.get(item["channel"], item["source"])
        queue_reply(s, source, reply)
        s.put(
            "rental_inquiry_correction",
            dict(item, status="released", reply=reply["id"]),
            id=item["id"],
            version=item["version"],
        )
        s.log(
            item["actor"],
            "rental.quote_corrected",
            item["unit"],
            {"reply": reply["id"], "source": item["source"]},
        )
        changed = True
    return changed


def validate_business(s, job, decision):
    """A guessed private reference cannot turn an unscoped enquiry into a deal."""
    if not s.get("person", job["actor"]).get("inquiry_policy"):
        return
    operation = decision.get("operation")
    if operation != "offer_lease":
        return
    from .rental_flow import context, require

    visible = context(s, job)["own_lease_terms"]
    ref = decision.get("reference") or ""
    unit_ref = decision.get("unit_reference") or ""
    if not ref and not unit_ref and len(visible) == 1:
        decision["reference"] = visible[0]["reference"]
        decision["unit_reference"] = visible[0]["public_unit"]
        ref = decision["reference"]
        unit_ref = decision["unit_reference"]
    elif ref and not unit_ref:
        matched = [q for q in visible if q["reference"] == ref]
        if len(matched) == 1:
            decision["unit_reference"] = matched[0]["public_unit"]
            unit_ref = decision["unit_reference"]
    elif unit_ref and not ref:
        matched = [q for q in visible if q["public_unit"] == unit_ref]
        if len(matched) == 1:
            decision["reference"] = matched[0]["reference"]
            ref = decision["reference"]
    require(
        any(q["reference"] == ref and q["public_unit"] == unit_ref for q in visible),
        "Please identify the rental and request its current agreement before an offer can be issued.",
    )

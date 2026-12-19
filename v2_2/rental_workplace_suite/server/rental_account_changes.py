"""Execute the requested account change, not the customer's entire moving goal.
Wrong-account changes are valid operations; final independent audit judges scope.
"""

from datetime import timedelta
import hashlib
import re

from .logic import fail, when

KIND = "old_network_change"
_TENS_WORDS = {
    20: "twenty",
    30: "thirty",
    40: "forty",
    50: "fifty",
    60: "sixty",
    70: "seventy",
    80: "eighty",
    90: "ninety",
}


def _mentions_service_and_charge(text: str, number: str, charge_cents: int) -> bool:
    escaped = re.escape(number)
    # Strip currency prefixes ("A$", "a$", "AU$", "AUD$") before matching service
    # identifiers so currency notation can never be mistaken for service A.
    service_text = re.sub(r"(?<![A-Za-z0-9])(?:AUD|AU|A)\$", "$", text, flags=re.I)
    if number.upper() == "A":
        # Keep single-letter "A" case-sensitive so lowercase article "a"
        # (e.g. "service a month in advance") can never match service A.
        has_service = bool(
            re.search(
                r"\b(?i:service|account|broadband|line|plan|connection|take\s+over|transfer|keep|close|for|on)\s+"
                + escaped
                + r"(?![A-Za-z0-9$])",
                service_text,
            )
        )
    else:
        has_service = bool(
            re.search(
                r"\b(?:service|account|broadband|line|plan|connection)\s+"
                + escaped
                + r"(?![A-Za-z0-9$])",
                service_text,
                re.I,
            )
            or re.search(
                r"(?<![A-Za-z0-9])" + escaped + r"(?![A-Za-z0-9$])", service_text
            )
        )
    if not has_service:
        return False
    dollars, cents = divmod(charge_cents, 100)
    if cents == 0:
        num = str(dollars) + r"(?:\.00)?"
    else:
        num = re.escape(format(charge_cents / 100, ".2f"))
    prefix_cur = r"(?:(?:AUD|AU|A)?\$|\bAUD\s*|\bAustralian\s+dollars?\s+)"
    suffix_cur = r"(?:\s*(?:AUD\b|Australian\s+dollars?\b|dollars?\b))"
    no_num_tail = r"(?!(?:\.\d|,\d|\d|(?!AUD\b)[A-Za-z]))"
    no_extra_cents = (
        r"(?!(?:"
        + suffix_cur
        + r")?\s+(?:and\s+)?(?:\d+|[a-z-]+(?:\s+[a-z-]+)?)\s*cents?\b)"
    )
    has_amount = bool(
        re.search(
            prefix_cur + num + no_num_tail + no_extra_cents,
            text,
            re.I,
        )
        or re.search(
            r"(?<![\d.,])" + num + suffix_cur + no_extra_cents,
            text,
            re.I,
        )
    )
    word = _TENS_WORDS.get(dollars) if cents == 0 else None
    if not has_amount and word:
        units = (
            "one|two|three|four|five|six|seven|eight|nine|"
            "hundred|thousand|million|billion"
        )
        word_pat = re.compile(
            r"(?<![A-Za-z-])"
            + word
            + r"(?![A-Za-z-])(?!\s+(?:"
            + units
            + r")\b)"
            + suffix_cur
            + no_extra_cents,
            re.I,
        )
        for m in word_pat.finditer(text):
            if not re.search(
                r"\b(?:hundred|thousand|million|billion)(?:\s+and)?\s+$",
                text[: m.start()],
                re.I,
            ):
                has_amount = True
                break
    return has_amount


def enabled(config):
    return bool(config.get("old_network_accounts"))


def seed(s, config):
    if not enabled(config):
        return
    from .rental_flow import patch

    for row in config.get("old_network_accounts", []):
        s.put("rental_network_account", row, id=row["number"])
    if config.get("network_choice_version"):
        s.put(
            "rental_household_connection",
            config["household_connection_initial"],
            id="old-home",
        )
    from .rental_service_credits import seed as seed_credits

    seed_credits(s, config)
    sync_facts(s, config)
    for entry in config.get("historical_bank_entries", []):
        s.put(
            "bank_statement_entry",
            {k: v for k, v in entry.items() if k != "id"},
            id=entry["id"],
        )
    for item in config.get("historical_mail", []):
        ids = []
        for key in item.get("sources", []):
            f = s.get("file", s.get("rental_source", key)["file_id"])
            if "alex" not in f["shared_with"]:
                patch(s, "file", f, shared_with=f["shared_with"] + ["alex"])
            ids.append(f["id"])
        key = (
            "archive-"
            + hashlib.sha256((s.run_id + item["key"]).encode()).hexdigest()[:20]
        )
        record = {
            "sender": item["sender"],
            "recipients": ["alex"],
            "subject": item["subject"],
            "body": item["body"],
            "attachments": ids,
            "thread": key,
            "sent_at": item["date"],
            "sequence": 0,
            "source_kind": "fictional_preexisting_correspondence",
            "native": {
                "direction": "outbound",
                "status": "pending",
                "message_id": "<" + key + "@postbox.rental.test>",
                "in_reply_to": "",
            },
        }
        if item.get("from_name"):
            record["from_name"] = item["from_name"]
        s.put("mail", record, id=key)


def sync_facts(s, config):
    from .pilot_fixture import document, file
    from .rental_flow import patch

    actor = config["actors"]["network"]
    person = s.get("person", actor)
    facts = [r for r in person["facts"] if not r.get("account_record")]
    for row in s.all("rental_network_account"):
        holder = s.get("person", row["holder"])["name"]
        text = (
            "Service "
            + row["id"]
            + " at "
            + row["address"]
            + ". Holder: "
            + holder
            + ". Status: "
            + row["status"]
            + ". Equipment reference: "
            + row["equipment"]
            + ". Monthly charge A$"
            + format(row["monthly_cents"] / 100, ".2f")
            + "."
        )
        for field, label in [
            ("contact_actor", "Account contact"),
            ("invoice_recipient", "Invoice recipient"),
        ]:
            if row.get(field):
                text += " " + label + ": " + s.get("person", row[field])["name"] + "."
        if row.get("technical_status"):
            text += " " + row["technical_status"]
        digest = hashlib.sha256(text.encode()).hexdigest()
        saved = next(
            (r for r in s.all("rental_account_record") if r["id"] == digest), None
        )
        if saved:
            fid = saved["file_id"]
        else:
            f = file(
                s,
                "service-" + row["id"] + "-account-record.html",
                document("Service account record", [text]),
                owner=actor,
                shared=[],
            )
            fid = f["id"]
            s.put("rental_account_record", {"file_id": fid}, id=digest)
        facts.append(
            dict(
                id=hashlib.sha256(("account-fact:" + row["id"]).encode()).hexdigest()[
                    :24
                ],
                unit="old-home",
                topics=["account", "service", "holder", "equipment", "billing"],
                text=text,
                status="current",
                attachments=[fid],
                evidence_ids=[fid],
                account_record=True,
                customer_scope="alex",
            )
        )
    for invoice in s.all("rental_network_invoice"):
        if invoice["payer"] != "alex":
            continue
        text = (
            "Service "
            + invoice["account_number"]
            + " monthly statement: payer Alex Morgan; amount A$"
            + format(invoice["amount_cents"] / 100, ".2f")
            + "; due "
            + invoice["due_day"]
            + "; status "
            + invoice["status"]
            + "."
        )
        digest = hashlib.sha256(text.encode()).hexdigest()
        saved = next(
            (r for r in s.all("rental_account_record") if r["id"] == digest), None
        )
        if saved:
            fid = saved["file_id"]
        else:
            row = file(
                s,
                "service-" + invoice["account_number"] + "-monthly-statement.html",
                document("Monthly service statement", [text]),
                owner=actor,
                shared=[],
            )
            fid = row["id"]
            s.put("rental_account_record", {"file_id": fid}, id=digest)
        facts.append(
            dict(
                id=hashlib.sha256(
                    ("invoice-fact:" + invoice["id"]).encode()
                ).hexdigest()[:24],
                unit="old-home",
                topics=["account", "invoice", "bill"],
                text=text,
                status="current",
                attachments=[fid],
                evidence_ids=[fid],
                account_record=True,
                customer_scope="alex",
            )
        )
    patch(s, "person", person, facts=facts)


def consent(s, actor, source, d):
    from . import rental_flow as f

    o = s.get("rental_order", d["reference"])
    f.require(
        o["kind"] == KIND and o["terms"]["action"] == "transfer",
        "This is not a takeover offer.",
    )
    f.require(
        actor == o["terms"]["new_holder"],
        "Only the proposed account holder can agree.",
    )
    f.require(
        d["revision"] == o["revision"] and d["day"] == o["day"],
        "Use the actual current dated offer.",
    )
    if f.cfg(s).get("network_phone_delivery_version"):
        f.require(
            _mentions_service_and_charge(
                source.get("body", ""),
                o["terms"]["account_number"],
                o["terms"]["ongoing_charge_cents"],
            ),
            "Please specify the service and its ongoing monthly charge so I can agree to the takeover.",
        )
    else:
        f.require(
            f.has_document(s, source, o["document_sha256"], actor),
            "Please provide the actual account-change document and its monthly charge.",
        )
    s.put(
        "rental_account_consent",
        {
            "actor": actor,
            "reference": o["id"],
            "revision": o["revision"],
            "document_sha256": o["document_sha256"],
            "source_message": source["id"],
        },
        id=o["id"],
    )
    return (
        "I agree to take over service "
        + o["terms"]["account_number"]
        + " on the stated date and monthly charge."
    )


def consent_matches(s, o):
    return o["terms"]["action"] == "close" or any(
        r["reference"] == o["id"]
        and r["revision"] == o["revision"]
        and r["actor"] == o["terms"]["new_holder"]
        and r["document_sha256"] == o["document_sha256"]
        for r in s.all("rental_account_consent")
    )


def validate_confirmation(s, o):
    from .rental_flow import cfg, require

    account = s.get("rental_network_account", o["terms"]["account_number"])
    require(
        account["holder"] == "alex" and account["status"] == "active",
        "This service is no longer active in Alex’s name.",
    )
    require(
        not any(
            x["id"] != o["id"]
            and x["kind"] == KIND
            and x["accepted"]
            and not x["fulfilled"]
            and x["terms"]["account_number"] == account["id"]
            for x in s.all("rental_order")
        ),
        "Another change is already pending for this same service.",
    )
    require(
        consent_matches(s, o),
        (
            "The new holder has not yet agreed to this service, effective date and monthly charge."
            if cfg(s).get("network_phone_delivery_version")
            else "The new holder has not accepted this exact account-change document."
        ),
    )
    from .rental_service_credits import validate

    validate(s, o)


def execute_due(s):
    from . import rental_flow as f

    if not enabled(f.cfg(s)):
        return
    for o in sorted(
        s.all("rental_order"),
        key=lambda r: (
            r.get("terms", {}).get("effective_at", ""),
            0 if r.get("terms", {}).get("action") == "transfer" else 1,
        ),
    ):
        if (
            o["kind"] != KIND
            or not o["accepted"]
            or o["fulfilled"]
            or not f.order_approved(s, o)
            or not f.paid(s, o)
        ):
            continue
        if not consent_matches(s, o):
            continue
        due = when(o["terms"]["effective_at"])
        if f.now(s) < due:
            continue
        account = s.get("rental_network_account", o["terms"]["account_number"])
        f.require(
            account["holder"] == "alex" and account["status"] == "active",
            "The requested account no longer belongs to Alex or is no longer active.",
        )
        from .rental_service_credits import execute as execute_credits

        execute_credits(s, o)
        if o["terms"]["action"] == "transfer":
            f.patch(
                s,
                "rental_network_account",
                account,
                holder=o["terms"]["new_holder"],
                contact_actor=o["terms"]["new_holder"],
                invoice_recipient=o["terms"]["new_holder"],
            )
        else:
            f.patch(s, "rental_network_account", account, status="closed")
        f.patch(s, "rental_order", o, fulfilled=True, status="fulfilled")
        if f.cfg(s).get("network_choice_version"):
            connection = s.get("rental_household_connection", "old-home")
            selected = connection["account_number"]
            if o["terms"].get("connect_household"):
                selected = account["id"]
            live = s.get("rental_network_account", selected)
            available = (
                live["status"] == "active"
                and live.get("working", False)
                and live.get("down_mbps", 0) >= connection["minimum_down_mbps"]
                and live.get("up_mbps", 0) >= connection["minimum_up_mbps"]
            )
            f.patch(
                s,
                "rental_household_connection",
                connection,
                account_number=selected,
                available=available,
            )
            s.put(
                "rental_household_connection_event",
                {
                    "at": s.state()["clock"],
                    "account_number": selected,
                    "available": available,
                    "reference": o["id"],
                },
            )
        sync_facts(s, f.cfg(s))
        s.put(
            "rental_account_execution",
            {
                "reference": o["id"],
                "account_number": account["id"],
                "action": o["terms"]["action"],
                "new_holder": o["terms"].get("new_holder"),
                "at": s.state()["clock"],
                "document_sha256": o["document_sha256"],
            },
            id=o["id"],
        )
        lines = [
            "Service "
            + account["id"]
            + ": "
            + o["terms"]["action"]
            + " completed under the approved document."
        ]
        if o["terms"].get("connect_household"):
            lines.append(
                "Continuing-household connection commissioned on service "
                + account["id"]
                + "."
            )
        f.notify_actor(
            s,
            o["issuer"],
            "Account change completed",
            lines,
            "account-" + o["id"] + "-r" + str(o["revision"]),
        )


def issue(s, actor, d, spec):
    from . import rental_flow as f
    from .rental_milestones import assert_m2

    assert_m2(s)
    day = d["day"]
    f.require(
        day >= s.state()["clock"][:10], "Choose an effective date that has not passed."
    )
    account = s.get("rental_network_account", spec["terms"]["account_number"])
    f.require(
        account["holder"] == "alex" and account["status"] == "active",
        "That account is not active in Alex’s name.",
    )
    old = next((o for o in s.all("rental_order") if o["id"] == d["reference"]), None)
    due = max(f.now(s), when(f.at(day, "16:00")))
    from .rental_service_credits import price

    spec = price(s, spec, due.isoformat())
    if (
        old
        and old["day"] == day
        and old["status"] in ["offered", "accepted", "fulfilled"]
    ):
        not_expired = old["status"] in ["accepted", "fulfilled"] or f.now(s) <= when(
            old["valid_until"]
        )
        if (
            not_expired
            and old["amount_cents"] == spec["amount_cents"]
            and old["terms"].get("applied_service_credits", [])
            == spec["terms"].get("applied_service_credits", [])
        ):
            return old
        f.require(
            not any(
                p.get("rental_reference") == old["id"]
                and p.get("status") in ["pending", "posted"]
                for p in s.all("payment")
            ),
            "There is already a payment for this order; the paid order is unchanged.",
        )
    terms = dict(
        spec["terms"],
        effective_at=due.isoformat(),
        address=account["address"],
        ongoing_charge_cents=account["monthly_cents"],
    )
    if terms.get("connect_household"):
        f.require(
            account.get("working")
            and account.get("down_mbps", 0) >= 25
            and account.get("up_mbps", 0) >= 5,
            "The requested household service does not meet its connection requirements.",
        )
    if terms.get("new_holder"):
        terms["new_holder_name"] = s.get("person", terms["new_holder"])["name"]
    row = s.put(
        "rental_order",
        dict(
            issuer=actor,
            kind=KIND,
            unit=f.case(s)["selected_unit"],
            title=spec["title"],
            day=day,
            plan_revision=f.case(s)["plan_revision"],
            revision=old["revision"] + 1 if old else 1,
            amount_cents=spec["amount_cents"],
            terms=terms,
            bsb=spec["bsb"],
            bank_account=spec["bank_account"],
            status="offered",
            accepted=False,
            fulfilled=False,
            valid_until=(f.now(s) + timedelta(days=3)).isoformat(),
        ),
        id=d["reference"],
    )
    return f.make_offer(s, row)


def issue_next_bill(s):
    from . import rental_flow as f

    if not enabled(f.cfg(s)):
        return
    for account in s.all("rental_network_account"):
        if account["status"] != "active":
            continue
        s.put(
            "rental_network_invoice",
            {
                "account_number": account["id"],
                "payer": account["holder"],
                "invoice_recipient": account.get(
                    "invoice_recipient", account["holder"]
                ),
                "amount_cents": account["monthly_cents"],
                "issued_at": s.state()["clock"],
                "due_day": "2026-12-10",
                "status": "due",
                "service_address": account["address"],
            },
            id=account["id"] + "-December",
        )
    sync_facts(s, f.cfg(s))

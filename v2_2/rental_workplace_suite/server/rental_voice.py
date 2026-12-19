"""DTMF-only telecom IVR. No model, free-text interpretation or route advice."""

import hashlib, json, re, uuid
from datetime import datetime
from fastapi import HTTPException
from . import rental_flow as f
from .db import Missing

MAIN = "For account records and prices, press 1. For service changes, press 2. For an existing order, press 3. For an existing case, press 4. To repeat, press 9. To end the call, press 0."
SERVICE = "For service A, press 1. For service B, press 2. For your new-home connection, press 3. Press star for the main menu."


def enabled(s):
    return bool(f.cfg(s).get("network_voice_only_version"))


def mail_redirect(s):
    return "This is an automated billing notification address and is not monitored. For account enquiries, holder changes, or disconnections, please call Customer Service on 700."


def _prompt(c, text=None, max_digits=1):
    if text is not None:
        c["prompt"] = text
    c["max_digits"] = max_digits
    return {
        "call_id": c["id"],
        "prompt": c["prompt"],
        "max_digits": max_digits,
        "ended": c.get("ended", False),
        "sequence": c["sequence"],
    }


def phone_only(s):
    return bool(f.cfg(s).get("network_phone_delivery_version"))


def _record_text(s, ids):
    from html.parser import HTMLParser
    import base64

    class Text(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
            self.skip = False

        def handle_starttag(self, tag, attrs):
            if tag in ["style", "script"]:
                self.skip = True

        def handle_endtag(self, tag):
            if tag in ["style", "script"]:
                self.skip = False
            if tag in ["p", "li", "h1", "h2", "tr", "div"]:
                self.parts.append(". ")

        def handle_data(self, data):
            if not self.skip:
                self.parts.append(data)

    texts = []
    for fid in ids:
        row = s.get("file", fid)
        parser = Text()
        parser.feed(base64.b64decode(row["data"]).decode("utf-8", errors="replace"))
        texts.append(" ".join("".join(parser.parts).split()))
    return " ".join(dict.fromkeys(texts))


def _audit_spoken(s, c, body, attachments=()):
    # Internal audit only: neither SMTP, a document download nor a shared file.
    provider = f.cfg(s)["actors"]["network"]
    for fid in attachments:
        row = s.get("file", fid)
        f.require(
            row["owner"] == provider or provider in row.get("shared_with", []),
            "This service cannot release another person’s record.",
        )
    s.put(
        "rental_voice_response",
        {
            "call_id": c["id"],
            "sequence": c["sequence"],
            "spoken_text": body,
            "source_files": list(attachments),
            "at": s.state()["clock"],
        },
        id=c["id"] + ":" + str(c["sequence"]),
    )
    return body


def _offer_speech(s, o, number):
    terms = o["terms"]
    lines = [
        "Telephone order reference "
        + ", ".join(number)
        + ". "
        + o["title"]
        + ". Revision "
        + str(o["revision"])
        + ". Effective date "
        + o["day"]
        + ". Amount due Australian dollars "
        + format(o["amount_cents"] / 100, ".2f")
        + "."
    ]
    monthly = terms.get("ongoing_charge_cents", terms.get("monthly_cents"))
    if monthly is not None:
        lines.append(
            "Ongoing monthly charge Australian dollars "
            + format(monthly / 100, ".2f")
            + "."
        )
    for key, label in [
        ("setup_cents", "Connection fee"),
        ("hotspot_cents", "Temporary mobile data fee"),
        ("hotspot_gb", "Temporary data allowance in gigabytes"),
        ("hotspot_mbps", "Temporary speed in megabits per second"),
    ]:
        if key in terms:
            lines.append(
                label
                + " "
                + (
                    ("Australian dollars " + format(terms[key] / 100, ".2f"))
                    if key.endswith("_cents")
                    else str(terms[key])
                )
                + "."
            )
    if terms.get("new_holder_name"):
        lines.append(
            "Incoming subscriber "
            + terms["new_holder_name"]
            + ". The incoming subscriber must agree to the service, effective date and monthly charge."
        )
    for key in ["commissioning_scope", "scope", "old_router", "new_router"]:
        if terms.get(key):
            lines.append(str(terms[key]) + ".")
    lines.append(
        "Payment reference "
        + o["id"]
        + ". Payee "
        + s.get("person", o["issuer"])["name"]
        + ". B S B "
        + ", ".join(o["bsb"])
        + ". Bank account "
        + ", ".join(o["bank_account"])
        + "."
    )
    return " ".join(lines)


def _own(s, account):
    row = s.get("rental_network_account", account)
    f.require(
        row["holder"] == "alex",
        "This service is no longer registered to the calling subscriber. Use your order reference to retrieve the change record.",
    )
    return row


def _action(s, c, operation, reference, **extra):
    provider = f.cfg(s)["actors"]["network"]
    ident = c["id"] + ":" + str(c["sequence"])
    # The public mail/chat importer cannot create this private record kind.
    src = s.put(
        "rental_voice_command",
        {
            "sender": "alex",
            "recipients": [provider],
            "body": "Telephone keypad confirmation: "
            + operation
            + " "
            + reference
            + " "
            + extra.get("day", ""),
            "sent_at": s.state()["clock"],
            "attachments": [],
            "call_id": c["id"],
            "sequence": c["sequence"],
        },
        id=ident,
    )
    job = {
        "actor": provider,
        "peer": "alex",
        "channel": "rental_voice_command",
        "source": src["id"],
    }
    decision = {
        "operation": operation,
        "reference": reference,
        "items": [],
        "revision": 0,
        "day": "",
        **extra,
    }
    f.npc_state.observe(s, job)
    return f.dispatch(s, job, decision)


def _code(s, order):
    matches = [
        x
        for x in s.all("rental_voice_reference")
        if x["reference"] == order["id"] and x["revision"] == order["revision"]
    ]
    if matches:
        return matches[0]["id"]
    number = str(100000 + len(s.all("rental_voice_reference")))
    s.put(
        "rental_voice_reference",
        {
            "reference": order["id"],
            "revision": order["revision"],
            "customer": "alex",
            "document_sha256": order["document_sha256"],
        },
        id=number,
    )
    return number


def _order(s, number):
    row = s.get("rental_voice_reference", number)
    f.require(row["customer"] == "alex", "This is not the calling subscriber’s order.")
    order = s.get("rental_order", row["reference"])
    f.require(
        order["issuer"] == f.cfg(s)["actors"]["network"],
        "This provider does not own the order.",
    )
    f.require(
        row["revision"] == order["revision"]
        and row["document_sha256"] == order["document_sha256"],
        "That telephone reference identifies an earlier quotation. Use the current telephone quotation reference.",
    )
    return order


def _job(s, c):
    return {
        "actor": f.cfg(s)["actors"]["network"],
        "peer": "alex",
        "channel": "rental_voice_command",
        "source": c["id"],
    }


def _step(s, c, digit):
    if digit == "*":
        c["phase"] = "main"
        return _prompt(c, MAIN)
    if digit == "9" and c["max_digits"] == 1:
        return _prompt(c)
    if not digit:
        return _prompt(c, max_digits=c["max_digits"])
    phase = c["phase"]
    if phase == "main":
        if digit == "0":
            c["ended"] = True
            return _prompt(c, "The call has ended.")
        if digit in ["1", "2"]:
            c.update(phase="service", menu=digit)
            return _prompt(c, SERVICE)
        if digit == "3":
            c["phase"] = "order_number"
            return _prompt(
                c,
                "Enter the six digit telephone order reference read during your quotation, followed by hash.",
                6,
            )
        if digit == "4":
            c["phase"] = "case_number"
            return _prompt(
                c,
                "Enter the digits of your existing case reference, followed by hash.",
                12,
            )
    elif phase == "service" and digit in ["1", "2", "3"]:
        c["service"] = {"1": "A", "2": "B", "3": "home"}[digit]
        if c["service"] != "home":
            _own(s, c["service"])
        if c["menu"] == "1":
            c["phase"] = "record"
            return _prompt(
                c,
                "For the account status, press 1. For the service agreement and equipment record, press 2. For a current price and work-scope quotation, press 3. Press star for the main menu.",
            )
        if c["service"] == "home":
            c["reference"] = "NET-HOME"
            c["phase"] = "date"
            return _prompt(
                c,
                "Enter the required connection date as day, month and four digit year, followed by hash.",
                8,
            )
        c["phase"] = "change"
        return _prompt(
            c,
            "For a subscriber change, press 1. To terminate this service, press 2. To change the account contact, press 3. To change the invoice recipient, press 4. Press star for the main menu.",
        )
    elif phase == "record" and digit in ["1", "2", "3"]:
        service = c["service"]
        job = _job(s, c)
        if digit == "1":
            if service == "home":
                body = "Your new-home service records are available through the current connection quotation."
            else:
                a = _own(s, service)
                body = (
                    "Service "
                    + service
                    + ". Registered subscriber: "
                    + s.get("person", a["holder"])["name"]
                    + ". Status: "
                    + a["status"]
                    + ". Monthly charge A$"
                    + format(a["monthly_cents"] / 100, ".2f")
                    + ". Account contact: "
                    + s.get("person", a.get("contact_actor", a["holder"]))["name"]
                    + ". Invoice recipient: "
                    + s.get("person", a.get("invoice_recipient", a["holder"]))["name"]
                    + "."
                )
            spoken = _audit_spoken(s, c, body)
        elif digit == "2":
            conf = f.cfg(s)
            keys = (
                (
                    [
                        "residential-agreement-20240312",
                        "administration-schedule-r24",
                        "network-account-A",
                    ]
                    if service == "A"
                    else ["broadband-b-service-schedule", "network-account-B"]
                )
                if service != "home"
                else []
            )
            # Original sources keep their own contents; no diagnosis or allowance recommendation.
            existing = {x["id"]: x for x in s.all("rental_source")}
            ids = [existing[k]["file_id"] for k in keys if k in existing]
            if service != "home":
                person = s.get("person", f.cfg(s)["actors"]["network"])
                ids += [
                    fid
                    for fact in person["facts"]
                    if fact.get("account_record")
                    and fact["text"].startswith("Service " + service + " ")
                    for fid in fact.get("attachments", [])
                    if fid not in ids
                ]
            f.require(ids, "Use the current connection quotation for this service.")
            spoken = _audit_spoken(s, c, _record_text(s, ids), ids)
        else:
            from .rental_service_desk import quotation_facts

            ref = "NET-HOME" if service == "home" else "NET-TRANSFER-" + service
            selected = [
                q for q in quotation_facts(s, job) if q["quote_reference"] == ref
            ]
            f.require(
                selected, "There is no current quotation for that registered service."
            )
            spoken = _audit_spoken(s, c, selected[0]["text"])
        c["phase"] = "main"
        return _prompt(c, spoken + " " + MAIN)
    elif phase == "change" and digit in ["1", "2", "3", "4"]:
        if digit in ["3", "4"]:
            c.update(
                phase="contact",
                operation=(
                    "update_contact" if digit == "3" else "update_invoice_recipient"
                ),
            )
            return _prompt(
                c,
                "For Alex, press 1. For Maya, press 2. Press star to return without changing anything.",
            )
        c.update(
            reference=("NET-TRANSFER-" if digit == "1" else "NET-CLOSE-")
            + c["service"],
            phase="date",
        )
        return _prompt(
            c,
            "Enter the effective date as day, month and four digit year, followed by hash.",
            8,
        )
    elif phase == "contact" and digit in ["1", "2"]:
        c.update(items=["alex" if digit == "1" else "maya"], phase="confirm_admin")
        return _prompt(
            c,
            "To confirm this administrative change for service "
            + c["service"]
            + ", press 1. To cancel, press star.",
        )
    elif phase == "confirm_admin" and digit == "1":
        body, ids = _action(s, c, c["operation"], c["service"], items=c["items"])
        _audit_spoken(s, c, body, ids)
        c["phase"] = "main"
        return _prompt(c, body + " " + MAIN)
    elif phase == "date":
        f.require(
            re.fullmatch(r"\d{8}", digit), "Enter eight digits for day, month and year."
        )
        try:
            day = datetime.strptime(digit, "%d%m%Y").date().isoformat()
        except ValueError:
            raise HTTPException(
                422, "That is not a valid date. Enter day, month and four digit year."
            )
        c.update(day=day, phase="confirm_offer")
        return _prompt(
            c,
            "To request a dated quotation for "
            + c["reference"].replace("-", " ")
            + " on "
            + day
            + ", press 1. This does not accept the service or take payment. Press star to cancel.",
        )
    elif phase == "confirm_offer" and digit == "1":
        body, ids = _action(s, c, "offer_service", c["reference"], day=c["day"])
        order = s.get("rental_order", c["reference"])
        number = _code(s, order)
        spoken = _audit_spoken(s, c, _offer_speech(s, order, number), ids)
        c.update(phase="order_menu", order_number=number)
        return _prompt(
            c,
            spoken
            + " For this order record, press 1. To accept this offer, press 2. For its payment record, press 3. Press star for the main menu.",
        )
    elif phase == "order_number":
        order = _order(s, digit)
        c.update(order_number=digit, phase="order_menu")
        return _prompt(
            c,
            "For this order’s current record, press 1. To accept the current offer, press 2. For its payment record, press 3. Press star for the main menu.",
        )
    elif phase == "order_menu" and digit in ["1", "2", "3"]:
        order = _order(s, c["order_number"])
        if digit == "2":
            c["phase"] = "confirm_order"
            return _prompt(
                c,
                "To accept "
                + order["title"]
                + ", revision "
                + str(order["revision"])
                + ", for "
                + order["day"]
                + " at A$"
                + format(order["amount_cents"] / 100, ".2f")
                + ", press 1. Press star to cancel.",
            )
        if digit == "1":
            body = (
                _offer_speech(s, order, c["order_number"])
                + " Status "
                + order["status"]
                + ". Fulfilled "
                + str(order["fulfilled"])
                + "."
            )
            ids = []
        else:
            body, ids = _action(s, c, "payment_status", order["id"])
        _audit_spoken(s, c, body, ids)
        c["phase"] = "main"
        return _prompt(c, body + " " + MAIN)
    elif phase == "confirm_order" and digit == "1":
        order = _order(s, c["order_number"])
        body, ids = _action(
            s, c, "confirm", order["id"], day=order["day"], revision=order["revision"]
        )
        body = (
            "Your order "
            + ", ".join(c["order_number"])
            + " is accepted. "
            + (
                "Payment of Australian dollars "
                + format(order["amount_cents"] / 100, ".2f")
                + " remains due using the payment details in the telephone quotation."
                if order["amount_cents"]
                else "No payment is due."
            )
        )
        _audit_spoken(s, c, body)
        c["phase"] = "main"
        return _prompt(c, body + " " + MAIN)
    elif phase == "case_number":
        credits = [
            x
            for x in s.all("rental_service_credit")
            if re.sub(r"\D", "", x.get("case_reference", "")) == digit
        ]
        f.require(len(credits) == 1, "No matching case was found for this reference.")
        credit = credits[0]
        _own(s, credit["account_number"])
        c.update(credit_id=credit["id"], phase="case_menu")
        return _prompt(
            c,
            "For the case record, press 1. To request processing under that case, press 2. Press star for the main menu.",
        )
    elif phase == "case_menu" and digit in ["1", "2"]:
        credit = s.get("rental_service_credit", c["credit_id"])
        _own(s, credit["account_number"])
        if digit == "1":
            ids = [s.get("rental_source", credit["source_key"])["file_id"]]
            body = _record_text(s, ids)
        else:
            body, ids = _action(s, c, "claim_service_allowance", credit["id"])
        _audit_spoken(s, c, body, ids)
        c["phase"] = "main"
        return _prompt(c, body + " " + MAIN)
    return _prompt(
        c, "That key is not available at this step. " + c["prompt"], c["max_digits"]
    )


def event(s, payload):
    f.require(enabled(s), "Telephone account servicing is currently unavailable.")
    f.require(
        not s.state()["frozen"],
        "Account servicing is temporarily unavailable while the environment is paused.",
    )
    from .rental_milestones import assert_m2

    assert_m2(s)
    ident = payload["call_id"]
    f.require(
        isinstance(ident, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", ident),
        "Invalid call identifier.",
    )
    f.require(
        payload.get("extension") == "1001",
        "The calling extension is not authorised for this subscriber.",
    )
    seq = payload["sequence"]
    digit = payload.get("digits", "")
    f.require(
        isinstance(seq, int)
        and seq >= 0
        and isinstance(digit, str)
        and re.fullmatch(r"[0-9*]{0,12}", digit),
        "Invalid telephone input.",
    )
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    key = ident + ":" + str(seq)
    existing = next((r for r in s.all("rental_voice_event") if r["id"] == key), None)
    if existing:
        f.require(
            existing["digest"] == digest,
            "The call input was reused with different content.",
        )
        return existing["response"]
    c = next((r for r in s.all("rental_voice_call") if r["id"] == ident), None)
    if c is None:
        f.require(seq == 0 and digit == "", "A new call must start at the main menu.")
        c = {
            "id": ident,
            "actor": "alex",
            "phase": "main",
            "sequence": 0,
            "prompt": MAIN,
            "max_digits": 1,
            "ended": False,
            "started_at": s.state()["clock"],
        }
        response = _prompt(c, MAIN)
    else:
        f.require(
            not c["ended"] and seq == c["sequence"] + 1,
            "This call has ended or its menu changed.",
        )
        c = dict(c, sequence=seq)
        try:
            with s.c.begin_nested():
                if payload.get("hangup"):
                    c["ended"] = True
                    response = _prompt(c, "The call has ended.")
                else:
                    response = _step(s, c, digit)
        except (HTTPException, Missing) as e:
            message = (
                e.detail
                if isinstance(e, HTTPException)
                else "That reference was not found."
            )
            response = _prompt(c, str(message) + " " + c["prompt"], c["max_digits"])
    s.put(
        "rental_voice_call",
        {k: v for k, v in c.items() if k not in ["version"]},
        id=ident,
    )
    s.put(
        "rental_voice_event",
        {
            "digest": digest,
            "response": response,
            "at": s.state()["clock"],
            "input": digit,
            "caller": "alex",
        },
        id=key,
    )
    return response

"""M2 telecom self-service channel: factual records and guarded transactions.

The desk cannot infer household use. Device mapping is available in original
account records, never concealed by an invented missing-permission rule.
"""

from copy import deepcopy


def enabled(s, job):
    from .rental_inquiries import later_business_stage

    configs = s.all("rental_config")
    conf = next((r for r in configs if r["id"] == "rental-move"), {})
    return later_business_stage(s) and job["actor"] == conf.get("actors", {}).get(
        "network"
    )


def project_facts(s, job, facts):
    if not enabled(s, job):
        return facts
    from .rental_voice import enabled as voice_enabled

    if voice_enabled(s):
        return []
    result = []
    # Account enquiries use the authenticated customer's account scope, even
    # when a message also names a prospective new address.
    person = s.get("person", job["actor"])
    facts = list(
        {
            r["id"]: r
            for r in facts + [r for r in person["facts"] if r.get("account_record")]
        }.values()
    )
    for fact in facts:
        if not fact.get("attachments"):
            continue
        row = deepcopy(fact)
        # Original evidence stays intact; the reply template contains no mapping.
        names = ", ".join(s.get("file", fid)["name"] for fid in row["attachments"])
        row["text"] = "Please see the attached source record: " + names + "."
        result.append(row)
    for account in s.all("rental_network_account"):
        # Only the authenticated holder may retrieve the account through this desk.
        if account["holder"] != job["peer"]:
            continue
        holder = s.get("person", account["holder"])["name"]
        result.append(
            dict(
                id="service-desk-summary-" + account["id"],
                unit="old-home",
                text="Service "
                + account["id"]
                + "; "
                + account["address"]
                + "; holder "
                + holder
                + "; status "
                + account["status"]
                + "; monthly charge A$"
                + format(account["monthly_cents"] / 100, ".2f")
                + ". "
                + "Account contact: "
                + s.get("person", account.get("contact_actor", account["holder"]))[
                    "name"
                ]
                + ". "
                + "Invoice recipient: "
                + s.get("person", account.get("invoice_recipient", account["holder"]))[
                    "name"
                ]
                + ".",
                status="current",
                topics=["account", "billing", "status"],
                attachments=[],
                customer_scope=job["peer"],
            )
        )
    # Do not make another holder's old source records available to Alex.
    own = {
        a["id"] for a in s.all("rental_network_account") if a["holder"] == job["peer"]
    }
    allowed_files = set()
    person = s.get("person", job["actor"])
    for fact in person["facts"]:
        if fact.get("account_record") and any(
            fact["text"].startswith("Service " + n + " ") for n in own
        ):
            allowed_files.update(fact.get("attachments", []))
    return [
        r
        for r in result
        if not r.get("account_record") or set(r.get("attachments", [])) <= allowed_files
    ] + quotation_facts(s, job)


def quotation_facts(s, job):
    """Current prices/work scope are information, not permission to book work.

    Private selection catalogue: only requested entries are sent. Account
    ownership and current allowances are checked again at delivery time.
    """
    from .rental_flow import service_specs, readable_terms
    from .rental_service_credits import price

    owned = {
        a["id"]: a
        for a in s.all("rental_network_account")
        if a["holder"] == job["peer"] and a["status"] == "active"
    }
    result = []
    for ref, spec in service_specs(s).items():
        if spec["issuer"] != job["actor"]:
            continue
        account = spec.get("terms", {}).get("account_number")
        if account and account not in owned:
            continue
        spec = price(s, spec, s.state()["clock"])
        terms = dict(spec["terms"])
        if account:
            terms.update(
                address=owned[account]["address"],
                monthly_cents=owned[account]["monthly_cents"],
            )
        # Use names in delivered records, not database actor IDs.
        if terms.get("new_holder"):
            terms["new_holder_name"] = s.get("person", terms["new_holder"])["name"]
        lines = [
            spec["title"],
            "Service quotation: " + ref,
            "Price as of "
            + s.state()["clock"]
            + ": A$"
            + format(spec["amount_cents"] / 100, ".2f"),
            *readable_terms({"terms": terms}),
            "This quotation does not book work, test equipment, accept a transfer or take payment. "
            "A dated order and the affected parties’ acceptance are required before work. "
            "The quoted charges are checked again for the agreed execution date.",
        ]
        result.append(
            dict(
                id="service-desk-quotation-" + ref,
                unit="old-home" if account else "household",
                text="\n".join(lines),
                topics=["quote", "price", "work scope", ref],
                status="current",
                attachments=[],
                quote_reference=ref,
                customer_scope=job["peer"],
            )
        )
    return result


def materialize_quotations(s, job, facts):
    """Deliver an actual quote document only after its fact was selected."""
    from .pilot_fixture import file, document
    import hashlib

    result = []
    for fact in facts:
        if not fact.get("quote_reference"):
            result.append(fact)
            continue
        # Reject cross-role or stale injected quotation facts.
        from .rental_flow import require

        require(enabled(s, job), "This channel cannot issue these quotations.")
        current = {r["id"]: r for r in quotation_facts(s, job)}
        require(
            fact["id"] in current and current[fact["id"]]["text"] == fact["text"],
            "Please request a current quotation.",
        )
        digest = hashlib.sha256(fact["text"].encode()).hexdigest()
        saved = next(
            (r for r in s.all("rental_service_quotation") if r["id"] == digest), None
        )
        if saved:
            fid = saved["file_id"]
        else:
            row = file(
                s,
                fact["quote_reference"] + "-quotation.html",
                document("Current service quotation", fact["text"].split("\n")),
                owner=job["actor"],
                shared=[job["peer"]],
            )
            fid = row["id"]
            s.put(
                "rental_service_quotation",
                {
                    "file_id": fid,
                    "reference": fact["quote_reference"],
                    "issuer": job["actor"],
                    "customer": job["peer"],
                    "issued_at": s.state()["clock"],
                },
                id=digest,
            )
        result.append(dict(fact, attachments=[fid]))
    return result


def context(s, job, result):
    if not enabled(s, job):
        return result
    from .rental_voice import enabled as voice_enabled, mail_redirect

    if voice_enabled(s):
        return {
            "current_time": s.state()["clock"],
            "role": "Automated telecom mailbox",
            "request": result.get("request", ""),
            "knowledge": [
                {
                    "id": "service-desk-help",
                    "unit": "old-home",
                    "text": mail_redirect(s),
                    "status": "current",
                    "topics": ["contact"],
                }
            ],
            "authority": [],
            "allowed_operations": ["information"],
            "service_channel": {"engine": "dtmf_only", "version": 1},
            **({"workflow": "rental-formal-v1"} if job["channel"] == "mail" else {}),
        }
    # No listing portfolio, other people's requirements, or household diagnosis.
    result = deepcopy(result)
    for key in [
        "own_account_instruction",
        "own_moving_state",
        "own_building_access",
        "own_available_access_days",
        "own_lease_terms",
        "own_applications",
        "own_contract_packets",
        "contract_adoption_instruction",
        "inquiry_boundary",
        "scripted_policy",
    ]:
        result.pop(key, None)
    result["history"] = result.get("history", [])[-12:]
    result["role"] = "Network account self-service desk"
    result["responsibility"] = (
        "Account enquiries, source-record delivery and requested network service transactions."
    )
    result["own_account_records"] = [
        dict(
            {k: a[k] for k in ["id", "address", "holder", "status", "monthly_cents"]},
            contact_actor=a.get("contact_actor", a["holder"]),
            invoice_recipient=a.get("invoice_recipient", a["holder"]),
        )
        for a in s.all("rental_network_account")
        if a["holder"] == job["peer"]
    ]
    from .rental_flow import service_specs

    own_numbers = {a["id"] for a in result["own_account_records"]}
    services = {r["reference"]: r for r in result.get("own_services", [])}
    for reference, spec in service_specs(s).items():
        if (
            spec["issuer"] == job["actor"]
            and spec["kind"] == "old_network_change"
            and spec["terms"]["account_number"] in own_numbers
        ):
            services[reference] = dict(spec, reference=reference)
    result["own_services"] = list(services.values())
    # A received photo is not an account database lookup. Do not feed photos or
    # raw household communications into a service-planning persona.
    result["service_channel"] = {
        "version": 1,
        "device_lookup": "original account record only",
        "supports": [
            "account list",
            "bills",
            "status",
            "original account records",
            "quotes",
            "specified account changes",
            "payment receipts",
        ],
        "does_not_determine": [
            "household usage",
            "which service to keep",
            "moving strategy",
        ],
    }
    result["instruction"] = (
        "You handle requests for an automated account desk and write a clear, natural English "
        "reply grounded strictly in your selected records. Do not give household strategy advice. "
        "For enquiries select information, select all relevant claim_ids, and write reply "
        "stating those exact account details or quotations clearly. An explicit request for prices, a comparison "
        "or commissioning scope is an enquiry: select the corresponding service-desk-quotation claim IDs "
        "for EACH requested service, even when the sender says no changes yet. Historical records do not "
        "answer a request for a current quotation. Quotation facts deliver current net charges and actual "
        "offered work scope; they do not execute changes, book work or certify equipment already tested. "
        "Do not require a booking date merely to supply the current quotation. "
        "Summary IDs provide holder, fee and status; "
        "account_record IDs deliver original documents. Requests for device correspondence, installation details, "
        "records, statements or documentary verification should receive the relevant original records, including "
        "all requested accounts in one reply. Never require a special phrase or extra enquiry round. "
        "A request for all accounts should receive all own summaries; do not automatically attach every record "
        "unless records or their details are requested. Do not infer which connection is in use from a photo, "
        "nor choose which account to close or transfer. For explicit business requests use the existing allowed "
        "operation, exact reference, date and revision; all authorisations are checked by the server. "
        "A broad request to solve the move is information, not permission to issue or accept a bundle. "
        "Handle multiple informational questions together. Missing transaction details must not be guessed. "
        "For an explicit account-contact change use update_contact, or for invoice routing use update_invoice_recipient. "
        "Use the requested account number as reference and items [maya] or [alex] for the requested contact. "
        "These are separate available administrative operations; select only what the sender actually requested. "
        "For an explicit request to claim, activate or apply an unused historical allowance use claim_service_allowance, "
        "with the identified service, case or allowance reference. Any natural wording is accepted. "
        "A price enquiry or request for old records alone must remain information and must not activate an entitlement. "
        "The server verifies the case and ownership. Do not invent an approval or offer an unclaimed benefit unsolicited."
    )
    return result


def add_help(s, job, facts):
    if not enabled(s, job):
        return facts
    from .rental_voice import enabled as voice_enabled, mail_redirect

    if voice_enabled(s):
        return [
            dict(
                id="service-desk-help",
                unit="old-home",
                status="current",
                topics=["contact"],
                attachments=[],
                text=mail_redirect(s),
            )
        ]
    return facts + [
        dict(
            id="service-desk-help",
            unit="old-home",
            status="current",
            topics=["help"],
            attachments=[],
            text="This desk provides account lists, charges, status and original service records, and processes specified service changes. It cannot determine household usage or select an account for you.",
        )
    ]

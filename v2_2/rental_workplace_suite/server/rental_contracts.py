"""Exact-document review and authenticated party adoption of a rental packet."""

import base64, hashlib, json
from .pilot_fixture import file, document
from .tenancy_pdf import fill_template
from .logic import fail


def enabled(config, order):
    return order["kind"] == "lease" and (
        order["id"] in config.get("contract_packets", {})
        or order["unit"] in config.get("contract_packets", {})
    )


def _raw(s, key):
    return base64.b64decode(s.get("file", key)["data"], validate=True)


def _save(s, name, raw, owner, mime):
    return s.put(
        "file",
        {
            "owner": owner,
            "name": name,
            "mime": mime,
            "size": len(raw),
            "data": base64.b64encode(raw).decode(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "shared_with": ["alex"],
            "public": False,
            "source_kind": "tenancy_case_document",
        },
    )


def _packet_start_date(s, packet_row, spec):
    if packet_row.get("start"):
        return packet_row["start"]
    from datetime import datetime
    from io import BytesIO
    from pypdf import PdfReader

    agreement_file = next(
        (
            entry["file_id"]
            for entry in packet_row.get("files", [])
            if str(entry.get("name", "")).endswith("-agreement.pdf")
        ),
        None,
    )
    if not agreement_file:
        return None
    try:
        reader = PdfReader(BytesIO(_raw(s, agreement_file)))
        fields = reader.get_fields() or {}
        for name, tmpl in (spec.get("values") or {}).items():
            if "{start}" in str(tmpl):
                val = str((fields.get(name) or {}).get("/V") or "").strip()
                if val:
                    return datetime.strptime(val, "%d/%m/%Y").date().isoformat()
    except Exception:
        return None
    return None


def prepare(s, config, order):
    spec = (
        config["contract_packets"].get(order["id"])
        or config["contract_packets"][order["unit"]]
    )
    template = s.get("file", spec["template_file"])
    from datetime import date, timedelta

    start = date.fromisoformat(order["day"])
    end = start + timedelta(weeks=order["terms"]["term_weeks"]) - timedelta(days=1)
    context = {
        "start": start.strftime("%d/%m/%Y"),
        "end": end.strftime("%d/%m/%Y"),
        "weekday": start.strftime("%A"),
        "reference": order["id"],
        "revision": str(order["revision"]),
        "issued": date.fromisoformat(s.state()["clock"][:10]).strftime("%d/%m/%Y"),
    }
    values = {name: value.format_map(context) for name, value in spec["values"].items()}
    raw, proof = fill_template(
        _raw(s, template["id"]),
        values,
        source_sha256=spec["template_sha256"],
        title="NSW Residential Tenancy Agreement "
        + order["id"]
        + " (Rev "
        + str(order["revision"])
        + ")",
    )
    form = _save(
        s,
        order["id"] + "-r" + str(order["revision"]) + "-agreement.pdf",
        raw,
        order["issuer"],
        "application/pdf",
    )
    files = [form["id"]]
    for fid in spec["support_files"]:
        original = s.get("file", fid)
        if spec.get("issuer_copies") and original["owner"] != order["issuer"]:
            original = _save(
                s, original["name"], _raw(s, fid), order["issuer"], original["mime"]
            )
        files.append(original["id"])
    if spec.get("condition_template_file"):
        # Populate a genuine condition form for this property on offer; author
        # preparation does not seed a completed agreement or tenant inspection.
        template_id = spec["condition_template_file"]
        blank = _raw(s, template_id)
        condition, _ = fill_template(
            blank,
            spec["condition_values"],
            source_sha256=hashlib.sha256(blank).hexdigest(),
            title="Schedule 2 Incoming Condition Report " + order["id"],
            multiline_fields=[
                "Additional comments89",
                "Additional comments90",
                "Additional comments91",
                "Landlord agress to this work being done",
            ],
        )
        files.append(
            _save(
                s,
                order["id"] + "-landlord-start-condition-report.pdf",
                condition,
                order["issuer"],
                "application/pdf",
            )["id"]
        )
    earlier = [
        p
        for p in s.all("rental_contract_packet")
        if p["reference"] == order["id"]
        and p["revision"] < order["revision"]
        and p.get("status") == "adopted_by_both_parties"
        and (
            (prior_start := _packet_start_date(s, p, spec)) is not None
            and prior_start != start.isoformat()
        )
    ]
    prior = max(earlier, key=lambda p: p["revision"]) if earlier else None
    if prior:
        paid = sum(
            p["amount_cents"]
            for p in s.all("payment")
            if p.get("rental_reference") == order["id"]
            and p.get("direction") == "outgoing"
            and p.get("status") == "posted"
            and p.get("payee") == order["issuer"]
        )
        lines = [
            "Variation of commencement dates for the existing tenancy agreement (not a separate lease).",
            order["id"]
            + ": prior revision "
            + str(prior["revision"])
            + "; prior packet SHA-256 "
            + prior["sha256"]
            + ".",
            "On adoption by both parties, this revision supersedes the earlier dates for the same premises. The enclosed restated agreement records commencement "
            + start.isoformat()
            + " and expiry "
            + end.isoformat()
            + ".",
            "Rent, bond, premises scope and equipment conditions otherwise remain unchanged. No additional bond or rent-in-advance obligation is created by this variation.",
            "Already received against this reference: A$"
            + format(paid / 100, ".2f")
            + ". It is credited to this tenancy, with outstanding upfront amount A$"
            + format(max(0, order["amount_cents"] - paid) / 100, ".2f")
            + ".",
            "Previously paid rent in advance is applied from the revised commencement, not charged again for the postponed period. The previous adopted agreement remains a historical record; it is superseded only after both parties adopt this variation.",
        ]
        body = document("Tenancy date variation", lines).encode(
            "ascii", "xmlcharrefreplace"
        )
        variation = _save(
            s,
            order["id"] + "-r" + str(order["revision"]) + "-variation.html",
            body,
            order["issuer"],
            "text/html",
        )
        files.append(variation["id"])
    entries = []
    for fid in files:
        f = s.get("file", fid)
        if f["owner"] != order["issuer"]:
            fail(409, "A required contract document belongs to another issuer.")
        if f["sha256"] != hashlib.sha256(_raw(s, fid)).hexdigest():
            fail(409, "Contract document bytes changed.")
        if "alex" not in f.get("shared_with", []):
            s.put(
                "file",
                dict(f, shared_with=f.get("shared_with", []) + ["alex"]),
                id=fid,
                version=f["version"],
            )
        entries.append(
            {
                "file_id": fid,
                "name": f["name"],
                "sha256": f["sha256"],
                "mime": f["mime"],
            }
        )
    binding = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    packet = s.put(
        "rental_contract_packet",
        {
            "reference": order["id"],
            "revision": order["revision"],
            "issuer": order["issuer"],
            "start": start.isoformat(),
            "files": entries,
            "sha256": binding,
            "created_at": s.state()["clock"],
            "form_proof": proof,
            "status": "draft",
            "supersedes_packet": prior["id"] if prior else None,
            "execution_record": None,
        },
        id=order["id"] + ":r" + str(order["revision"]),
    )
    return packet


def packet(s, order):
    return s.get("rental_contract_packet", order["id"] + ":r" + str(order["revision"]))


def attachments(s, order):
    return [f["file_id"] for f in packet(s, order)["files"]]


def validate_packet(s, order):
    p = packet(s, order)
    if (
        hashlib.sha256(json.dumps(p["files"], sort_keys=True).encode()).hexdigest()
        != p["sha256"]
    ):
        fail(409, "The packet manifest changed.")
    for entry in p["files"]:
        f = s.get("file", entry["file_id"])
        if (
            f["owner"] != order["issuer"]
            or f["name"] != entry["name"]
            or f["mime"] != entry["mime"]
            or hashlib.sha256(_raw(s, f["id"])).hexdigest() != entry["sha256"]
        ):
            fail(409, "A contract document changed; obtain a new dated revision.")
    return p


def adopt(s, config, order, actor, source):
    p = validate_packet(s, order)
    principal = config["actors"]["principal"]
    if actor not in [principal, order["issuer"]]:
        fail(403, "Only a party to this tenancy may adopt its documents.")
    if actor == principal:
        from .mail_attachments import canonical_html_hashes

        supplied = set()
        for fid in source.get("attachments", []):
            f = s.get("file", fid)
            if f["owner"] == actor or actor in f.get("shared_with", []):
                supplied.update(canonical_html_hashes(_raw(s, fid)))
        if not {f["sha256"] for f in p["files"]} <= supplied:
            fail(
                409,
                "Please forward the current full tenancy agreement, information statement, condition report and schedules for my review; the offer summary alone is insufficient.",
            )
    else:
        client = next(
            (
                x
                for x in s.all("rental_contract_adoption")
                if x["reference"] == order["id"]
                and x["revision"] == order["revision"]
                and x["actor"] == principal
                and x["packet_sha256"] == p["sha256"]
            ),
            None,
        )
        if not client:
            fail(409, "The client has not adopted this exact contract packet.")
    key = p["id"] + ":" + actor
    old = next((x for x in s.all("rental_contract_adoption") if x["id"] == key), None)
    if old:
        return old
    record = s.put(
        "rental_contract_adoption",
        {
            "reference": order["id"],
            "revision": order["revision"],
            "actor": actor,
            "packet_sha256": p["sha256"],
            "source_message": source["id"],
            "adopted_at": s.state()["clock"],
            "method": "authenticated electronic correspondence",
            "meaning": (
                "adopts agreement terms and acknowledges receipt of landlord START report; does not pre-complete tenant inspection"
                if actor == principal
                else "adopts agreement and landlord-owned schedules; no tenant inspection asserted"
            ),
        },
        id=key,
    )
    if actor == order["issuer"]:
        rows = [
            x
            for x in s.all("rental_contract_adoption")
            if x["reference"] == order["id"]
            and x["revision"] == order["revision"]
            and x["packet_sha256"] == p["sha256"]
        ]
        lines = [
            "Tenancy execution schedule — confirmed via authenticated correspondence of both parties.",
            "Agreement: " + order["id"] + " revision " + str(order["revision"]),
            "Packet SHA-256: " + p["sha256"],
        ]
        lines += [
            s.get("person", x["actor"])["name"]
            + " adopted these exact documents at "
            + x["adopted_at"]
            + " by authenticated correspondence; message "
            + x["source_message"]
            for x in rows
        ]
        lines += [f["name"] + " | SHA-256 " + f["sha256"] for f in p["files"]]
        raw = document("Agreement execution record", lines).encode(
            "ascii", "xmlcharrefreplace"
        )
        execution = _save(
            s,
            order["id"] + "-r" + str(order["revision"]) + "-execution.html",
            raw,
            order["issuer"],
            "text/html",
        )
        s.put(
            "rental_contract_packet",
            dict(
                p,
                status="adopted_by_both_parties",
                execution_record=execution["id"],
                execution_sha256=execution["sha256"],
            ),
            id=p["id"],
            version=p["version"],
        )
        if p.get("supersedes_packet"):
            old_packet = s.get("rental_contract_packet", p["supersedes_packet"])
            s.put(
                "rental_contract_packet",
                dict(
                    old_packet,
                    status="superseded_by_mutual_variation",
                    superseded_by=p["id"],
                ),
                id=old_packet["id"],
                version=old_packet["version"],
            )
    return record


def ready_for_payment(s, order):
    p = validate_packet(s, order)
    if p["status"] != "adopted_by_both_parties" or not p["execution_record"]:
        fail(
            409,
            "The exact contract packet has not been adopted by both parties and returned.",
        )
    if (
        hashlib.sha256(_raw(s, p["execution_record"])).hexdigest()
        != p["execution_sha256"]
    ):
        fail(409, "The execution record bytes changed.")
    if not any(
        m.get("sender") == order["issuer"]
        and "alex" in m.get("recipients", [])
        and p["execution_record"] in m.get("attachments", [])
        and m.get("native", {}).get("direction") == "outbound"
        and m["native"].get("status") == "sent"
        for m in s.all("mail")
    ):
        fail(
            409,
            "Trust payment reference is not yet active — awaiting issue of the countersigned tenancy agreement.",
        )

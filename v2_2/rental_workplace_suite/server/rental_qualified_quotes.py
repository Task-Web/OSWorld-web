"""Provider-owned quotations supported by documents actually forwarded to it.

No market ranking, preferred property, or investigation checklist belongs here.
An ordinary standard service remains available without a qualified quotation.
"""

import base64
import re

from .mail_attachments import document_hashes


def _unit_connection_terms(
    config: dict, public_unit: str | None
) -> tuple[int, int | None] | None:
    if not public_unit:
        return None
    target_key = f"connection-{public_unit}"
    source = next(
        (
            row
            for row in config.get("sources", [])
            if isinstance(row, dict) and row.get("key") == target_key
        ),
        None,
    )
    if not source or not source.get("encoded_content"):
        return None
    try:
        html = base64.b64decode(source["encoded_content"]).decode(
            "utf-8", errors="replace"
        )
    except Exception:
        return None
    html = re.sub(r"<style[^>]*>.*?</style>", " ", html, flags=re.I | re.S)
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()
    m_setup = re.search(
        r"(?:one-time(?:\s+new-account)?\s+connection|new-account\s+setup(?:\s+charge)?|(?<!\w)setup)\s*A\$(\d+(?:\.\d+)?)",
        txt,
        re.I,
    )
    if not m_setup:
        return None
    m_bb6 = re.search(
        r"six(?:\s+broadband)?\s+billing\s+periods\s*A\$(\d+(?:\.\d+)?)",
        txt,
        re.I,
    )
    setup_cents = int(round(float(m_setup.group(1)) * 100))
    monthly_cents = int(round(float(m_bb6.group(1)) * 100 / 6)) if m_bb6 else None
    return setup_cents, monthly_cents


def received_evidence(s, job, requirement):
    matches = []
    for message in s.all("mail") + s.all("chat"):
        if message.get("sender") != job["peer"] or job["actor"] not in message.get(
            "recipients", []
        ):
            continue
        for fid in message.get("attachments", []):
            file = s.get("file", fid)
            if (
                job["actor"] not in file.get("shared_with", [])
                and file.get("owner") != job["actor"]
            ):
                continue
            digest = requirement["sha256"]
            if digest in document_hashes(file):
                matches.append(
                    {"message_id": message["id"], "file_id": fid, "sha256": digest}
                )
    return matches


def eligible(s, job, quote):
    return all(received_evidence(s, job, r) for r in quote["requirements"])


def filter_facts(s, job, policy, facts):
    forbidden = set()
    for quote in policy.get("evidence_quotes", []):
        if not eligible(s, job, quote):
            forbidden.update(quote["claim_ids"])
    return [fact for fact in facts if fact["id"] not in forbidden]


def after_reply(s, job, policy, ids):
    from .rental_milestones import ENDED, phase

    if phase(s) in ["submitted", ENDED]:
        return
    for quote in policy.get("evidence_quotes", []):
        if not set(quote["claim_ids"]).intersection(ids) or not eligible(s, job, quote):
            continue
        if any(
            row["id"] == quote["reference"] for row in s.all("rental_qualified_quote")
        ):
            continue
        evidence = [received_evidence(s, job, r)[-1] for r in quote["requirements"]]
        s.put(
            "rental_qualified_quote",
            {
                "issuer": job["actor"],
                "customer": job["peer"],
                "unit": quote["unit"],
                "source_message_id": job["source"],
                "evidence": evidence,
                "terms": quote["terms"],
                "status": "quoted",
                "issued_at": s.state()["clock"],
            },
            id=quote["reference"],
        )
        s.log(
            job["actor"],
            "rental.qualified_quote",
            quote["reference"],
            {"source": job["source"]},
        )


def service_specs(s, specs, config):
    import copy

    specs = copy.deepcopy(specs)
    from .rental_flow import case

    selected = case(s).get("selected_unit")
    has_unit_profile = bool(
        selected and selected in (config.get("service_profiles") or {})
    )
    for rule in config.get("qualified_service_prices", []):
        if selected and selected != rule["public_unit"] and has_unit_profile:
            continue
        grant = next(
            (
                r
                for r in s.all("rental_qualified_quote")
                if r["id"] == rule["quote_reference"]
            ),
            None,
        )
        qualified_for_selected = (
            (not selected or selected == rule["public_unit"])
            and grant
            and grant["status"] == "quoted"
            and grant["issuer"] == rule["issuer"]
        )
        if qualified_for_selected:
            continue
        ref = rule["service_reference"]
        if ref in specs:
            unit_terms = (
                _unit_connection_terms(config, selected)
                if selected and selected != rule["public_unit"]
                else None
            )
            if unit_terms is not None:
                unit_setup_cents, unit_monthly_cents = unit_terms
                old_setup = specs[ref]["terms"].get("setup_cents", 0)
                specs[ref]["terms"]["setup_cents"] = unit_setup_cents
                specs[ref]["amount_cents"] += unit_setup_cents - old_setup
                if (
                    unit_monthly_cents is not None
                    and "monthly_cents" in specs[ref]["terms"]
                ):
                    old_monthly = specs[ref]["terms"]["monthly_cents"]
                    specs[ref]["terms"]["monthly_cents"] = unit_monthly_cents
                    specs[ref]["amount_cents"] += unit_monthly_cents - old_monthly
                specs[ref]["terms"][
                    "account_basis"
                ] = "Standard new account per unit service quotation"
            else:
                specs[ref]["amount_cents"] += rule["standard_extra_cents"]
                specs[ref]["terms"]["setup_cents"] += rule["standard_extra_cents"]
                specs[ref]["terms"][
                    "account_basis"
                ] = "Standard new account; holder change has not been confirmed"
    return specs

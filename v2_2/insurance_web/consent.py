"""Authentic, actually shared authority for a custodian's scoped disclosure.

The custodian interprets the scope; the application verifies provenance, case,
grantor and what was actually supplied. No particular permission filename is an
authorization token. This module contains no insurance outcome or task answers.
"""

from __future__ import annotations

import copy
from datetime import datetime
from unicodedata import normalize


HYPHEN_FORMS = str.maketrans({"\u2010": "-", "\u2011": "-"})


class ConsentContextChanged(ValueError):
    """The recipient received another message while its reply was generated."""


def validate(scenario: dict, role: dict, documents: dict) -> None:
    contacts = {c["address"].lower() for c in scenario["contacts"]}
    for record, requirement in role.get("record_release_requirements", {}).items():
        policy = requirement.get("consent")
        if policy is None:
            continue
        if (
            not isinstance(policy, dict)
            or set(policy) != {"grantor", "scope"}
            or not isinstance(policy["grantor"], str)
            or policy["grantor"].lower() not in contacts
            or not isinstance(policy["scope"], str)
            or not 1 <= len(policy["scope"].strip()) <= 2000
            or record not in role.get("private_records", [])
            or record not in documents
        ):
            raise ValueError("A consent policy needs an existing grantor and disclosure scope")
    for doc in documents.values():
        issuer = doc.get("authorization_issuer")
        if issuer is not None and (
            not isinstance(issuer, str) or issuer.lower() not in contacts
        ):
            raise ValueError("An authority document needs an existing issuer")
        extract = doc.get("authorization_excerpt")
        if extract is not None and (
            not issuer or not isinstance(extract, str) or not extract.strip()
            or _normal(extract) not in _normal(doc.get("body", ""))
        ):
            raise ValueError("A signed authorization excerpt must preserve actual source text")


def _normal(value: str) -> str:
    return " ".join(normalize("NFC", value).translate(HYPHEN_FORMS).split())


def context(workbench, job: dict, role: dict, history: list[dict]) -> dict:
    policies = {
        record: copy.deepcopy(requirement["consent"])
        for record, requirement in role.get("record_release_requirements", {}).items()
        if requirement.get("consent")
        and workbench.documents[record]["claim_id"] == job["claim_id"]
    }
    if not policies:
        return {}
    grantors = {p["grantor"].lower() for p in policies.values()}
    outgoing = [m for m in history if m.get("direction") == "out"]
    shared = {ref for m in outgoing for ref in m.get("attachments", [])}
    evidence = []
    for ref in sorted(shared):
        doc = workbench.documents.get(ref, {})
        issuer = doc.get("authorization_issuer", "").lower()
        if doc.get("claim_id") == job["claim_id"] and issuer in grantors:
            evidence.append(dict(
                id="document:" + ref, grantor=issuer,
                kind="Actually supplied signed authority", title=doc["title"],
                text=doc.get("body", ""), issued_at=doc.get("date", ""),
            ))
    # A complete signed consent excerpt is a source, too. It preserves the
    # declaration, limitations and signature without sending unrelated ID data.
    visible = set(job.get("visible_snapshot", []))
    latest_receipt = max((message.get("at", "") for message in outgoing), default="")
    # Refresh may follow the adjuster's receipt of another authority source.
    # Only a complete extract actually supplied after that recorded receipt is
    # exposed; visibility alone never gives the custodian its contents.
    for ref, received_at in workbench.state.get("received_at", {}).items():
        try:
            if datetime.fromisoformat(received_at) <= datetime.fromisoformat(latest_receipt):
                visible.add(ref)
        except (TypeError, ValueError):
            continue
    for ref in sorted(visible - shared):
        doc = workbench.documents.get(ref, {})
        issuer = doc.get("authorization_issuer", "").lower()
        extract = doc.get("authorization_excerpt", "")
        if (doc.get("claim_id") == job["claim_id"] and issuer in grantors
            and extract and any(_normal(extract) in _normal(m.get("body", "")) for m in outgoing)):
            evidence.append(dict(id="extract:" + ref, grantor=issuer,
                                 kind="Actually supplied complete signed consent extract",
                                 title=doc["title"], text=extract))
    # Native forwarding sends the complete original and its actual reply
    # context. A selected sentence is not silently upgraded to a complete grant.
    forwarded = {ref for m in outgoing for ref in m.get("forwarded_message_ids", [])}
    received_ids = {message["id"] for message in outgoing}
    current = max(i for i, m in enumerate(workbench.state["messages"])
                  if m["id"] in received_ids)
    for message in workbench.state["messages"][:current]:
        sender = message.get("from", "").lower()
        if (message.get("claim_id") != job["claim_id"]
            or message.get("direction") != "in" or sender not in grantors):
            continue
        if message["id"] in forwarded:
            parent = next((m for m in workbench.state["messages"][:current]
                           if m["id"] == message.get("reply_to")), None)
            content = message["body"]
            if message["id"] in forwarded and parent:
                content += "\n\nIn reply to:\n" + parent["body"]
            evidence.append(dict(
                id="message:" + message["id"], grantor=sender,
                kind="Complete authenticated customer message actually forwarded",
                title=message.get("subject", ""), text=content,
                issued_at=message.get("at", ""),
            ))
    return dict(consent_requirements=policies, received_authorities=evidence)


def validate_decisions(decisions: object, value: dict, selected: list[str]) -> list[dict]:
    """Validate the character's scope judgment against real supplied evidence."""
    policies = value.get("consent_requirements", {})
    if not isinstance(decisions, list) or len(decisions) > len(selected):
        raise ValueError("Provide one authorization assessment per selected protected record")
    evidence = {item["id"]: item for item in value.get("received_authorities", [])}
    expected = set(selected).intersection(policies)
    seen = set()
    clean = []
    for decision in decisions:
        if not isinstance(decision, dict) or set(decision) != {"record_id", "authority_ids", "reason"}:
            raise ValueError("Authorization assessments need record_id, authority_ids and reason")
        record, refs, reason = (decision["record_id"], decision["authority_ids"], decision["reason"])
        if (not isinstance(record, str) or record not in expected or record in seen
            or not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs)
            or len(refs) != len(set(refs)) or not set(refs).issubset(evidence)
            or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000):
            raise ValueError("Use selected protected records and actually received authority sources only")
        if any(evidence[ref]["grantor"].lower() != policies[record]["grantor"].lower() for ref in refs):
            raise ValueError("This record needs consent from its own data subject or purchaser")
        seen.add(record)
        clean.append(copy.deepcopy(decision))
    if seen != expected:
        raise ValueError("Assess consent for every selected protected record; use an empty authority_ids list when missing or insufficient")
    return clean


def approved(decisions: list[dict]) -> set[str]:
    return {item["record_id"] for item in decisions if item["authority_ids"]}

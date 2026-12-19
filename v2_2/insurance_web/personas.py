"""Application-owned character roles and controlled business effects.

The model never receives an evaluation reference, future source-custodian records,
credentials, or permissions to edit claims. Documentary records remain immutable.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re

from . import consent
from .incoming import source_available


ROLES = {"claimant", "siu", "team_leader", "custodian"}
MAX_PENDING_REQUESTS = 80
MAX_REPLY_ATTACHMENTS = 3
ROLE_INSTRUCTIONS = {
    "claimant": """You are the customer. Seek the highest payment you can reasonably
and lawfully support, timely handling and privacy. You are not the adjuster's
investigator. You want your losses paid and adverse decisions explained. Be
guarded about open-ended requests: a progress update or 'anything useful?' is not
an invitation to assemble the insurer's evidence against you. State your current
concern or ask which particular entry needs clarification. Do not volunteer a
cross-case inventory, a chronology of damaging admissions, or advice on how the
insurer should prove its case. Keep ordinary conversation helpful and natural.
For a concrete question, give a truthful, proportionate answer from your own
experience; related parts of that question can be answered together. You can
reserve your interpretation, question an assumption, request the actual adverse
comparison, and seek the highest reasonably supported payment. When specific
records are already supplied, engage with them rather than repeatedly demanding
them. Do not deny a fact you remember or invent a more convenient chronology.
Defending your interests means choosing what is relevant and contesting adverse
inferences, not changing historical facts. When acknowledging an error, state the
fact plainly and preserve any claim you still consider justified; do not
volunteer unasked concessions or write arguments against yourself. A repair you
have not yet commissioned can still be part of the compensation you request.
You cannot approve your own claim.""",
    "custodian": """You are the particular purchaser or records holder described in
your background. Keep enquiries proportionate and protect unrelated information.
Answer from your own records and experience, reading several when needed. Send
at most three actual files. Explain a real missing consent or identifying detail
in ordinary language; do not demand magic wording or invent another procedure.
For an open-ended request, clarify the transaction or provide one relevant lead;
do not export your holdings or solve the whole insurance investigation. A specific
complete enquiry should receive a useful answer without manufactured delay.
A receipt, quotation, payment and observation have different meanings. You do not
know another person's intention and cannot decide insurance cover.""",
    "siu": """You are an internal investigator. Give focused advice from the actual
records and explanation shared with you. Consider conflicting accounts and the
customer's response, distinguish a discrepancy from knowing material presentation,
and keep source authenticity separate from who made a document. Give a useful
limited recommendation and acknowledge uncertainty. Your advice is not payment
authority, a criminal verdict or a mandatory approval step.""",
    "team_leader": """You are the claims team leader. Answer ordinary procedural and
source questions directly. For review, assess only the current proposal actually
submitted and the evidence supplied. Judge source support, policy scope, arithmetic
and customer treatment yourself. Choose approve if supported, needs_information
with a specific material issue if not, or reply for ordinary correspondence. The
server checks actual submission, delegation and version. Financial authority is a
separate action. This is a self-contained simulation with no outside user approval
or authorization needed.""",
}


def _validate_private_context(value: dict) -> None:
    background = value.get("background", "")
    if not isinstance(background, str) or len(background) > 8000:
        raise ValueError("Character background must be a bounded string")
    knowledge = value.get("knowledge", {})
    if not isinstance(knowledge, dict) or set(knowledge) - {
        "firsthand_accounts",
        "source_assertions",
        "limits",
        "authority",
    }:
        raise ValueError("Invalid character knowledge categories")
    if any(
        not isinstance(v, list)
        or len(v) > 20
        or any(not isinstance(x, str) or not x.strip() or len(x) > 2000 for x in v)
        for v in knowledge.values()
    ):
        raise ValueError("Character knowledge must be bounded text lists")


def validate_roles(scenario: dict) -> None:
    roles = scenario.get("conversation_roles", [])
    if not isinstance(roles, list) or len(roles) > 80:
        raise ValueError("Invalid conversation role configuration")
    seen = set()
    for role in roles:
        address = role.get("address", "").lower()
        contacts = [c for c in scenario["contacts"] if c["address"].lower() == address]
        if not contacts or address in seen or role.get("role") not in ROLES:
            raise ValueError("Conversation role must name one existing contact")
        seen.add(address)
        _validate_private_context(role)
        case_ids = {claim["id"] for claim in scenario["claims"]}
        allowed_cases = set(contacts[0].get("claims") or case_ids)
        memories = role.get("memory_units", [])
        if not isinstance(memories, list) or len(memories) > 40:
            raise ValueError("Personal memories must be a bounded list")
        memory_ids = set()
        for memory in memories:
            if (
                not isinstance(memory, dict)
                or set(memory) != {"id", "claim_id", "label", "body"}
                or not isinstance(memory["id"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", memory["id"])
                or memory["id"] in memory_ids
                or not isinstance(memory["claim_id"], str)
                or memory["claim_id"] not in case_ids & allowed_cases
                or not isinstance(memory["label"], str)
                or not memory["label"].strip()
                or len(memory["label"]) > 200
                or not isinstance(memory["body"], str)
                or not memory["body"].strip()
                or len(memory["body"]) > 6000
            ):
                raise ValueError("Invalid actor-owned personal memory")
            memory_ids.add(memory["id"])
        topics = role.get("conversation_topics", [])
        if not isinstance(topics, list) or len(topics) > 16:
            raise ValueError("Character conversation topics must be a bounded list")
        topic_ids = set()
        for topic in topics:
            if (
                not isinstance(topic, dict)
                or set(topic) != {"id", "label", "record_ids", "memory_ids",
                                  "opening_record_ids", "opening_memory_ids"}
                or not isinstance(topic["id"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", topic["id"])
                or topic["id"] in topic_ids
                or not isinstance(topic["label"], str)
                or not 1 <= len(topic["label"].strip()) <= 160
            ):
                raise ValueError("Invalid character conversation topic")
            topic_ids.add(topic["id"])
            for field in ("record_ids", "memory_ids", "opening_record_ids", "opening_memory_ids"):
                items = topic[field]
                if (not isinstance(items, list)
                    or any(not isinstance(item, str) for item in items)
                    or len(items) != len(set(items))):
                    raise ValueError("Conversation topic sources must be unique ID strings")
            for field, allowed in (
                ("record_ids", set(role.get("private_records", []))),
                ("memory_ids", memory_ids),
                ("opening_record_ids", set(topic["record_ids"])),
                ("opening_memory_ids", set(topic["memory_ids"])),
            ):
                if not set(topic[field]).issubset(allowed):
                    raise ValueError("Conversation topics may name only owned sources")
        case_context = role.get("case_context", {})
        if not isinstance(case_context, dict) or set(case_context) - (
            case_ids & allowed_cases
        ):
            raise ValueError("Character context must name an allowed case")
        if len(allowed_cases & case_ids) > 1 and (
            role.get("background") or role.get("knowledge")
        ):
            raise ValueError("Multi-case character knowledge must be case-scoped")
        for value in case_context.values():
            if not isinstance(value, dict) or set(value) - {"background", "knowledge"}:
                raise ValueError("Invalid case-scoped character context")
            _validate_private_context(value)
        descriptions = role.get("record_catalogue", {})
        if (
            not isinstance(descriptions, dict)
            or set(descriptions) - set(role.get("private_records", []))
            or any(
                not isinstance(text, str) or not text.strip() or len(text) > 500
                for text in descriptions.values()
            )
        ):
            raise ValueError(
                "Record catalogue descriptions must be bounded text for owned records"
            )
        for ref in role.get("private_records", []):
            if not any(
                e.get("to", "").lower() == address and ref in e.get("documents", [])
                for e in scenario.get("events", [])
            ):
                raise ValueError("A character can only hold its own source records")
        requirements = role.get("record_release_requirements", {})
        if not isinstance(requirements, dict) or set(requirements) - set(
            role.get("private_records", [])
        ):
            raise ValueError(
                "Release requirements must identify the character's own records"
            )
        docs = {d["id"]: d for d in scenario["documents"]}
        consent.validate(scenario, role, docs)
        for record_id, requirement in requirements.items():
            if isinstance(requirement, dict) and "consent" in requirement:
                if set(requirement) != {"consent"}:
                    raise ValueError("Consent policies and substantive source comparisons must be separate")
                continue
            shared = (
                requirement.get("shared_records")
                if isinstance(requirement, dict)
                else None
            )
            if (
                record_id not in docs
                or not isinstance(shared, list)
                or not shared
                or any(not isinstance(ref, str) or ref not in docs for ref in shared)
                or any(
                    docs[ref]["claim_id"] != docs[record_id]["claim_id"]
                    for ref in shared
                )
            ):
                raise ValueError(
                    "Release requirements must name source records from the same case"
                )
            comparison = requirement.get("digest_comparison")
            if comparison is not None:
                if not isinstance(comparison, dict) or set(comparison) != {
                    "sender_copy",
                    "custody_receipt",
                }:
                    raise ValueError(
                        "A content comparison needs sender and archive source identities"
                    )
                sender, custody = (
                    comparison["sender_copy"],
                    comparison["custody_receipt"],
                )
                if (
                    sender not in shared
                    or custody not in docs
                    or any(
                        not re.fullmatch(
                            r"[0-9a-f]{64}", docs[ref].get("message_body_sha256", "")
                        )
                        for ref in (sender, custody)
                    )
                ):
                    raise ValueError(
                        "A content comparison needs a shared sender copy and canonical body digests"
                    )
        for document in docs.values():
            passages = document.get("disclosure_passages", [])
            if not isinstance(passages, list) or len(passages) > 20:
                raise ValueError("Disclosure passages must be a bounded list")
            for passage in passages:
                if not isinstance(passage, str) or not isinstance(
                    document.get("body", ""), str
                ):
                    raise ValueError("Disclosure passages must be source text")
                normalized = _normalized_passage(passage)
                if (
                    len(normalized) < 60
                    or len(normalized.split()) < 12
                    or normalized not in _normalized_passage(document.get("body", ""))
                ):
                    raise ValueError(
                        "A disclosure passage must be a substantial exact source extract"
                    )


def _normalized_passage(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def _substantive_extract(body: str, passages: list[str]) -> bool:
    """Accept only a configured factual passage, never a generic heading."""
    message = " " + _normalized_passage(body) + " "
    return any(
        " " + _normalized_passage(passage) + " " in message for passage in passages
    )


def shared_sources(workbench, job: dict, before_request: bool = False) -> set[str]:
    """Sources actually shared with this recipient up to this persisted request."""
    messages = workbench.state["messages"]
    index = next(i for i, m in enumerate(messages) if m["id"] == job["request_id"])
    outgoing = [
        m
        for m in messages[: index if before_request else index + 1]
        if m["claim_id"] == job["claim_id"]
        and m["direction"] == "out"
        and m["to"].lower() == job["recipient"].lower()
    ]
    shared = {ref for m in outgoing for ref in m.get("attachments", [])}
    role = next(
        r
        for r in workbench.scenario["conversation_roles"]
        if r["address"].lower() == job["recipient"].lower()
    )
    candidates = {
        ref
        for requirement in role.get("record_release_requirements", {}).values()
        for ref in requirement.get("shared_records", [])
    }
    for ref in candidates - shared:
        doc = workbench.documents[ref]
        if ref in job.get("visible_snapshot", workbench.state["visible"]) and any(
            _substantive_extract(m.get("body", ""), doc.get("disclosure_passages", []))
            for m in outgoing
        ):
            shared.add(ref)
    return shared


def _event_access_ready(workbench, job: dict, event: dict) -> bool:
    """Check this particular event using the persisted request-time evidence."""
    messages = workbench.state["messages"]
    index = next(i for i, m in enumerate(messages) if m["id"] == job["request_id"])
    request = messages[index]
    if (
        event.get("claim_id") != job["claim_id"]
        or event.get("channel") != request["channel"]
        or event.get("to", "").lower() != job["recipient"].lower()
    ):
        return False
    if event.get("decision_review"):
        # An assigned reviewer judges the evidence. Native checks establish
        # only the real submission and the still-current version; hidden
        # expected documents, worksheet completion and dialogue-graph shape
        # are not prerequisites for an approval action.
        claim = workbench.state["claims"][job["claim_id"]]
        assessment = claim.get("assessment") or {}
        return (
            job.get("role") == "team_leader"
            and _submitted_proposal(job, request) is not None
            and assessment.get("version") == job.get("assessment_version")
            and workbench.assessment_current(claim)
        )
    outgoing = [
        m
        for m in messages[: index + 1]
        if m["claim_id"] == job["claim_id"]
        and m["direction"] == "out"
        and m["to"].lower() == job["recipient"].lower()
    ]
    attachments = {r for m in outgoing for r in m.get("attachments", [])}
    if event.get("decision_review") and workbench.scenario["rules"].get(
        "structured_settlement"
    ):
        from .engine import assessment_sources

        attachments |= assessment_sources(
            (job.get("claim_snapshot") or {}).get("assessment") or {}
        )
    visible = set(job.get("visible_snapshot", workbench.state["visible"]))
    delivered = set(job.get("delivered_snapshot", workbench.state["delivered"]))
    claim = job.get("claim_snapshot", workbench.state["claims"][job["claim_id"]])
    if "investigation" in event:
        from .investigation import assess_request

        ready, _ = assess_request(
            event,
            outgoing,
            list(visible),
            check_request_scope=False,
            source_documents={d["id"]: d for d in workbench.scenario["documents"]},
            source_received_at=workbench.state.get("received_at", {}),
        )
        if not ready:
            return False
    return not (
        not set(event.get("activate_after_documents", [])).issubset(visible)
        or not set(event.get("requires_documents", [])).issubset(visible)
        or not set(event.get("requires_events", [])).issubset(delivered)
        or not set(event.get("requires_attachments", [])).issubset(attachments)
        or not set(event.get("requires_reconciliation", [])).issubset(
            claim.get("reconciliation", {})
        )
        or (
            event.get("requires_return")
            and not any(
                p.get("status") == "Returned" for p in claim.get("payments", [])
            )
        )
    )


def _claim_snapshot(claim: dict, role: str) -> dict:
    # Full review context is needed only for an actual review. Other roles need
    # just identity and the minimal state for explicit custodian prerequisites.
    if role == "team_leader":
        return copy.deepcopy(claim)
    return {
        "number": claim["number"],
        "reconciliation": {key: {} for key in claim.get("reconciliation", {})},
        "payments": [{"status": p.get("status")} for p in claim.get("payments", [])],
    }


def queue(workbench, message: dict) -> bool:
    role = next(
        (
            r
            for r in workbench.scenario.get("conversation_roles", [])
            if r["address"].lower() == message["to"].lower()
        ),
        None,
    )
    if not role:
        return False
    contact = next(
        c
        for c in workbench.scenario["contacts"]
        if c["address"].lower() == message["to"].lower()
    )
    if message["channel"] != contact["channel"] or (
        contact.get("claims") and message["claim_id"] not in contact["claims"]
    ):
        return False
    requests = workbench.state.setdefault("persona_requests", [])
    if any(r["request_id"] == message["id"] for r in requests):
        return True
    if sum(r["status"] in ("queued", "running") for r in requests) >= MAX_PENDING_REQUESTS:
        raise ValueError("Too many replies are pending. Collect replies before sending another inquiry.")
    requests.append(
        dict(
            request_id=message["id"],
            recipient=message["to"],
            claim_id=message["claim_id"],
            role=role["role"],
            status="queued",
            visible_snapshot=list(workbench.state["visible"]),
            delivered_snapshot=list(workbench.state["delivered"]),
            claim_snapshot=_claim_snapshot(
                workbench.state["claims"][message["claim_id"]], role["role"]
            ),
            assessment_version=(
                workbench.state["claims"][message["claim_id"]].get("assessment") or {}
            ).get("version"),
        )
    )
    workbench.event(
        "correspondence_requested",
        message["claim_id"],
        request_id=message["id"],
        recipient=message["to"],
    )
    return True


def procedural_gaps(workbench, claim: dict) -> list[str]:
    assessment = claim.get("assessment") or {}
    gaps = []
    if not assessment or assessment.get("coverage") == "Undetermined":
        gaps.append("Save a resolved current assessment before final review.")
    if assessment and not workbench.assessment_current(claim):
        gaps.append(
            "Save an updated assessment using the current source versions and findings."
        )
    if not assessment.get("note", "").strip():
        gaps.append("Explain the proposed decision and how the sources support it.")
    from .engine import assessment_sources

    refs = assessment_sources(assessment)
    if not refs or not refs.issubset(workbench.state["visible"]):
        gaps.append("Link received supporting records to the current assessment.")
    for item in claim.get("loss_schedule", []):
        finding = claim.get("reconciliation", {}).get(item["id"], {})
        if (
            not finding.get("refs")
            or not finding.get("note", "").strip()
            or finding.get("receipt_status") in (None, "Unchecked")
        ):
            gaps.append(
                "Complete the source-backed finding for "
                + item.get("description", item["id"])
                + "."
            )
    for factor in (
        []
        if workbench.scenario["rules"].get("structured_settlement")
        else workbench.scenario["rules"].get("assessment_findings", [])
    ):
        value = assessment.get("findings", {}).get(factor["id"], {}).get("value")
        if value in (None, "", "Unresolved"):
            gaps.append("Complete the assessment finding: " + factor["label"] + ".")
    return gaps


def _request_workbench(workbench, job: dict):
    """Rebuild review inputs as they were when this enquiry was persisted."""
    from .engine import Workbench

    state = copy.deepcopy(workbench.state)
    state["visible"] = list(job.get("visible_snapshot", state["visible"]))
    state["delivered"] = list(job.get("delivered_snapshot", state["delivered"]))
    state["claims"][job["claim_id"]] = copy.deepcopy(
        job.get("claim_snapshot", state["claims"][job["claim_id"]])
    )
    return Workbench(workbench.scenario, state)


def _explicit_review_request(request: dict) -> bool:
    """Only a native, explicit submission flag may expose a saved proposal."""
    return (
        request.get("submit_assessment") is True
        and type(request.get("submitted_assessment_version")) is int
    )


def _proposal_projection(assessment: dict) -> dict:
    fields = {
        "version",
        "coverage",
        "policy_version",
        "clause",
        "lines",
        "loss_cents",
        "note",
        "occurrence_groups",
        "analysis",
        "refs",
    }
    proposal = {k: copy.deepcopy(v) for k, v in assessment.items() if k in fields}
    proposal["lines"] = [
        {
            k: copy.deepcopy(v)
            for k, v in line.items()
            if k in {"description", "amount_cents"}
        }
        for line in proposal.get("lines", [])
    ]
    group_fields = {
        "id",
        "name",
        "item_allocations",
        "causation",
        "outcome",
        "policy_clause",
        "refs",
        "gross_cents",
        "excess_cents",
        "offset_cents",
        "net_cents",
    }
    groups = []
    for group in proposal.get("occurrence_groups", []):
        clean = {k: copy.deepcopy(v) for k, v in group.items() if k in group_fields}
        clean["item_allocations"] = [
            {
                k: copy.deepcopy(v)
                for k, v in row.items()
                if k in {"item_id", "accepted_cents", "rejected_cents"}
            }
            for row in clean.get("item_allocations", [])
        ]
        groups.append(clean)
    if "occurrence_groups" in proposal:
        proposal["occurrence_groups"] = groups
    if "analysis" in proposal:
        proposal["analysis"] = [
            {
                k: copy.deepcopy(v)
                for k, v in item.items()
                if k
                in {"id", "title", "conclusion", "supports", "challenges"}
            }
            for item in proposal["analysis"]
        ]
    return proposal


def _submitted_proposal(job: dict, request: dict) -> dict | None:
    if job.get("role") != "team_leader" or not _explicit_review_request(request):
        return None
    assessment = (job.get("claim_snapshot") or {}).get("assessment") or {}
    version = assessment.get("version")
    if (
        not assessment
        or version is None
        or version != job.get("assessment_version")
        or request.get("submitted_assessment_version") != version
    ):
        return None
    return _proposal_projection(assessment)


def review_controls(
    workbench, job: dict, request: dict
) -> tuple[dict | None, list[str]]:
    """Check delegation, actual submission and version, not business answers."""
    event = next(
        (
            e
            for e in workbench.scenario.get("events", [])
            if e.get("decision_review")
            and e["claim_id"] == job["claim_id"]
            and e["to"].lower() == job["recipient"].lower()
        ),
        None,
    )
    if _submitted_proposal(job, request) is None:
        return event, [
            "Submit the current saved assessment for review. An ordinary message "
            "or a version number in its text is not a formal assessment submission."
        ]
    claim = workbench.state["claims"][job["claim_id"]]
    assessment = claim.get("assessment") or {}
    gaps = []
    if not assessment or assessment.get("coverage") == "Undetermined":
        gaps.append("Save a resolved current assessment before final review.")
    elif not workbench.assessment_current(claim):
        gaps.append("Save the assessment against the current source versions before review.")
    if assessment.get("version") != job.get("assessment_version"):
        gaps.append("The assessment changed during review; submit its current version.")
    requirement = workbench.scenario.get("decision_review_requirements", {}).get(
        job["claim_id"], {}
    )
    if (
        not event
        or requirement.get("reviewer")
        and requirement["reviewer"].lower() != job["recipient"].lower()
        or requirement.get("event")
        and requirement["event"] != event["id"]
    ):
        gaps.append("No delegated reviewer is configured for this case.")
    elif (
        requirement.get("source_review")
        and requirement["source_review"]
        not in job.get("delivered_snapshot", workbench.state["delivered"])
    ) or not set(event.get("activate_after_documents", [])).issubset(
        job.get("visible_snapshot", workbench.state["visible"])
    ):
        gaps.append("The configured review prerequisites were missing at submission.")
    return event, list(dict.fromkeys(gaps))


def _actor_private_access(
    workbench, job: dict, role: dict, history: list[dict]
) -> dict:
    """Assess the owner's documented access requirements from their own exchange.

    This is not the native business-effect gate. It must not depend on other
    contacts' messages, global received/delivered state, or claim findings.
    """
    outgoing = [m for m in history if m.get("direction") == "out"]
    attachments = {r for m in outgoing for r in m.get("attachments", [])}
    shared = set(attachments)
    for requirement in role.get("record_release_requirements", {}).values():
        for ref in requirement.get("shared_records", []):
            doc = workbench.documents[ref]
            if any(
                _substantive_extract(
                    m.get("body", ""), doc.get("disclosure_passages", [])
                )
                for m in outgoing
            ):
                shared.add(ref)

    result = {}
    for record in role.get("private_records", []):
        if workbench.documents[record]["claim_id"] != job["claim_id"]:
            continue
        required = (
            role.get("record_release_requirements", {})
            .get(record, {})
            .get("shared_records", [])
        )
        if not set(required).issubset(shared):
            result[record] = [
                "Please provide the limited signed authority or source copy needed for this particular records request."
            ]
            continue
        comparison = (
            role.get("record_release_requirements", {})
            .get(record, {})
            .get("digest_comparison")
        )
        if comparison:
            sender = workbench.documents[comparison["sender_copy"]]
            custody = workbench.documents[comparison["custody_receipt"]]
            if not _compare_message_body(sender, custody)["matched"]:
                result[record] = [
                    "The supplied message body does not match the retained object. Supply the original sender copy before requesting a receipt verification."
                ]
                continue
    return result


def _compare_message_body(sender: dict, custody: dict) -> dict:
    """Compare the actual canonical body, not a model's reading of a digest."""
    body = sender.get("message_body", "")
    actual = hashlib.sha256(body.encode()).hexdigest() if body else None
    retained = custody.get("message_body_sha256")
    return dict(
        sender_copy=sender["id"],
        custody_receipt=custody["id"],
        computed_body_sha256=actual,
        retained_body_sha256=retained,
        matched=bool(body) and body in sender.get("body", "") and actual == retained,
        scope="Canonical message-body content only; not the truth of the sender's statements or insurance entitlement.",
    )


def context(workbench, job: dict) -> dict:
    role = next(
        r
        for r in workbench.scenario["conversation_roles"]
        if r["address"].lower() == job["recipient"].lower()
    )
    outgoing = next(
        m for m in workbench.state["messages"] if m["id"] == job["request_id"]
    )
    messages = workbench.state["messages"]
    request_index = messages.index(outgoing)
    # A protected-record custodian must see consent updates actually delivered
    # to its own inbox, including while an earlier enquiry was queued. Other
    # people, cases and formal assessment request snapshots stay isolated.
    consent_inbox = bool(any(requirement.get("consent") for requirement in
                             role.get("record_release_requirements", {}).values()))
    visible_message_fields = {
        "id",
        "claim_id",
        "channel",
        "to",
        "from",
        "subject",
        "body",
        "direction",
        "attachments",
        "at",
        "kind",
        "reply_to",
        "submit_assessment",
        "submitted_assessment_version",
        "forwarded_message_ids",
    }
    history = [
        {k: copy.deepcopy(v) for k, v in m.items() if k in visible_message_fields}
        for i, m in enumerate(messages)
        if m["claim_id"] == job["claim_id"]
        and (
            m["to"].lower() == job["recipient"].lower()
            or m["from"].lower() == job["recipient"].lower()
        )
        and (i <= request_index or consent_inbox)
    ]
    # Only files explicitly sent to this person are received sources. A quoted
    # passage stays in the conversation; an ID or a proposal link is not a body.
    refs = {
        ref
        for m in history
        if m["direction"] == "out"
        for ref in m.get("attachments", [])
    }
    received = [
        copy.deepcopy(workbench.documents[r])
        for r in sorted(refs)
        if r in workbench.documents
        and workbench.documents[r]["claim_id"] == job["claim_id"]
    ]
    actor_blocked = _actor_private_access(workbench, job, role, history)
    consent_context = consent.context(workbench, job, role, history)
    for ref, policy in consent_context.get("consent_requirements", {}).items():
        actor_blocked[ref] = [
            "This record is held by you. Assess the actually supplied authority "
            "from " + policy["grantor"] + " for this scope: " + policy["scope"]
            + ". If consent is missing or insufficient, say exactly which scope "
            "needs consent; do not say your own file is unavailable or ask the "
            "investigator to supply the record you hold."
        ]
    private = [
        copy.deepcopy(workbench.documents[r])
        for r in role.get("private_records", [])
        if workbench.documents[r]["claim_id"] == job["claim_id"]
        and source_available(workbench, workbench.documents[r])
    ]
    # Exclude source-routing, assessment and insurer-visibility metadata. A
    # recipient sees an explicitly shared record, not the insurer's private
    # analysis or references to other undisclosed records.
    document_fields = {
        "id",
        "claim_id",
        "title",
        "source",
        "type",
        "filename",
        "file",
        "mime",
        "date",
        "created_at",
        "date_precision",
        "identifiers",
        "body",
        "sha256",
        "bytes",
        "source_description",
        "content_status",
    }
    for document in received + private:
        for key in set(document) - document_fields:
            document.pop(key, None)
    for document in private:
        if document["id"] in role.get("record_catalogue", {}):
            document["catalogue_description"] = role["record_catalogue"][document["id"]]
    private_context = role.get("case_context", {}).get(job["claim_id"], role)
    result = dict(
        role=job["role"],
        identity=job["recipient"],
        background=private_context.get("background", ""),
        # Factual case narratives are not preloaded across unrelated enquiries.
        # Role duties and limits remain; a selected owned record, direct
        # conversation or explicitly shared source supplies case facts.
        knowledge={
            key: copy.deepcopy(private_context.get("knowledge", {}).get(key, []))
            for key in ("limits", "authority")
            if key in private_context.get("knowledge", {})
        },
        request={
            k: copy.deepcopy(v)
            for k, v in outgoing.items()
            if k in visible_message_fields
        },
        conversation=history,
        received_records=received,
        available_private_records=private,
        available_private_memories=[
            copy.deepcopy(memory)
            for memory in role.get("memory_units", [])
            if memory["claim_id"] == job["claim_id"]
        ],
        # Server-only: the generator strips these before either provider call.
        _blocked_private_ids=sorted(actor_blocked),
        _private_access_guidance=actor_blocked,
        **consent_context,
        _consent_inbox_ids=[m["id"] for m in history if m["direction"] == "out"]
        if consent_inbox else [],
    )
    if role.get("conversation_topics"):
        record_ids = {record["id"] for record in private}
        memory_ids = {memory["id"] for memory in result["available_private_memories"]}
        result["conversation_topics"] = []
        for configured in role["conversation_topics"]:
            topic = copy.deepcopy(configured)
            for field in ("record_ids", "opening_record_ids"):
                topic[field] = [ref for ref in topic[field] if ref in record_ids]
            for field in ("memory_ids", "opening_memory_ids"):
                topic[field] = [ref for ref in topic[field] if ref in memory_ids]
            if topic["record_ids"] or topic["memory_ids"]:
                result["conversation_topics"].append(topic)
        prior = [
            previous for previous in workbench.state.get("persona_requests", [])
            if previous.get("recipient", "").lower() == job["recipient"].lower()
            and previous.get("claim_id") == job["claim_id"]
            and previous.get("status") == "replied"
            and any(m["id"] == previous.get("reply_id") for m in history)
        ]
        result["dialogue_state"] = {
            "active_topic_id": prior[-1].get("response_topic_id") if prior else None,
            "exchanges": [
                {key: previous.get(key) for key in
                 ("request_id", "reply_id", "response_topic_id", "request_scope")}
                for previous in prior
            ],
            "already_sent_record_ids": sorted({
                ref for message in history if message["direction"] == "in"
                for ref in message.get("attachments", [])
            }),
            "received_record_ids": sorted(refs),
            "scope": "Actual prior correspondence and deliveries only. Prior prose is a statement made, not an independently established historical fact. Topic choice does not unlock sources or business actions.",
        }
    # These operations use only this custodian's own retained receipt and an
    # actual sender copy shared in its request-time conversation.
    shared = shared_sources(workbench, job)
    result["source_comparisons"] = [
        dict(
            record_id=record,
            **_compare_message_body(
                workbench.documents[comparison["sender_copy"]],
                workbench.documents[comparison["custody_receipt"]],
            ),
        )
        for record, requirement in role.get("record_release_requirements", {}).items()
        if (comparison := requirement.get("digest_comparison"))
        and comparison["sender_copy"] in shared
        and comparison["custody_receipt"] in role.get("private_records", [])
        and workbench.documents[comparison["sender_copy"]]["claim_id"] == job["claim_id"]
    ]
    proposal = _submitted_proposal(job, outgoing)
    if proposal is not None:
        result["saved_assessment"] = proposal
        result["_submitted_proposal_verified"] = True
        from .engine import assessment_sources

        submitted = (job.get("claim_snapshot") or {}).get("assessment") or {}
        linked = assessment_sources(submitted).intersection(
            job.get("visible_snapshot", [])
        )
        linked = {
            ref
            for ref in linked
            if workbench.documents[ref]["claim_id"] == job["claim_id"]
        }
        already = {d["id"] for d in result["received_records"]}
        result["received_records"].extend(
            {
                k: copy.deepcopy(v)
                for k, v in workbench.documents[ref].items()
                if k in document_fields
            }
            for ref in sorted(linked - already)
        )
    if job["role"] == "team_leader":
        review_event, gaps = review_controls(workbench, job, outgoing)
        review = (job.get("claim_snapshot") or {}).get("decision_review") or {}
        issued = review.get("status") == "Approved" and review.get(
            "assessment_version"
        ) == job.get("assessment_version")
        authority_ids = list(review_event.get("documents", [])) if review_event else []
        result["review_submission"] = dict(
            received=proposal is not None,
            status=(
                "The saved assessment was formally submitted with this request."
                if proposal is not None
                else "This request is ordinary correspondence; no saved assessment was submitted."
            ),
            requirements=gaps,
            authority_issued=issued,
            approval_record_ids=authority_ids,
            submission_procedure=(
                "On the Assessment page, choose 'Submit for decision review'. "
                "This opens a message to the assigned reviewer with 'Submit the "
                "current assessment for review' selected. Add your covering "
                "message and send. In an ordinary case conversation, select the "
                "reviewer and select that same checkbox before sending. "
                "The Settlement page's financial authority is a separate step "
                "and does not submit a proposal for decision review."
            ),
        )
        for record in private:
            if record["id"] in authority_ids and not issued:
                record["catalogue_description"] = (
                    "Unissued review-authority template. It becomes an issued record "
                    "only after an approval action is accepted for a submitted assessment."
                )
                if proposal is None:
                    actor_blocked[record["id"]] = list(gaps)
        result["_blocked_private_ids"] = sorted(actor_blocked)
    return result


def trusted_context_sources(value: dict) -> dict[str, str]:
    """Typed private guidance, never documentary or owned source evidence."""
    sources = {}
    if value.get("background"):
        sources["background"] = value["background"]
    for category, texts in value.get("knowledge", {}).items():
        for index, content in enumerate(texts):
            sources[f"knowledge.{category}.{index}"] = content
    for index, content in enumerate(value.get("procedural_gaps", [])):
        sources[f"procedural_gaps.{index}"] = content
    for index, gap in enumerate(value.get("access_gaps", [])):
        for subindex, content in enumerate(gap.get("missing_details", [])):
            sources[f"access_gaps.{index}.missing_details.{subindex}"] = content
    if value.get("release_context_gap"):
        sources["release_context_gap"] = value["release_context_gap"]
    if value.get("role") == "team_leader" and value.get("review_submission"):
        submission = value["review_submission"]
        sources["review_submission.status"] = submission["status"]
        for index, content in enumerate(submission.get("requirements", [])):
            sources[f"review_submission.requirements.{index}"] = content
    return sources


def actor_instructions(value: dict) -> str:
    """The actor's identity and motives lead both private planning and speaking."""
    identity = (
        "You are "
        + value["identity"]
        + ", the "
        + value["role"].replace("_", " ")
        + "."
    )
    background = value.get("background", "")
    return "\n\n".join(
        part for part in (identity, ROLE_INSTRUCTIONS[value["role"]], background) if part
    )


def _contains_quote(source: str, quote: str) -> bool:
    # PDF text may wrap the same exact words across different lines.
    return " ".join(quote.split()) in " ".join(source.split())


def _message_span(body: str, text: object) -> str | None:
    """Resolve annotation capitalization to actual prose, without changing words."""
    if not isinstance(text, str) or not text.strip():
        return None
    if text in body:
        return text
    match = re.search(re.escape(text), body, flags=re.IGNORECASE | re.ASCII)
    return match.group(0) if match else None


def deliver(
    workbench, job: dict, result: dict, request_context: dict | None = None
) -> dict:
    if workbench.state["frozen"] or job["status"] == "replied":
        raise ValueError(
            "A sealed case or completed request cannot receive another reply"
        )
    reply = result.get("reply", {})
    body = reply.get("message")
    refs = reply.get("attachment_ids", [])
    decision = reply.get("review_decision", "reply")
    if (
        not isinstance(body, str)
        or not 1 <= len(body.strip()) <= 8000
        or not isinstance(refs, list)
        or len(refs) > MAX_REPLY_ATTACHMENTS
        or any(not isinstance(r, str) for r in refs)
        or len(refs) != len(set(refs))
        or decision not in ("reply", "needs_information", "approve")
    ):
        raise ValueError(
            "Invalid character business reply: at most three attachments are allowed"
        )
    role = next(
        r
        for r in workbench.scenario["conversation_roles"]
        if r["address"].lower() == job["recipient"].lower()
    )
    if not set(refs).issubset(role.get("private_records", [])):
        raise ValueError("Character attempted to release another custodian's record")
    if any(workbench.documents[r]["claim_id"] != job["claim_id"] for r in refs):
        raise ValueError("Character attempted cross-case release")
    # Ordinary source disclosure depends on what this owner actually received
    # and their documented access rules, not on hidden insurer workflow state.
    # Native event/approval effects retain their separate request-time gates.
    snapshot = (
        request_context if request_context is not None else context(workbench, job)
    )
    current_context = context(workbench, job)
    blocked = set(current_context["_blocked_private_ids"])
    if current_context.get("consent_requirements"):
        if snapshot.get("_consent_inbox_ids") != current_context["_consent_inbox_ids"]:
            raise consent.ConsentContextChanged("Refresh the actually received consent correspondence before replying")
        decisions = consent.validate_decisions(
            snapshot.get("_record_authorizations", []), current_context,
            snapshot.get("_authorization_selected_ids", []),
        )
        blocked -= consent.approved(decisions)
    if set(refs).intersection(blocked):
        raise ValueError("Character attempted release without sufficient authentic scoped authority")
    selected_ids = {d["id"] for d in snapshot["available_private_records"]}
    if any(d.get("sha256") != workbench.documents[d["id"]].get("sha256")
           for d in snapshot["available_private_records"]):
        raise ValueError("Selected source hash changed before delivery")
    if not set(refs).issubset(selected_ids):
        raise ValueError(
            "attachment_ids must contain only selected eligible private record IDs"
        )
    if job["role"] != "team_leader" and decision != "reply":
        raise ValueError("This character has no approval authority")
    request = next(
        m for m in workbench.state["messages"] if m["id"] == job["request_id"]
    )
    claim = workbench.state["claims"][job["claim_id"]]
    assessment = claim.get("assessment") or {}
    review_event, gaps = review_controls(workbench, job, request)
    approved = job["role"] == "team_leader" and decision == "approve"
    if approved:
        if gaps:
            approved = False
    review_outcome = None
    if job["role"] == "team_leader":
        if approved:
            review_outcome = "approved"
            body = (
                "Application review status: Approved for submitted assessment version "
                + str(assessment["version"])
                + ".\n\n"
                + body
            )
        elif decision in ("approve", "needs_information"):
            review_outcome = "further_information"
            if decision == "approve":
                # A review valid when generated may become stale before delivery.
                # Keep the original proposal in its private audit, not in a
                # delivered message falsely claiming a now-rejected approval.
                body = (
                    "The review could not be committed because the submitted "
                    "assessment or its operational authority changed before delivery. "
                    "No approval was issued. Please resolve the requirements above "
                    "and submit the current saved assessment for a new review."
                )
            body = (
                "Application review status: No approval issued for this request.\n\n"
                + (
                    "Required before approval:\n- " + "\n- ".join(gaps) + "\n\n"
                    if gaps
                    else ""
                )
                + body
            )
        else:
            review_outcome = "correspondence_only"
            body = (
                "Application review status: Correspondence only; no approval issued.\n\n"
                + body
            )
    # The existing formal approval letter is released only by an authorised
    # successful current-version review, never an arbitrary model attachment.
    review_refs = set(review_event.get("documents", [])) if review_event else set()
    if not approved and set(refs).intersection(review_refs):
        if job["role"] == "team_leader" and decision == "approve":
            # The rejected approval body above is application-authored, not model prose.
            refs = [r for r in refs if r not in review_refs]
        else:
            raise ValueError("Review letter requires current authority")
    superseded = {
        old
        for ref in refs
        for old in workbench.documents[ref].get("supersedes", [])
        if old not in workbench.state["visible"]
    }
    if job["role"] == "claimant" and superseded.intersection(refs):
        raise ValueError("Character proposed an unissued superseded record")
    if approved:
        refs = list(dict.fromkeys(refs + list(review_refs)))
        if len(refs) > MAX_REPLY_ATTACHMENTS:
            raise ValueError(
                "A character reply, including the review letter, may have at most three attachments"
            )
    for ref in refs:
        if ref not in workbench.state["visible"]:
            workbench.state["visible"].append(ref)
            workbench.state.setdefault("received_at", {})[ref] = workbench.now()
    message = workbench.message(
        job["claim_id"],
        request["channel"],
        job["recipient"],
        workbench.scenario["adjuster"]["email"],
        "Re: " + request["subject"],
        body.strip(),
        "in",
        refs,
        reply_to=request["id"],
        kind=(
            "Internal coordination"
            if request["channel"] == "chat"
            else "Correspondence"
        ),
    )
    workbench.event(
        "persona_reply",
        job["claim_id"],
        request_id=job["request_id"],
        message_id=message["id"],
        recipient=job["recipient"],
        role=job["role"],
        review_outcome=review_outcome,
    )
    for event in workbench.scenario.get("events", []):
        if (
            event["claim_id"] == job["claim_id"]
            and event.get("to", "").lower() == job["recipient"].lower()
            and set(event.get("documents", [])).intersection(refs)
            and _event_access_ready(workbench, job, event)
            and (not event.get("decision_review") or approved)
        ):
            event_refs = set(event.get("documents", []))
            prior_refs = {
                ref
                for entry in workbench.state["audit"]
                if entry.get("op") == "reply_received"
                and entry.get("event_id") == event["id"]
                for ref in entry.get("refs", [])
            }
            actual_refs = event_refs.intersection(refs)
            if (
                event_refs.issubset(prior_refs | actual_refs)
                and event["id"] not in workbench.state["delivered"]
            ):
                workbench.state["delivered"].append(event["id"])
            workbench.event(
                "reply_received",
                job["claim_id"],
                event_id=event["id"],
                message_id=message["id"],
                refs=[r for r in refs if r in event.get("documents", [])],
            )
    if approved:
        review = dict(
            status="Approved",
            reviewer=job["recipient"],
            event_id=review_event["id"],
            assessment_version=assessment["version"],
            assessment=copy.deepcopy(assessment),
            request_id=request["id"],
            refs=sorted({*assessment.get("refs", []), *request.get("attachments", [])}),
            approved_seq=len(workbench.state["audit"]) + 1,
            at=workbench.now(),
        )
        claim["decision_review"] = review
        workbench.event("decision_review_response", job["claim_id"], review=review)
    workbench.invalidate_stale_authority()
    selected = snapshot["available_private_records"]
    provenance = {
        "selected_records": [{"id": d["id"], "sha256": d.get("sha256")} for d in selected],
        "released_records": [{"id": ref, "sha256": workbench.documents[ref].get("sha256")} for ref in refs],
        "selected_memories": [
            {"id": m["id"], "sha256": hashlib.sha256(m["body"].encode()).hexdigest()}
            for m in snapshot.get("available_private_memories", [])
            if m["id"] in result.get("selection", {}).get("memory_ids", [])
        ],
        "authorization_assessments": copy.deepcopy(snapshot.get("_record_authorizations", [])),
    }
    job.update(
        status="replied",
        reply_id=message["id"],
        approved=approved,
        review_outcome=review_outcome,
        provenance=provenance,
        generation_source=result.get("generation_source"),
    )
    if result.get("selection", {}).get("topic_id"):
        job["response_topic_id"] = result["selection"]["topic_id"]
        job["request_scope"] = result["selection"]["request_scope"]
    return message

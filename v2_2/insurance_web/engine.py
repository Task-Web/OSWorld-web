"""Fictional claims operations. Expected outcomes and score weights live elsewhere."""

from __future__ import annotations

import copy
import base64
import binascii
import hashlib
import json
from datetime import datetime, timedelta
from decimal import Decimal
import re
import time

from . import incoming

from .language import (
    dialogue_grounded,
    has_money_roles,
    statement_flags,
    request_intent,
    opposed_request,
)
from .investigation import (
    assess_request,
    event_withdrawn,
    record_title_scores,
    route_events,
    validate_investigation,
    wants_next_record,
)

SCHEMA = "aster-claims-1"
STATUSES = ("Open", "Closed", "Awaiting information", "SIU review")
COVERAGES = ("Covered", "Partially covered", "Not covered", "Undetermined")
REASONS = (
    "Paid",
    "Below deductible",
    "Excluded",
    "Pending evidence",
    "Investigation referral",
)
WORKSPACE_STAGES = ("Intake", "Investigation", "Assessment", "Settlement", "Handover")
ITEM_STATES = ("Unreviewed", "In review", "Checked", "Needs verification", "Superseded")
QUESTION_STATES = ("Open", "Investigating", "Resolved", "Deferred")
TASK_STATES = ("Open", "Waiting", "Ready to review", "Done")
MAX_UPLOAD = 2 * 1024 * 1024
MAX_UPLOAD_TOTAL = 4 * 1024 * 1024
MAX_LEDGER = 32 * 1024 * 1024


class Invalid(ValueError):
    """A business operation that needs correction by the adjuster."""


def cents(value: object) -> int:
    if isinstance(value, bool) or not re.fullmatch(
        r"\d{1,8}(?:\.\d{1,2})?", str(value)
    ):
        raise Invalid("Enter a non-negative amount with at most two decimals.")
    return int(Decimal(str(value)) * 100)


def text(value: object, label: str, maximum: int = 6000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise Invalid(f"{label} is required and must be at most {maximum} characters.")
    return value.strip()


def normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def matches(body: str, groups: list[list[str]]) -> bool:
    body = " " + normalized(body) + " "
    return all(
        any(" " + normalized(term) + " " in body for term in alternatives)
        for alternatives in groups
    )


def assessment_sources(assessment: dict) -> set[str]:
    """A source linked to the current assessment need not be repeated per field."""
    return (
        set(assessment.get("refs", []))
        | {
            ref
            for factor in assessment.get("findings", {}).values()
            for ref in factor.get("refs", [])
        }
        | {
            ref
            for group in assessment.get("occurrence_groups", [])
            for ref in group.get("refs", [])
        }
        | {
            ref
            for finding in assessment.get("analysis", [])
            for key in ("supports", "challenges")
            for ref in finding.get(key, [])
        }
        | set(assessment.get("workspace_source_refs", []))
        | {
            ref
            for item in assessment.get("reconciliation_snapshot", {}).values()
            for ref in item.get("refs", [])
        }
    )


class Workbench:
    """One run's authoritative state. The HTTP service serializes access."""

    def __init__(self, scenario: dict, saved: dict | None = None):
        from .personas import validate_roles

        if scenario.get("schema") != SCHEMA:
            raise ValueError("Unsupported claims scenario schema.")
        validate_investigation(scenario)
        validate_roles(scenario)
        incoming.validate(scenario)
        self.scenario = copy.deepcopy(scenario)
        self.documents = {d["id"]: d for d in self.scenario["documents"]}
        if len(self.documents) != len(scenario["documents"]):
            raise ValueError("Document identifiers must be unique.")
        self.state = (
            copy.deepcopy(saved)
            if saved is not None
            else {
                "schema": SCHEMA,
                "scenario_id": scenario["id"],
                "claims": {c["id"]: copy.deepcopy(c) for c in scenario["claims"]},
                "visible": [
                    d["id"] for d in scenario["documents"] if d.get("initial", True)
                ],
                "received_at": {},
                "reviewed": [],
                "messages": copy.deepcopy(scenario.get("messages", [])),
                "audit": [],
                "delivered": [],
                "pending": copy.deepcopy(scenario.get("pending_operations", [])),
                "tick": 0,
                "frozen": False,
                "operations": {},
                "dialogues": {},
            }
        )
        for claim in self.state["claims"].values():
            if claim.get("loss_schedule"):
                claim.setdefault("reconciliation", {})
            for key in ("notes", "approvals", "payments", "linked_claims"):
                claim.setdefault(key, [])
            for key in ("assessment", "decision", "follow_up"):
                claim.setdefault(key, None)
            claim.setdefault(
                "workspace",
                dict(
                    stage="Intake",
                    synopsis="",
                    next_action="",
                    collections=[],
                    items=[],
                    questions=[],
                    tasks=[],
                ),
            )
        self.state.setdefault("uploads", {})
        if scenario.get("incoming_updates"):
            self.state.setdefault("incoming_delivered", [])
            self.state.setdefault("incoming_clock", None)
        self.documents.update(
            {did: record["document"] for did, record in self.state["uploads"].items()}
        )

    def now(self) -> str:
        return (
            datetime.fromisoformat(self.scenario["start_at"])
            + timedelta(minutes=self.state["tick"])
        ).isoformat()

    def source_choice(self, document_ids: list[str]) -> str:
        """Name available record types without disclosing their contents."""
        titles = list(dict.fromkeys(
            self.documents[did].get("title") or did
            for did in document_ids if did in self.documents
        ))
        choices = "; ".join(titles[:3])
        remainder = " (other record types are also held)" if len(titles) > 3 else ""
        return (
            "I can address one source question at a time. "
            f"Which record would you like first: {choices}{remainder}?"
        )

    def event(self, op: str, claim_id: str | None, **details: object) -> dict:
        event = dict(
            seq=len(self.state["audit"]) + 1,
            at=self.now(),
            actor=self.scenario["adjuster"]["name"],
            op=op,
            claim_id=claim_id,
            **copy.deepcopy(details),
        )
        self.state["audit"].append(event)
        return event

    def refs(self, values: object, required: bool = True) -> list[str]:
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise Invalid("Evidence references must be a list of document IDs.")
        refs = list(dict.fromkeys(values))
        if required and not refs:
            raise Invalid("Select supporting evidence.")
        if any(d not in self.state["visible"] for d in refs):
            raise Invalid("An evidence reference has not been received.")
        return refs

    def source_successors(self, refs: set[str]) -> set[str]:
        """Received replacements of used records, including indirect replacements."""
        seen = set(refs)
        while True:
            more = {
                did
                for did in self.state["visible"]
                if set(self.documents[did].get("supersedes", [])).intersection(seen)
            } - seen
            if not more:
                break
            seen.update(more)
        # Only the latest received version of each lineage is required. An
        # earlier or intermediate version may also be linked for comparison.
        replaced = {
            old
            for did in seen
            for old in self.documents[did].get("supersedes", [])
            if old in seen
        }
        return (seen - replaced) - refs

    def material_received(self, claim: dict) -> set[str]:
        return {
            did
            for did in self.state["visible"]
            if self.documents[did].get("claim_id") == claim["id"]
            and self.documents[did].get("assessment_impact") == "material"
        }

    def assessment_current(self, claim: dict) -> bool:
        assessment = claim.get("assessment") or {}
        if not assessment:
            return False
        if not assessment.get("structured_settlement"):
            return True
        if self.scenario.get("incoming_updates") and (
            assessment.get("loss_schedule_snapshot") != claim.get("loss_schedule", [])
            or assessment.get("material_revision_snapshot")
            != claim.get("material_revision", 0)
        ):
            return False
        if set(
            assessment.get("material_received_snapshot", [])
        ) != self.material_received(claim):
            return False
        if assessment.get("reconciliation_snapshot") != claim.get("reconciliation", {}):
            return False
        questions = {q["id"]: q for q in claim["workspace"]["questions"]}
        if any(
            questions.get(q["id"]) != q
            for q in assessment.get("question_snapshots", [])
        ):
            return False
        cards = {card["id"]: card for card in claim["workspace"]["items"]}
        if any(
            cards.get(card["id"]) != card
            for card in assessment.get("workspace_card_snapshots", [])
        ):
            return False
        refs = assessment_sources(assessment)
        return self.source_successors(refs) == set(
            assessment.get("source_successors", [])
        )

    def invalidate_stale_authority(self) -> None:
        for claim in self.state["claims"].values():
            assessment = claim.get("assessment") or {}
            if not assessment.get("structured_settlement") or self.assessment_current(
                claim
            ):
                continue
            changed = False
            for approval in claim.get("approvals", []):
                if approval["status"] in ("Approved", "Pending"):
                    approval["status"] = "Superseded"
                    changed = True
            review = claim.get("decision_review") or {}
            if review.get("status") == "Approved":
                review["status"] = "Superseded"
                changed = True
            self.state["pending"] = [
                p
                for p in self.state["pending"]
                if not (p["type"] == "approval" and p.get("claim_id") == claim["id"])
            ]
            if changed:
                self.event(
                    "authority_superseded",
                    claim["id"],
                    assessment_version=assessment["version"],
                )

    def structured_assessment(
        self, claim: dict, action: dict, items: list[dict]
    ) -> dict:
        groups = action.get("occurrence_groups", [])
        analyses = action.get("analysis", [])
        if (
            not isinstance(groups, list)
            or len(groups) > 20
            or not isinstance(analyses, list)
            or len(analyses) > 40
        ):
            raise Invalid("Enter at most twenty occurrence groups and forty findings.")
        schedule = {x["id"]: x for x in claim.get("loss_schedule", [])}
        assigned, ids, result = set(), set(), []
        for group in groups:
            if not isinstance(group, dict):
                raise Invalid("Each occurrence group needs its details.")
            ident = text(group.get("id"), "Group identifier", 100)
            if ident in ids:
                raise Invalid("Occurrence group identifiers must be unique.")
            ids.add(ident)
            allocations = group.get("item_allocations", [])
            if not isinstance(allocations, list) or not allocations:
                raise Invalid("Assign at least one submitted item to each group.")
            rows = []
            for allocation in allocations:
                if not isinstance(allocation, dict):
                    raise Invalid("Each item allocation needs an item and amounts.")
                item_id = allocation.get("item_id")
                if item_id not in schedule or item_id in assigned:
                    raise Invalid("Assign each submitted item to one occurrence only.")
                accepted, rejected = cents(allocation.get("accepted")), cents(
                    allocation.get("rejected")
                )
                if accepted + rejected != schedule[item_id]["claimed_cents"]:
                    raise Invalid(
                        "Accepted and rejected amounts must add to the submitted item amount."
                    )
                assigned.add(item_id)
                rows.append(
                    dict(
                        item_id=item_id,
                        accepted_cents=accepted,
                        rejected_cents=rejected,
                    )
                )
            gross, excess, offset = (
                cents(group.get(k)) for k in ("gross", "excess", "offset")
            )
            if (
                gross != sum(x["accepted_cents"] for x in rows)
                or excess + offset > gross
            ):
                raise Invalid(
                    "Group gross must equal accepted item amounts, and deductions cannot exceed gross."
                )
            result.append(
                dict(
                    id=ident,
                    name=text(group.get("name"), "Group name", 200),
                    item_allocations=rows,
                    causation=text(group.get("causation"), "Causal explanation"),
                    outcome=str(group.get("outcome", ""))[:300],
                    policy_clause=str(group.get("policy_clause", ""))[:300],
                    refs=self.refs(group.get("refs", [])),
                    gross_cents=gross,
                    excess_cents=excess,
                    offset_cents=offset,
                    net_cents=gross - excess - offset,
                )
            )
        if groups and assigned != set(schedule):
            raise Invalid(
                "Assign every submitted item to exactly one occurrence group."
            )
        if groups and sum(g["gross_cents"] for g in result) != sum(
            x["amount_cents"] for x in items
        ):
            raise Invalid(
                "Assessment lines must add to the occurrence group gross total."
            )
        if (
            groups
            and action["coverage"] in ("Not covered", "Undetermined")
            and any(g["net_cents"] for g in result)
        ):
            raise Invalid(
                "A non-covered or undetermined assessment cannot have a payable group."
            )
        if action["coverage"] == "Partially covered" and not groups:
            raise Invalid(
                "A partial settlement needs occurrence groups and item allocations."
            )
        questions = {q["id"]: q for q in claim["workspace"]["questions"]}
        cards = {x["id"]: x for x in claim["workspace"]["items"]}
        (
            findings,
            found_ids,
            snapshots,
            source_refs,
            correspondence,
            question_evidence,
        ) = ([], set(), {}, set(), {}, {})
        for finding in analyses:
            if not isinstance(finding, dict):
                raise Invalid("Each finding needs its details.")
            ident = text(finding.get("id"), "Finding identifier", 100)
            if ident in found_ids:
                raise Invalid("Finding identifiers must be unique.")
            found_ids.add(ident)
            qids = finding.get("question_ids", [])
            if not isinstance(qids, list) or any(q not in questions for q in qids):
                raise Invalid("Select questions from this case workspace.")
            for qid in qids:
                q = questions[qid]
                snapshots[qid] = copy.deepcopy(q)
                q_sources, q_messages = set(), set()
                for card_id in set(q.get("supports", []) + q.get("challenges", [])):
                    card = cards.get(card_id, {})
                    source_refs.update(card.get("refs", []))
                    q_sources.update(card.get("refs", []))
                    if card.get("kind") == "document" and card.get("source_id"):
                        source_refs.add(card["source_id"])
                        q_sources.add(card["source_id"])
                    if card.get("kind") == "message":
                        message = next(
                            (
                                m
                                for m in self.state["messages"]
                                if m["id"] == card.get("source_id")
                            ),
                            {},
                        )
                        source_refs.update(message.get("attachments", []))
                        if message:
                            correspondence[message["id"]] = copy.deepcopy(message)
                            q_messages.add(message["id"])
                question_evidence[qid] = dict(
                    question_id=qid,
                    document_refs=sorted(q_sources),
                    message_ids=sorted(q_messages),
                )
            findings.append(
                dict(
                    id=ident,
                    title=text(finding.get("title"), "Finding title", 200),
                    conclusion=text(finding.get("conclusion"), "Finding and limits"),
                    supports=self.refs(finding.get("supports", []), False),
                    challenges=self.refs(finding.get("challenges", []), False),
                    question_ids=list(dict.fromkeys(qids)),
                )
            )
        return dict(
            structured_settlement=True,
            loss_schedule_snapshot=copy.deepcopy(claim.get("loss_schedule", [])),
            material_revision_snapshot=claim.get("material_revision", 0),
            occurrence_groups=result,
            analysis=findings,
            reconciliation_snapshot=copy.deepcopy(claim.get("reconciliation", {})),
            material_received_snapshot=sorted(self.material_received(claim)),
            question_snapshots=list(snapshots.values()),
            workspace_card_snapshots=[
                copy.deepcopy(cards[cid])
                for cid in sorted(
                    {
                        cid
                        for q in snapshots.values()
                        for cid in q.get("supports", []) + q.get("challenges", [])
                    }
                )
                if cid in cards
            ],
            workspace_source_refs=sorted(source_refs),
            correspondence_snapshots=list(correspondence.values()),
            question_evidence=list(question_evidence.values()),
        )

    def finances(self, claim: dict) -> dict:
        a = claim.get("assessment")
        gross = a["loss_cents"] if a and a["coverage"] != "Undetermined" else None
        net = None
        if a and a.get("occurrence_groups") and a["coverage"] != "Undetermined":
            net = sum(g["net_cents"] for g in a["occurrence_groups"])
        elif a and a["coverage"] != "Undetermined":
            net = (
                max(0, min(gross, claim["limit_cents"]) - claim["deductible_cents"])
                if a["coverage"] == "Covered"
                else 0
            )
        paid = sum(
            p["amount_cents"] for p in claim["payments"] if p["status"] == "Succeeded"
        )
        pending = sum(
            p["amount_cents"] for p in claim["payments"] if p["status"] == "Processing"
        )
        return dict(
            gross_cents=gross,
            net_cents=net,
            paid_cents=paid,
            processing_cents=pending,
            remaining_cents=max(0, net - paid - pending) if net is not None else None,
        )

    def customer_assessment_statement(self, claim: dict) -> str:
        """Render only the amounts and submitted items for the customer."""
        assessment = claim["assessment"]
        currency = self.scenario["rules"].get("currency", "USD")

        def amount(value: int) -> str:
            whole, fraction = divmod(value, 100)
            return f"{currency} {whole:,}.{fraction:02d}"

        descriptions = {
            item["id"]: item["description"] for item in claim["loss_schedule"]
        }
        financials = self.finances(claim)
        lines = [
            f"Itemised assessment for {claim['number']} (v{assessment['version']})",
            f"Coverage: {assessment['coverage']}",
        ]
        for index, group in enumerate(assessment["occurrence_groups"], 1):
            lines.extend(("", f"Occurrence {index}"))
            for row in group["item_allocations"]:
                lines.append(
                    f"{descriptions[row['item_id']]}: accepted {amount(row['accepted_cents'])}, "
                    f"declined {amount(row['rejected_cents'])}"
                )
            lines.append(
                f"Gross {amount(group['gross_cents'])}, excess {amount(group['excess_cents'])}, "
                f"other compensation {amount(group['offset_cents'])}, net {amount(group['net_cents'])}"
            )
        lines.extend(
            (
                "",
                f"Total assessed {amount(financials['net_cents'])}",
                f"Cleared at sending {amount(financials['paid_cents'])}",
                f"Processing at sending {amount(financials['processing_cents'])}",
            )
        )
        return "\n".join(lines)

    def available_contacts(self) -> list[dict]:
        """Discover a locator from a received document or actual incoming message."""
        mentioned = {}
        for message in self.state["messages"]:
            if message.get("direction") != "in":
                continue
            addresses = set(re.findall(
                r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",
                message.get("body", ""),
            ))
            mentioned.setdefault(message.get("claim_id"), set()).update(
                address.lower() for address in addresses
            )
        contacts = []
        for c in self.scenario["contacts"]:
            named = any(
                c["address"].lower() in addresses
                and (not c.get("claims") or cid in c["claims"])
                for cid, addresses in mentioned.items()
            )
            required = set(c.get("available_after_documents", [])).issubset(self.state["visible"])
            choices = c.get("available_after_any_documents", [])
            available = required and (not choices or bool(set(choices).intersection(self.state["visible"])))
            if not (available or named):
                continue
            entry = {
                k: copy.deepcopy(v)
                for k, v in c.items()
                if k
                not in ("available_after_documents", "available_after_any_documents")
            }
            if "document_scope" in entry:
                entry["document_scope"] = [
                    ref
                    for ref in entry["document_scope"]
                    if ref in self.state["visible"]
                ]
            contacts.append(entry)
        return contacts

    def public(self, include_private: bool = False) -> dict:
        claims = copy.deepcopy(list(self.state["claims"].values()))
        for c in claims:
            reviewer = (
                self.scenario.get("decision_review_requirements", {})
                .get(c["id"], {})
                .get("reviewer")
            )
            c["review_recipient"] = next(
                (
                    contact["address"]
                    for contact in self.available_contacts()
                    if isinstance(reviewer, str)
                    and contact["address"].lower() == reviewer.lower()
                    and (not contact.get("claims") or c["id"] in contact["claims"])
                ),
                None,
            )
            c["financials"] = self.finances(c)
            c["assessment_current"] = (
                self.assessment_current(c) if c.get("assessment") else None
            )
        docs = [
            {
                k: copy.deepcopy(v)
                for k, v in self.documents[did].items()
                if k != "initial"
                and (
                    include_private
                    or k not in ("disclosure_passages", "assessment_impact")
                )
            }
            for did in self.state["visible"]
        ]
        for document in docs:
            document["received_at"] = self.state.get("received_at", {}).get(
                document["id"], document.get("received_at")
            )
        result = dict(
            schema=SCHEMA,
            scenario_id=self.scenario["id"],
            now=self.now(),
            adjuster=self.scenario["adjuster"],
            rules=self.scenario["rules"],
            contacts=self.available_contacts(),
            claims=claims,
            documents=docs,
            reviewed=copy.deepcopy(self.state["reviewed"]),
            messages=copy.deepcopy(self.state["messages"]),
            audit=copy.deepcopy(self.state["audit"]),
            frozen=self.state["frozen"],
            incoming_updates=incoming.public_pending(self),
            source_requests=[
                dict(
                    claim_id=e["claim_id"],
                    recipient=e["to"],
                    subject=e["subject"],
                    status=(
                        "Ready for update"
                        if self.reply_ready(e, job)
                        else "Awaiting prerequisite records or attachments"
                    ),
                )
                for job in self.state["pending"]
                if job["type"] == "reply"
                for e in self.scenario.get("events", [])
                if e["id"] == job["id"]
            ]
            + [
                dict(
                    claim_id=job["claim_id"],
                    recipient=job["recipient"],
                    subject="Case correspondence",
                    request_id=job["request_id"],
                    can_retry=job["status"] == "incomplete"
                    and not self.state["frozen"],
                    status=(
                        "Awaiting a reply"
                        if job["status"] in ("queued", "running")
                        else "Reply temporarily unavailable; your message is saved"
                    ),
                )
                for job in self.state.get("persona_requests", [])
                if job["status"] != "replied"
            ],
        )
        if not include_private:

            def remove_private_materiality(value):
                if isinstance(value, dict):
                    value.pop("material_received_snapshot", None)
                    value.pop("material_revision_snapshot", None)
                    value.pop("material_revision", None)
                    if value.get("op") == "incoming_update":
                        value.pop("material", None)
                    for nested in value.values():
                        remove_private_materiality(nested)
                elif isinstance(value, list):
                    for nested in value:
                        remove_private_materiality(nested)

            remove_private_materiality(result)
        return result

    def evidence(self) -> dict:
        result = dict(
            self.public(include_private=True),
            delivered=copy.deepcopy(self.state["delivered"]),
            uploaded_files=copy.deepcopy(self.state["uploads"]),
        )
        if self.scenario.get("conversation_roles"):
            jobs = copy.deepcopy(self.state.get("persona_requests", []))
            result["persona_runtime"] = dict(
                status=(
                    "completed"
                    if all(j["status"] == "replied" for j in jobs)
                    else "incomplete"
                ),
                requests=jobs,
            )
        return result

    def document(self, did: str) -> dict:
        if did not in self.state["visible"]:
            raise Invalid("Document unavailable.")
        return self.documents[did]

    def freeze(self) -> None:
        if not self.state["frozen"]:
            self.event("session_frozen", None)
            self.state["frozen"] = True

    def message(
        self,
        claim_id: str,
        channel: str,
        sender: str,
        to: str,
        subject: str,
        body: str,
        direction: str,
        refs: list[str] | None = None,
        kind: str = "Correspondence",
        reply_to: str | None = None,
    ) -> dict:
        msg = dict(
            id=f"MSG-{len(self.state['messages'])+1:04d}",
            claim_id=claim_id,
            channel=channel,
            **{"from": sender},
            to=to,
            subject=subject,
            body=body,
            direction=direction,
            attachments=refs or [],
            at=self.now(),
            kind=kind,
            reply_to=reply_to,
        )
        if channel == "slack":
            msg["source_kind"] = "internal_lead"
        self.state["messages"].append(msg)
        if direction == "in" and reply_to:
            # Receiving a reply makes the task reviewable, never complete.
            for task in self.state["claims"][claim_id]["workspace"]["tasks"]:
                if reply_to in task.get("message_ids", []):
                    task.setdefault("message_ids", []).append(msg["id"])
                    if task["status"] == "Waiting":
                        task["status"] = "Ready to review"
                    task["updated_at"] = self.now()
        return msg

    def queue_reply(self, msg: dict) -> None:
        from .personas import queue

        if queue(self, msg):
            return
        if self.queue_investigation_reply(msg):
            return
        queued = [p["id"] for p in self.state["pending"] if p["type"] == "reply"]
        found = False
        for e in self.scenario.get("events", []):
            if "investigation" in e:
                continue
            if (
                e["claim_id"] != msg["claim_id"]
                or e["channel"] != msg["channel"]
                or e["to"].lower() != msg["to"].lower()
            ):
                continue
            if not set(e.get("activate_after_documents", [])).issubset(
                self.state["visible"]
            ):
                continue
            active = (
                self.state.get("dialogues", {}).get(e["id"], {}).get("status")
                == "Awaiting clarification"
            ) or e["id"] in queued
            identified = matches(msg["subject"] + " " + msg["body"], e["terms"])
            if "record_refs" in e:
                words = " " + normalized(msg["subject"] + " " + msg["body"]) + " "
                identified = any(
                    " " + normalized(ref) + " " in words for ref in e["record_refs"]
                )
                identified = identified or any(
                    d in msg.get("attachments", [])
                    for d in e.get("requires_attachments", [])
                )
            if identified or active:
                found = True
                claim = self.state["claims"][e["claim_id"]]
                review = claim.get("decision_review") or {}
                assessment = claim.get("assessment") or {}
                review_current = review.get("status") == "Approved" and review.get(
                    "assessment_version"
                ) == assessment.get("version")
                eligible = e["id"] not in self.state["delivered"] or (
                    e.get("decision_review") and not review_current
                )
                if e.get("conversation") and eligible:
                    if e.get("decision_review"):
                        thread = self.state.setdefault("dialogues", {}).setdefault(
                            e["id"], dict(turns=0, status="Awaiting clarification")
                        )
                        if thread.get("review_version") != assessment.get("version"):
                            thread["request_epoch"] = len(thread.get("request_ids", []))
                            thread["review_version"] = assessment.get("version")
                    if not self.collaborate(e, msg):
                        if opposed_request(msg["body"], e.get("request_intent")):
                            self.state["pending"] = [
                                p
                                for p in self.state["pending"]
                                if not (p["type"] == "reply" and p["id"] == e["id"])
                            ]
                        continue
                supplied = list(msg.get("attachments", []))
                if e.get("conversation"):
                    supplied = self.state["dialogues"][e["id"]].get(
                        "submitted_refs", supplied
                    )
                if e["id"] not in queued and eligible:
                    self.state["pending"].append(
                        dict(
                            type="reply",
                            id=e["id"],
                            reply_to=msg["id"],
                            request_refs=list(supplied),
                            assessment_version=assessment.get("version"),
                        )
                    )
                elif e["id"] in queued:
                    job = next(
                        p
                        for p in self.state["pending"]
                        if p["type"] == "reply" and p["id"] == e["id"]
                    )
                    job["request_refs"] = list(
                        dict.fromkeys(job.get("request_refs", []) + supplied)
                    )
                    job["assessment_version"] = assessment.get("version")
                    job["reply_to"] = msg["id"]
                    job["reply_to"] = msg["id"]
                if e["id"] not in self.state["delivered"] and not self.reply_ready(
                    e,
                    next(
                        p
                        for p in self.state["pending"]
                        if p["type"] == "reply" and p["id"] == e["id"]
                    ),
                ):
                    self.message(
                        e["claim_id"],
                        e["channel"],
                        e["from"],
                        self.scenario["adjuster"]["email"],
                        "Re: " + msg["subject"],
                        "Your request remains open. The prerequisite source records and supporting attachments described by the custodian are still needed. Send a follow-up with those records when available.",
                        "in",
                        reply_to=msg["id"],
                    )
        if msg["kind"] == "Evidence request" and not found:
            self.message(
                msg["claim_id"],
                msg["channel"],
                msg["to"],
                self.scenario["adjuster"]["email"],
                "Re: " + msg["subject"],
                "Your inquiry has been logged. Please identify the item, invoice, service job or event date and the particular record or fact you need verified.",
                "in",
                reply_to=msg["id"],
            )

    def queue_investigation_reply(self, msg: dict) -> bool:
        """Route a request to the recipient's own source-scoped records."""
        general_key = "investigation:" + "|".join(
            (msg["claim_id"], msg["channel"], msg["to"].lower())
        )
        existing = self.state.setdefault("dialogues", {}).get(general_key, {})
        general_ids = (
            set(existing.get("request_ids", []))
            if existing.get("status") == "Open"
            else set()
        )
        prior_requests = [m for m in self.state["messages"] if m["id"] in general_ids]
        events, role = route_events(
            self.scenario.get("events", []),
            msg,
            self.state["dialogues"],
            self.state["visible"],
            prior_requests,
            source_documents=self.documents,
        )
        if not role:
            return False
        general = self.state["dialogues"].setdefault(
            general_key, dict(request_ids=[], response_ids=[], status="Open")
        )
        if len(events) > 1:
            withdrawn = [e for e in events if event_withdrawn(e, msg["body"])]
            for event in withdrawn:
                thread = self.state["dialogues"].get(event["id"], {})
                thread["request_epoch"] = len(thread.get("request_ids", []))
                thread["status"] = "Withdrawn"
                self.state["pending"] = [
                    p
                    for p in self.state["pending"]
                    if not (p["type"] == "reply" and p["id"] == event["id"])
                ]
            events = [e for e in events if e not in withdrawn]
            if withdrawn and not events:
                self.message(
                    msg["claim_id"],
                    msg["channel"],
                    msg["to"],
                    self.scenario["adjuster"]["email"],
                    "Re: " + msg["subject"],
                    "The specified source request has been withdrawn.",
                    "in",
                    reply_to=msg["id"],
                )
                return True
        if len(events) > 1:
            scores = record_title_scores(
                events, msg["subject"] + " " + msg["body"], self.documents
            )
            event_scores = {
                e["id"]: max(
                    (scores.get(d, 0) for d in e.get("documents", [])), default=0
                )
                for e in events
            }
            highest = max(event_scores.values())
            best = [e for e in events if highest and event_scores[e["id"]] == highest]
            if len(best) == 1:
                events = best
            else:
                general.update(status="Open")
                general["request_ids"].append(msg["id"])
                response = self.message(
                    msg["claim_id"],
                    msg["channel"],
                    msg["to"],
                    self.scenario["adjuster"]["email"],
                    "Re: " + msg["subject"],
                    self.source_choice([
                        did for event in events for did in event.get("documents", [])
                    ]),
                    "in",
                    reply_to=msg["id"],
                )
                general["response_ids"].append(response["id"])
                return True
        # Resolve the requested source before considering delivery history.
        # Otherwise repeating one request can silently deliver a different,
        # unrequested record merely because it is the only undelivered sibling.
        if events and all(
            e["id"] in self.state["delivered"]
            and not e["investigation"].get("terminal")
            for e in events
        ):
            response = self.message(
                msg["claim_id"],
                msg["channel"],
                msg["to"],
                self.scenario["adjuster"]["email"],
                "Re: " + msg["subject"],
                "That source record has already been supplied in this correspondence. Please check the earlier attachment; identify any different record or specific discrepancy you want checked.",
                "in",
                reply_to=msg["id"],
            )
            general.update(status="Answered")
            general["response_ids"].append(response["id"])
            return True
        if not events:
            if general.get("status") != "Open":
                general.update(request_ids=[], response_ids=[], status="Open")
            general["request_ids"].append(msg["id"])
            response = self.message(
                msg["claim_id"],
                msg["channel"],
                msg["to"],
                self.scenario["adjuster"]["email"],
                "Re: " + msg["subject"],
                "Please identify the transaction and the particular record or question you want this office to check.",
                "in",
                reply_to=msg["id"],
            )
            general["response_ids"].append(response["id"])
            return True
        # A recipient can ask which record is wanted after receiving an account
        # reference or a limited authority. The follow-up may supply the scope
        # without repeating those details. This context stays with this recipient.
        inherited = (
            list(general.get("request_ids", []))
            if general.get("status") == "Open"
            else []
        )
        for event in events:
            spec = event["investigation"]
            if event["id"] in self.state["delivered"]:
                if spec.get("terminal"):
                    response = self.message(
                        event["claim_id"],
                        event["channel"],
                        event["from"],
                        self.scenario["adjuster"]["email"],
                        event["subject"],
                        event["body"],
                        "in",
                        reply_to=msg["id"],
                        kind=(
                            "Internal coordination"
                            if event["channel"] == "slack"
                            else "Correspondence"
                        ),
                    )
                    self.event(
                        "terminal_reply",
                        event["claim_id"],
                        event_id=event["id"],
                        message_id=response["id"],
                    )
                continue
            if spec.get("terminal"):
                if not any(
                    p["type"] == "reply" and p["id"] == event["id"]
                    for p in self.state["pending"]
                ):
                    self.state["pending"].append(
                        dict(
                            type="reply",
                            id=event["id"],
                            reply_to=msg["id"],
                            request_refs=[],
                        )
                    )
                continue
            thread = self.state["dialogues"].setdefault(
                event["id"], dict(turns=0, status="Awaiting clarification")
            )
            thread["turns"] += 1
            request_ids = thread.setdefault("request_ids", [])
            request_ids.extend(x for x in inherited if x not in request_ids)
            request_ids.append(msg["id"])
            if event_withdrawn(event, msg["body"]):
                thread["request_epoch"] = len(request_ids)
                thread["status"] = "Withdrawn"
                self.state["pending"] = [
                    p
                    for p in self.state["pending"]
                    if not (p["type"] == "reply" and p["id"] == event["id"])
                ]
                ready = False
                reply = "The request has been withdrawn. Send a new request if you want this office to continue."
            else:
                active_ids = set(request_ids[thread.get("request_epoch", 0) :])
                requests = [m for m in self.state["messages"] if m["id"] in active_ids]
                thread["submitted_refs"] = list(
                    dict.fromkeys(
                        ref for m in requests for ref in m.get("attachments", [])
                    )
                )
                ready, issues = assess_request(
                    event,
                    requests,
                    self.state["visible"],
                    source_documents={d["id"]: d for d in self.scenario["documents"]},
                    source_received_at=self.state.get("received_at", {}),
                )
                selected_documents = []
                if ready and event.get("documents"):
                    received = {
                        ref
                        for entry in self.state["audit"]
                        if entry.get("op") == "reply_received"
                        and entry.get("event_id") == event["id"]
                        for ref in entry.get("refs", [])
                    }
                    remaining = [d for d in event["documents"] if d not in received]
                    if len(event["documents"]) == 1:
                        selected_documents = remaining
                    elif remaining:
                        scores = record_title_scores(
                            [event], msg["subject"] + " " + msg["body"], self.documents
                        )
                        best_score = max(scores.values(), default=0)
                        best = [
                            d
                            for d in remaining
                            if best_score and scores.get(d) == best_score
                        ]
                        if len(best) == 1:
                            selected_documents = best
                        elif len(remaining) == 1 and wants_next_record(msg["body"]):
                            selected_documents = remaining
                        else:
                            ready = False
                            issues.append(
                                self.source_choice(remaining)
                            )
                thread["status"] = (
                    "Clarification accepted" if ready else "Awaiting clarification"
                )
                reply = (
                    spec.get(
                        "accepted",
                        "Thank you. The focused request is recorded; please check for the source response.",
                    )
                    if ready
                    else "\n".join(issues)
                )
            response = self.message(
                event["claim_id"],
                event["channel"],
                event["from"],
                self.scenario["adjuster"]["email"],
                "Re: " + msg["subject"],
                reply,
                "in",
                reply_to=msg["id"],
                kind=(
                    "Internal coordination"
                    if event["channel"] in ("chat", "slack")
                    else "Correspondence"
                ),
            )
            thread.setdefault("response_ids", []).append(response["id"])
            self.event(
                "collaboration_reply",
                event["claim_id"],
                conversation=event["id"],
                turn=thread["turns"],
                outcome=thread["status"],
                request_id=msg["id"],
            )
            if not ready:
                continue
            job = next(
                (
                    p
                    for p in self.state["pending"]
                    if p["type"] == "reply" and p["id"] == event["id"]
                ),
                None,
            )
            if job is None:
                job = dict(type="reply", id=event["id"])
                self.state["pending"].append(job)
            job.update(
                reply_to=msg["id"],
                request_refs=list(thread["submitted_refs"]),
                document_ids=selected_documents,
            )
        if inherited:
            general["status"] = "Assigned"
        return True

    def collaborate(self, event: dict, message: dict) -> bool:
        """Counterparties retain an open question and require a grounded reply."""
        spec = event["conversation"]
        procedural_review = bool(event.get("review_complete_findings"))
        thread = self.state.setdefault("dialogues", {}).setdefault(
            event["id"], dict(turns=0, status="Awaiting clarification")
        )
        thread["turns"] += 1
        request_ids = thread.setdefault("request_ids", [])
        request_ids.append(message["id"])
        all_requests = [
            m
            for m in self.state["messages"]
            if m["id"] in request_ids
            and m["direction"] == "out"
            and m["claim_id"] == event["claim_id"]
            and m["to"].lower() == event["to"].lower()
            and m["channel"] == event["channel"]
        ]
        thread["submitted_refs"] = list(
            dict.fromkeys(d for m in all_requests for d in m.get("attachments", []))
        )
        withdrawn = bool(event.get("request_intent")) and opposed_request(
            message["body"], event.get("request_intent")
        )
        if withdrawn:
            # Keep correspondence and supplied files, but close the inherited
            # request intent. New attachments cannot reactivate a withdrawn job.
            thread["request_epoch"] = len(request_ids)
        active_ids = set(request_ids[thread.get("request_epoch", 0) :])
        requests = [m for m in all_requests if m["id"] in active_ids]
        issues = []
        review_sources = set(thread["submitted_refs"])
        if event.get("decision_review") and self.scenario["rules"].get(
            "structured_settlement"
        ):
            review_sources |= assessment_sources(
                self.state["claims"][event["claim_id"]].get("assessment") or {}
            )
        missing = sorted(set(spec.get("required_documents", [])) - review_sources)
        if missing:
            issues.append(
                "Provide the material sources and customer responses for the review."
                if procedural_review
                else "Attach the required received records: " + ", ".join(missing) + "."
            )
        ready = not missing
        missing_items = [
            item
            for item in event.get("requires_reconciliation", [])
            if item
            not in self.state["claims"][event["claim_id"]].get("reconciliation", {})
        ]
        if missing_items:
            issues.append(
                "Complete the item reconciliation before requesting review."
                if procedural_review
                else "Record the outstanding item findings: "
                + ", ".join(missing_items)
                + "."
            )
        ready = ready and not missing_items
        if event.get("decision_review"):
            claim = self.state["claims"][event["claim_id"]]
            assessment = claim.get("assessment") or {}
            requirement = self.scenario.get("decision_review_requirements", {}).get(
                event["claim_id"], {}
            )
            if not assessment or assessment.get("coverage") == "Undetermined":
                issues.append("Save a resolved current assessment for final review.")
            sources = assessment_sources(assessment)
            missing = sorted(set(requirement.get("required_refs", [])) - sources)
            if missing:
                issues.append(
                    "Link the material sources to the saved assessment or its findings."
                    if procedural_review
                    else "Link the material sources to the current assessment, overall or in its findings: "
                    + ", ".join(missing)
                    + "."
                )
            factors = assessment.get("findings", {})
            if procedural_review and any(
                factors.get(field["id"], {}).get("value") in (None, "", "Unresolved")
                for field in (
                    []
                    if self.scenario["rules"].get("structured_settlement")
                    else self.scenario["rules"].get("assessment_findings", [])
                )
            ):
                issues.append("Complete the decision findings in the saved assessment.")
            if procedural_review:
                by_id = {row["id"]: row for row in claim.get("loss_schedule", [])}
                items = claim.get("reconciliation", {})
                for item_id in event.get("requires_reconciliation", []):
                    row, finding = by_id.get(item_id, {}), items.get(item_id, {})
                    note = normalized(finding.get("note", ""))
                    unreviewed = re.search(
                        r"\b(?:no|none|not|never)\b.{0,45}\b(?:source|sources|record|records|document|documents|evidence)\b.{0,40}\b(?:review\w*|check\w*|examin\w*|consider\w*)\b"
                        r"|\b(?:source|sources|record|records|document|documents|evidence)\b.{0,30}\b(?:not|never)\b.{0,30}\b(?:review\w*|check\w*|examin\w*|consider\w*)\b",
                        note,
                    )
                    if (
                        not finding
                        or finding.get("receipt_status") in (None, "", "Unchecked")
                        or (
                            row.get("packing_review")
                            and (
                                not (finding.get("packing_basis") or "").strip()
                                or finding.get("packing_basis") == "Unresolved"
                            )
                        )
                        or len(note.split()) < 4
                        or not finding.get("refs")
                        or unreviewed
                    ):
                        issues.append(
                            "Complete the source-backed item findings and their reasons before review."
                        )
                        break
            labels = {
                f["id"]: f["label"]
                for f in self.scenario["rules"].get("assessment_findings", [])
            }
            for key, wanted in event.get("review_decision_findings", {}).items():
                factor = factors.get(key, {})
                if factor.get("value") != wanted["value"]:
                    issues.append(
                        "Reconsider the unresolved or inconsistent finding '"
                        + labels.get(key, key)
                        + "' against its source records."
                    )
                missing = sorted(set(wanted.get("source_refs", [])) - sources)
                if missing:
                    issues.append(
                        "The current assessment lacks source evidence for '"
                        + labels.get(key, key)
                        + "': "
                        + ", ".join(missing)
                        + "."
                    )
            flags = (
                []
                if procedural_review
                else statement_flags(
                    assessment.get("note", ""),
                    self.scenario.get("proposal_contradictions", []),
                )
            )
            if flags:
                issues.append(
                    "The assessment rationale contains source-incompatible assertions: "
                    + ", ".join(flags)
                    + ". Reconcile these with the actual records and customer response."
                )
            ready = ready and not issues
        findings = self.state["claims"][event["claim_id"]].get("reconciliation", {})
        for item_id, fields in event.get("review_findings", {}).items():
            record = findings.get(item_id, {})
            for key, wanted in fields.items():
                values = wanted if isinstance(wanted, list) else [wanted]
                if record.get(key) not in values:
                    issues.append(
                        "Reconsider "
                        + item_id
                        + " / "
                        + key.replace("_", " ")
                        + " against the source records."
                    )
                    ready = False

        def grounded(messages):
            bodies = "\n".join(m["body"] for m in messages)
            intent = event.get("request_intent")
            if intent:
                latest = messages[-1]
                if opposed_request(latest["body"], intent):
                    return False
                if not request_intent(latest["body"], intent):
                    # An attachment-only follow-up may complete an existing
                    # explicit inquiry; an acknowledgement cannot initiate one.
                    if not latest.get("attachments") or not any(
                        request_intent(m["body"], intent) for m in messages[:-1]
                    ):
                        return False
            if event.get("review_statement") and statement_flags(
                bodies, self.scenario.get("statement_checks", [])
            ):
                return False
            return dialogue_grounded(
                event["id"],
                bodies,
                lambda: matches(bodies, spec.get("answer_groups", [])),
            )

        # A later complete correction can replace an earlier mistaken brief;
        # a partial follow-up may still use facts and files already supplied.
        request_grounded = any(grounded(requests[i:]) for i in range(len(requests)))
        if not request_grounded:
            issues.append(
                "State the focused action you request and explain the source comparison or question for this recipient. Acknowledgement or record names alone do not establish that request."
            )
        ready = ready and request_grounded
        reply = (
            spec["opening"]
            if thread["turns"] == 1
            else spec.get("clarification", spec["opening"])
        )
        if ready:
            thread["status"] = "Clarification accepted"
            reply = spec.get(
                "accepted",
                "Thank you. Your clarification and supporting records address the question. I will complete the assigned source work; check for the separate result.",
            )
        elif withdrawn:
            thread["status"] = "Withdrawn"
            reply = "The undelivered request is withdrawn. The correspondence and attachments are retained. Send a new explicit request if you want this work reopened."
        else:
            thread["status"] = "Awaiting clarification"
            if issues:
                reply += "\n\nOutstanding issues:\n" + "\n".join(
                    "- " + issue for issue in dict.fromkeys(issues)
                )
        self.message(
            event["claim_id"],
            event["channel"],
            event["from"],
            self.scenario["adjuster"]["email"],
            "Re: " + message["subject"],
            reply,
            "in",
            reply_to=message["id"],
            kind=(
                "Internal coordination"
                if event["channel"] in ("chat", "slack")
                else "Correspondence"
            ),
        )
        self.event(
            "collaboration_reply",
            event["claim_id"],
            conversation=event["id"],
            turn=thread["turns"],
            outcome=thread["status"],
            request_id=message["id"],
        )
        return ready

    def reply_ready(self, event: dict, job: dict | None = None) -> bool:
        """A queued inquiry cannot bypass another custodian's prerequisite."""
        if not all(
            d in self.state["visible"] for d in event.get("requires_documents", [])
        ):
            return False
        if event.get("decision_review"):
            assessment = self.state["claims"][event["claim_id"]].get("assessment") or {}
            requirement = self.scenario.get("decision_review_requirements", {}).get(
                event["claim_id"], {}
            )
            if (
                not assessment
                or assessment.get("coverage") == "Undetermined"
                or assessment.get("version") != (job or {}).get("assessment_version")
                or not self.assessment_current(self.state["claims"][event["claim_id"]])
                or (
                    requirement.get("source_review")
                    and requirement["source_review"] not in self.state["delivered"]
                )
                or not set(requirement.get("required_refs", [])).issubset(
                    assessment_sources(assessment)
                )
            ):
                return False
        if not all(
            e in self.state["delivered"] for e in event.get("requires_events", [])
        ):
            return False
        attached = set((job or {}).get("request_refs", []))
        if event.get("decision_review") and self.scenario["rules"].get(
            "structured_settlement"
        ):
            attached |= assessment_sources(
                self.state["claims"][event["claim_id"]].get("assessment") or {}
            )
        if not all(d in attached for d in event.get("requires_attachments", [])):
            return False
        if not all(
            item in self.state["claims"][event["claim_id"]].get("reconciliation", {})
            for item in event.get("requires_reconciliation", [])
        ):
            return False
        if event.get("requires_return"):
            return any(
                p["status"] == "Returned"
                for p in self.state["claims"][event["claim_id"]]["payments"]
            )
        return True

    def updates(self) -> int:
        pending, self.state["pending"] = self.state["pending"], []
        delivered = 0
        for request in self.state.get("persona_requests", []):
            if request["status"] == "replied" and not request.get("notified"):
                delivered += 1
                request["notified"] = True
        for job in pending:
            cid = job.get("claim_id")
            if job["type"] == "reply":
                e = next(e for e in self.scenario["events"] if e["id"] == job["id"])
                if job.get("reply_to") and any(
                    m.get("direction") == "in"
                    and m.get("reply_to") == job.get("reply_to")
                    and m.get("attachments")
                    for m in self.state["messages"]
                ):
                    # Historical queued multi-event work must not paginate a
                    # single enquiry over later update cycles.
                    continue
                if e["id"] in self.state["delivered"] and not e.get("decision_review"):
                    continue
                if e.get("decision_review") and job.get("assessment_version") != (
                    self.state["claims"][e["claim_id"]].get("assessment") or {}
                ).get("version"):
                    continue
                if not self.reply_ready(e, job):
                    self.state["pending"].append(job)
                    continue
                previously_sent = {
                    ref
                    for entry in self.state["audit"]
                    if entry.get("op") == "reply_received"
                    and entry.get("event_id") == e["id"]
                    for ref in entry.get("refs", [])
                }
                if "document_ids" in job:
                    documents = list(job["document_ids"])
                else:
                    # Retain compatibility with a pending job saved before
                    # one-record routing was introduced.
                    documents = [
                        d for d in e.get("documents", []) if d not in previously_sent
                    ][:1]
                if len(documents) > 1 or not set(documents).issubset(
                    e.get("documents", [])
                ):
                    raise Invalid(
                        "A source reply can contain at most one owned record."
                    )
                if set(e.get("documents", [])).issubset(
                    previously_sent | set(documents)
                ):
                    if e["id"] not in self.state["delivered"]:
                        self.state["delivered"].append(e["id"])
                self.state["visible"] += [
                    d for d in documents if d not in self.state["visible"]
                ]
                for did in documents:
                    self.state.setdefault("received_at", {}).setdefault(did, self.now())
                msg = self.message(
                    e["claim_id"],
                    e["channel"],
                    e["from"],
                    self.scenario["adjuster"]["email"],
                    e["subject"],
                    e["body"],
                    "in",
                    documents,
                    reply_to=job["reply_to"],
                    kind=(
                        "Internal coordination"
                        if e["channel"] == "slack"
                        else "Correspondence"
                    ),
                )
                self.event(
                    "reply_received",
                    e["claim_id"],
                    event_id=e["id"],
                    message_id=msg["id"],
                    refs=documents,
                )
                if "investigation" in e and e["id"] not in self.state["delivered"]:
                    thread = self.state.get("dialogues", {}).get(e["id"])
                    if thread is not None:
                        thread["status"] = "Awaiting follow-up"
                        thread.setdefault("response_ids", []).append(msg["id"])
                if e.get("decision_review"):
                    claim = self.state["claims"][e["claim_id"]]
                    assessment = claim["assessment"]
                    review = dict(
                        status="Approved",
                        reviewer=e["from"],
                        event_id=e["id"],
                        assessment_version=assessment["version"],
                        assessment=copy.deepcopy(assessment),
                        request_id=job["reply_to"],
                        refs=list(job.get("request_refs", [])),
                        approved_seq=len(self.state["audit"]) + 1,
                        at=self.now(),
                    )
                    claim["decision_review"] = review
                    self.event("decision_review_response", e["claim_id"], review=review)
            elif job["type"] == "approval":
                c = self.state["claims"][cid]
                a = next(a for a in c["approvals"] if a["id"] == job["id"])
                current = c.get("assessment")
                p = self.scenario.get("supervisor_reviews", {}).get(cid, {})
                valid = (
                    current
                    and a["assessment_version"] == current["version"]
                    and self.assessment_current(c)
                )
                review_sources = (
                    assessment_sources(current)
                    if current and current.get("structured_settlement")
                    else (current or {}).get("refs", [])
                )
                valid = valid and all(
                    r in review_sources for r in p.get("required_refs", [])
                )
                valid = valid and a["cumulative_cents"] <= p.get("authority_cents", 0)
                numbers = p.get("brief_numbers", [])
                if numbers:
                    finances = self.finances(c)
                    initial = next(x for x in self.scenario["claims"] if x["id"] == cid)
                    brief = dict(
                        gross=current["loss_cents"],
                        deductible=c["deductible_cents"],
                        prior=sum(
                            x["amount_cents"]
                            for x in initial.get("payments", [])
                            if x["status"] == "Succeeded"
                        ),
                        net=finances["net_cents"],
                        additional=a["amount_cents"],
                    )
                    if not brief["prior"]:
                        brief.pop("prior")
                    valid = valid and any(
                        e.get("op") == "message"
                        and e.get("claim_id") == cid
                        and e.get("assessment_version") == current["version"]
                        and e.get("message", {}).get("to")
                        == "mira.chen@aster.example.test"
                        and has_money_roles(e["message"].get("body", ""), brief)
                        for e in self.state["audit"]
                    )
                a["status"] = "Approved" if valid else "Returned"
                self.message(
                    cid,
                    "chat",
                    "Mira Chen, supervisor",
                    self.scenario["adjuster"]["email"],
                    a["id"] + " - " + a["status"],
                    f"{a['status']} against assessment version {a['assessment_version']}. Additional indemnity: {self.scenario['rules'].get('currency', 'USD')} {a['amount_cents']/100:,.2f}; cumulative indemnity: {self.scenario['rules'].get('currency', 'USD')} {a['cumulative_cents']/100:,.2f}. "
                    + (
                        "This authority applies only to that assessment and amount."
                        if valid
                        else "Reconcile the current estimate and independent field review, then send me the current gross, deductible, prior cleared amount, cumulative net and exact additional request before resubmitting. Include the supporting source references."
                    ),
                    "in",
                    kind="Approval response",
                )
                self.event("supervisor_response", cid, approval=a)
            elif job["type"] == "payment":
                c = self.state["claims"][cid]
                p = next(p for p in c["payments"] if p["id"] == job["id"])
                behavior = self.scenario.get("payment_behaviors", {}).get(cid, {})
                returned = behavior.get("return_first") and not any(
                    x["status"] == "Returned" for x in c["payments"]
                )
                p.update(
                    status="Returned" if returned else "Succeeded",
                    settled_at=self.now(),
                    receipt="BANK-" + p["id"],
                )
                if returned:
                    p["return_reason"] = (
                        "Account closed; verify the claimant through the existing directory before retry."
                    )
                self.event("bank_receipt", cid, payment=p)
                self.message(
                    cid,
                    "chat",
                    "Noah Patel, finance",
                    self.scenario["adjuster"]["email"],
                    "Settlement receipt " + p["id"],
                    (
                        f"Bank status: Returned. {self.scenario['rules'].get('currency', 'USD')} {p['amount_cents']/100:,.2f} did not clear. Receipt {p['receipt']}. {p['return_reason']}"
                        if returned
                        else f"Bank status: Succeeded. {self.scenario['rules'].get('currency', 'USD')} {p['amount_cents']/100:,.2f} credited to the verified claimant payee. Receipt {p['receipt']}. The ledger now reflects cleared funds."
                    ),
                    "in",
                    kind="Finance receipt",
                )
            delivered += 1
        return delivered

    def act(self, payload: dict) -> dict:
        if self.state["frozen"]:
            raise Invalid(
                "This session has been sealed. Changes are no longer accepted."
            )
        oid = payload.get("operation_id")
        if not isinstance(oid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", oid):
            raise Invalid("A unique operation identifier is required.")
        canonical = {k: v for k, v in payload.items() if k != "operation_id"}
        prior = self.state["operations"].get(oid)
        if prior is not None:
            if prior != canonical:
                raise Invalid(
                    "An operation identifier cannot be reused for different content."
                )
            return dict(replayed=True, state=self.public())
        before = copy.deepcopy(self.state)
        try:
            result = self._act(canonical)
            self.state["operations"][oid] = copy.deepcopy(canonical)
            self.state["tick"] += 1
            if self.state.get("incoming_clock") is not None:
                self.state["incoming_clock"] = dict(
                    wall_at=time.time(), tick=self.state["tick"]
                )
            incoming.deliver(self)
            if len(json.dumps(self.evidence()).encode()) > MAX_LEDGER:
                raise Invalid(
                    f"The saved case register has reached its {MAX_LEDGER // (1024 * 1024)} MiB capacity. "
                    "This change was not saved; keep supplemental records concise."
                )
            return dict(replayed=False, result=result, state=self.public())
        except (Invalid, TypeError, KeyError, ValueError):
            self.state = before
            self.documents = {d["id"]: d for d in self.scenario["documents"]}
            self.documents.update(
                {
                    did: record["document"]
                    for did, record in self.state["uploads"].items()
                }
            )
            raise

    def workspace_act(self, c: dict, a: dict) -> dict:
        """Agent-authored case organization; no answers or filing plan are seeded."""
        w, op, cid = c["workspace"], a["op"], c["id"]

        def optional(value, label, maximum=6000):
            if value in (None, ""):
                return ""
            return text(value, label, maximum)

        def choice(key, values, fallback):
            value = a.get(key, fallback)
            if value not in values:
                raise Invalid(f"Select a valid {key.replace('_', ' ')}.")
            return value

        def get(group, ident, label):
            value = next((x for x in w[group] if x["id"] == ident), None)
            if value is None:
                raise Invalid(f"Select a {label} in this case workspace.")
            return value

        def identifiers(key, group):
            values = a.get(key, [])
            if not isinstance(values, list) or any(
                not isinstance(x, str) for x in values
            ):
                raise Invalid(f"{key.replace('_', ' ').title()} must be a list.")
            result = list(dict.fromkeys(values))
            for ident in result:
                get(group, ident, group.rstrip("s"))
            return result

        def dated(key):
            value = optional(a.get(key), key.replace("_", " ").title(), 10)
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    raise Invalid("Use a valid YYYY-MM-DD date.") from None
            return value

        def record(group, prefix, values):
            ident = a.get("id")
            if ident:
                target = get(group, ident, group.rstrip("s"))
                target.update(values, updated_at=self.now())
            else:
                target = dict(
                    id=f"{prefix}-{cid}-{len(w[group])+1:03d}",
                    created_at=self.now(),
                    updated_at=self.now(),
                    **values,
                )
                w[group].append(target)
            return target

        if op == "workspace_brief":
            w.update(
                stage=choice("stage", WORKSPACE_STAGES, w["stage"]),
                synopsis=optional(a.get("synopsis"), "Working synopsis"),
                next_action=optional(a.get("next_action"), "Next action"),
            )
            result = {k: w[k] for k in ("stage", "synopsis", "next_action")}
        elif op == "workspace_collection":
            result = record(
                "collections",
                "COL",
                dict(
                    name=text(a.get("name"), "Collection name", 100),
                    description=optional(
                        a.get("description"), "Collection description", 500
                    ),
                ),
            )
        elif op == "workspace_item":
            old = get("items", a["id"], "item") if a.get("id") else {}
            kind = a.get("kind", old.get("kind"))
            if kind not in ("document", "message", "note"):
                raise Invalid(
                    "Add a received document, correspondence or your own note."
                )
            source = a.get("source_id", old.get("source_id", ""))
            if old and (kind != old["kind"] or source != old["source_id"]):
                raise Invalid(
                    "An item's source cannot be replaced. Add another item instead."
                )
            if kind == "document":
                source_record = self.document(source)
            elif kind == "message":
                source_record = next(
                    (m for m in self.state["messages"] if m["id"] == source), None
                )
                if source_record is None:
                    raise Invalid("Select a received or sent message.")
            else:
                source_record = None
                source = ""
            collection = optional(a.get("collection_id"), "Collection ID", 100)
            if collection:
                get("collections", collection, "collection")
            note = optional(a.get("body"), "Annotation")
            if source_record and source_record.get("claim_id") != cid and not note:
                raise Invalid(
                    "Explain why this other case's source belongs in this workspace."
                )
            if kind == "note" and not note:
                raise Invalid("Write the note or observation you want to preserve.")
            if (
                not old
                and source
                and any(
                    x["kind"] == kind and x["source_id"] == source for x in w["items"]
                )
            ):
                raise Invalid(
                    "This source is already in the workspace. Edit or move its card."
                )
            result = record(
                "items",
                "ITEM",
                dict(
                    kind=kind,
                    source_id=source,
                    title=text(a.get("title"), "Card title", 200),
                    body=note,
                    collection_id=collection,
                    review_state=choice("review_state", ITEM_STATES, "Unreviewed"),
                    event_date=dated("event_date"),
                    refs=self.refs(a.get("refs", []), False),
                    archived=bool(a.get("archived", False)),
                ),
            )
        elif op == "workspace_question":
            supports = identifiers("supports", "items")
            challenges = identifiers("challenges", "items")
            state = choice("status", QUESTION_STATES, "Open")
            conclusion = optional(a.get("conclusion"), "Current finding")
            if state == "Resolved" and (not conclusion or not (supports or challenges)):
                raise Invalid(
                    "A resolved question needs a finding and linked workspace evidence."
                )
            result = record(
                "questions",
                "Q",
                dict(
                    title=text(a.get("title"), "Investigation question", 240),
                    detail=optional(a.get("detail"), "What needs checking"),
                    status=state,
                    supports=supports,
                    challenges=challenges,
                    conclusion=conclusion,
                ),
            )
        elif op == "workspace_task":
            previous = get("tasks", a["id"], "task") if a.get("id") else {}
            dependencies = identifiers("depends_on", "tasks")
            ident = previous.get("id")

            def reaches(task_id, seen):
                if task_id == ident:
                    return True
                if task_id in seen:
                    return False
                seen.add(task_id)
                return any(
                    reaches(x, seen)
                    for x in get("tasks", task_id, "task").get("depends_on", [])
                )

            if ident and any(reaches(x, set()) for x in dependencies):
                raise Invalid("Task dependencies cannot form a cycle.")
            state = choice("status", TASK_STATES, "Open")
            result_note = optional(a.get("result_note"), "Result or review note")
            if state == "Done":
                if not result_note:
                    raise Invalid(
                        "Record what was checked or completed before closing the task."
                    )
                if any(
                    get("tasks", x, "task")["status"] != "Done" for x in dependencies
                ):
                    raise Invalid(
                        "Complete the prerequisite tasks before closing this task."
                    )
            question = optional(a.get("question_id"), "Question ID", 100)
            if question:
                get("questions", question, "question")
            result = record(
                "tasks",
                "TASK",
                dict(
                    title=text(a.get("title"), "Task", 240),
                    owner=text(a.get("owner"), "Task owner", 200),
                    due=dated("due"),
                    status=state,
                    question_id=question,
                    depends_on=dependencies,
                    result_items=identifiers("result_items", "items"),
                    result_note=result_note,
                    message_ids=previous.get("message_ids", []),
                ),
            )
        elif op == "workspace_upload":
            if a.get("id"):
                raise Invalid("A supplemental upload creates a new source card.")
            filename = text(a.get("filename"), "Filename", 160)
            if (
                "/" in filename
                or "\\" in filename
                or any(ord(x) < 32 for x in filename)
            ):
                raise Invalid("Use a plain filename without a path.")
            encoded = a.get("content_base64")
            if not isinstance(encoded, str) or len(encoded) > (MAX_UPLOAD * 4 // 3 + 8):
                raise Invalid("The upload must be at most 2 MiB.")
            try:
                content = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise Invalid("The upload is not valid base64 file content.") from None
            if not 0 < len(content) <= MAX_UPLOAD:
                raise Invalid("Upload a non-empty file of at most 2 MiB.")
            signatures = (
                (b"%PDF-", "application/pdf"),
                (b"\x89PNG\r\n\x1a\n", "image/png"),
                (b"\xff\xd8\xff", "image/jpeg"),
            )
            mime = next(
                (m for magic, m in signatures if content.startswith(magic)), None
            )
            if mime is None:
                if not filename.lower().endswith(".txt") or b"\0" in content:
                    raise Invalid("Add a PDF, PNG, JPEG or UTF-8 text file.")
                try:
                    content.decode("utf-8")
                except UnicodeDecodeError:
                    raise Invalid("Text files must use UTF-8.") from None
                mime = "text/plain"
            if (
                sum(x["document"]["bytes"] for x in self.state["uploads"].values())
                + len(content)
                > MAX_UPLOAD_TOTAL
            ):
                raise Invalid("This session's supplemental files have reached 4 MiB.")
            source = text(a.get("source"), "File origin", 500)
            title = text(a.get("title"), "Document title", 200)
            collection = optional(a.get("collection_id"), "Collection ID", 100)
            if collection:
                get("collections", collection, "collection")
            did = f"UPL-{len(self.state['uploads'])+1:04d}"
            from .record_content import read_upload

            contents = read_upload(content, mime)
            d = dict(
                id=did,
                claim_id=cid,
                title=title,
                type="Supplemental upload",
                filename=filename,
                mime=mime,
                source=source,
                **contents,
                source_description=optional(a.get("body"), "Source description"),
                created_at=self.now(),
                received_at=self.now(),
                bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                uploaded=True,
                identifiers=[],
            )
            self.state["uploads"][did] = dict(document=d, content_base64=encoded)
            self.documents[did] = d
            self.state["visible"].append(did)
            result = record(
                "items",
                "ITEM",
                dict(
                    kind="document",
                    source_id=did,
                    title=title,
                    body="",
                    collection_id=collection,
                    review_state="Unreviewed",
                    event_date="",
                    refs=[],
                    archived=False,
                ),
            )
        else:
            raise Invalid("Unknown workspace operation.")
        self.event(op, cid, workspace_record=result)
        return dict(claim_id=cid, record=copy.deepcopy(result))

    def _act(self, a: dict) -> dict:
        op = a.get("op")
        if op == "wait_for_incoming":
            return dict(updates=incoming.wait_for_next(self))
        if op == "check_updates":
            count = self.updates()
            self.event(op, None, updates=count)
            return dict(updates=count)
        if op == "review_document":
            did = text(a.get("document_id"), "Document ID", 100)
            doc = self.document(did)
            if did not in self.state["reviewed"]:
                self.state["reviewed"].append(did)
                self.event(op, doc["claim_id"], document_id=did)
            return dict(reviewed=did)
        c = self.state["claims"].get(a.get("claim_id"))
        if c is None or c.get("historical"):
            raise Invalid("Select one of your assigned current claims.")
        cid = c["id"]
        if isinstance(op, str) and op.startswith("workspace_"):
            return self.workspace_act(c, a)
        if op == "retry_persona_reply":
            request_id = text(a.get("request_id"), "Request ID", 100)
            job = next((j for j in self.state.get("persona_requests", [])
                        if j["request_id"] == request_id and j["claim_id"] == cid), None)
            if job is None or job["status"] != "incomplete":
                raise Invalid("Only an unavailable reply can be retried.")
            if any(m.get("direction") == "in" and m.get("reply_to") == request_id
                   for m in self.state["messages"]):
                raise Invalid("This request already received a reply.")
            from .personas import MAX_PENDING_REQUESTS
            if sum(j["status"] in ("queued", "running")
                   for j in self.state["persona_requests"]) >= MAX_PENDING_REQUESTS:
                raise Invalid("Too many replies are pending. Collect replies before retrying.")
            job["status"] = "queued"
            self.event("persona_reply_retry_requested", cid, request_id=request_id)
            return dict(request_id=request_id)
        if op == "note":
            note, refs = text(a.get("note"), "Work note"), self.refs(
                a.get("refs", []), False
            )
            c["notes"].append(dict(body=note, refs=refs, at=self.now()))
            self.event(op, cid, note=note, refs=refs)
        elif op == "link_claim":
            target = a.get("target")
            if target not in self.state["claims"] or target == cid:
                raise Invalid("Select a different current or historical claim.")
            reason = text(a.get("reason"), "Relationship basis")
            c["linked_claims"] = [
                x for x in c["linked_claims"] if x["id"] != target
            ] + [dict(id=target, reason=reason)]
            self.event(op, cid, target=target, reason=reason)
        elif op == "reconcile_item":
            row = next(
                (x for x in c.get("loss_schedule", []) if x["id"] == a.get("item_id")),
                None,
            )
            if row is None:
                raise Invalid("Select an item in this claim's submitted loss schedule.")
            choices = {
                "receipt_status": (
                    "Unchecked",
                    "Authenticated",
                    "Disputed",
                    "Not applicable",
                ),
                "ownership_status": ("Unverified", "Supported", "Disputed"),
                "refund_status": ("Unverified", "None recorded", "Partial", "Full"),
                "chronology_status": ("Unverified", "Compatible", "Conflicting"),
                "loss_status": ("Unverified", "Supported", "Disputed"),
            }
            values = {}
            for field, allowed in choices.items():
                if a.get(field) not in allowed:
                    raise Invalid("Select a valid " + field.replace("_", " ") + ".")
                values[field] = a[field]
            if row.get("packing_review"):
                if self.scenario["rules"].get("structured_settlement"):
                    packing = a.get("packing_basis", "")
                    if not isinstance(packing, str) or len(packing) > 6000:
                        raise Invalid(
                            "Packing evidence must be text of at most 6000 characters."
                        )
                    values["packing_basis"] = packing
                else:
                    options = (
                        "Unresolved",
                        "Customer account; no independent inventory",
                        "Witness account and contextual image; no complete inventory",
                        "Independent contents inventory",
                        "Contrary source record",
                    )
                    if a.get("packing_basis") not in options:
                        raise Invalid(
                            "Select the source basis for packing, separately from your loss inference."
                        )
                    values["packing_basis"] = a["packing_basis"]
            if row.get("service_review"):
                if (
                    a.get("service_chronology_status")
                    not in choices["chronology_status"]
                ):
                    raise Invalid(
                        "Compare the submitted service dates with the identified service records."
                    )
                values["service_chronology_status"] = a["service_chronology_status"]
            amount = a.get("refund_amount")
            refund = cents(amount) if amount not in (None, "") else None
            if refund is not None and refund > row["claimed_cents"]:
                raise Invalid("The recorded refund cannot exceed this purchase amount.")
            if values["refund_status"] in ("Partial", "Full"):
                if refund is None or refund <= 0:
                    raise Invalid("Record the source-supported refund amount.")
                if values["refund_status"] == "Full" and refund != row["claimed_cents"]:
                    raise Invalid(
                        "A full refund must match the submitted purchase amount."
                    )
                if (
                    values["refund_status"] == "Partial"
                    and refund >= row["claimed_cents"]
                ):
                    raise Invalid(
                        "A partial refund must be less than the purchase amount."
                    )
            if values["refund_status"] == "None recorded" and refund != 0:
                raise Invalid(
                    "Use zero for no recorded refund, or leave it unverified."
                )
            if values["refund_status"] == "Unverified" and refund is not None:
                raise Invalid("An unverified refund amount must remain blank.")
            record = dict(
                item_id=row["id"],
                **values,
                refund_cents=refund,
                refs=self.refs(a.get("refs", [])),
                note=text(a.get("note"), "Item finding and limits"),
                updated_at=self.now(),
            )
            if "evidence_details" in a:
                details = a["evidence_details"]
                fields = {"purchase", "refund", "ownership_loss"}
                if not isinstance(details, dict) or details.keys() - fields or any(
                    not isinstance(value, str) or len(value) > 320
                    for value in details.values()
                ):
                    raise Invalid("Use at most 320 characters for each evidence detail.")
                details = {
                    key: value.strip() for key, value in details.items() if value.strip()
                }
            else:
                previous = c.get("reconciliation", {}).get(row["id"], {})
                details = previous.get("evidence_details")
            if details:
                record["evidence_details"] = details
            c.setdefault("reconciliation", {})[row["id"]] = record
            self.event(op, cid, reconciliation=record)
        elif op == "assessment":
            if a.get("coverage") not in COVERAGES or (
                a.get("coverage") == "Partially covered"
                and not self.scenario["rules"].get("structured_settlement")
            ):
                raise Invalid("Select a coverage conclusion.")
            lines = a.get("lines")
            minimum = 0 if a["coverage"] == "Undetermined" else 1
            if not isinstance(lines, list) or not minimum <= len(lines) <= 20:
                raise Invalid(
                    "Enter up to twenty assessment lines; a resolved conclusion needs at least one line."
                )
            items = [
                dict(
                    description=text(x.get("description"), "Line description", 300),
                    amount_cents=cents(x.get("amount")),
                )
                for x in lines
            ]
            version = (
                max(
                    [x.get("assessment_version", 0) for x in c["approvals"]]
                    + [c["assessment"]["version"] if c["assessment"] else 0]
                )
                + 1
            )
            findings = {}
            supplied = a.get("findings", {})
            fields = {
                x["id"]: x
                for x in self.scenario["rules"].get("assessment_findings", [])
            }
            if not isinstance(supplied, dict) or set(supplied) - set(fields):
                raise Invalid(
                    "Decision findings must use the configured assessment fields."
                )
            for key, entry in supplied.items():
                field = fields[key]
                if not isinstance(entry, dict):
                    raise Invalid(
                        "Each decision finding needs a value and received source references."
                    )
                value = (
                    cents(entry.get("value"))
                    if field["kind"] == "money"
                    else entry.get("value")
                )
                if field["kind"] == "choice" and value not in field["options"]:
                    raise Invalid("Select a valid decision finding.")
                findings[key] = dict(
                    value=value, refs=self.refs(entry.get("refs", []), required=False)
                )
            structured = (
                self.structured_assessment(c, a, items)
                if self.scenario["rules"].get("structured_settlement")
                else {}
            )
            assessment = dict(
                version=version,
                loss_cents=(
                    None
                    if a["coverage"] == "Undetermined"
                    else sum(x["amount_cents"] for x in items)
                ),
                lines=items,
                coverage=a["coverage"],
                policy_version=text(a.get("policy_version"), "Policy edition", 100),
                clause=text(a.get("clause"), "Coverage clause", 100),
                refs=self.refs(
                    a.get("refs", []),
                    required=not (
                        any(entry["refs"] for entry in findings.values())
                        or any(
                            g["refs"] for g in structured.get("occurrence_groups", [])
                        )
                        or any(
                            f["supports"] or f["challenges"]
                            for f in structured.get("analysis", [])
                        )
                    ),
                ),
                note=text(a.get("note"), "Assessment basis"),
                at=self.now(),
            )
            if fields:
                assessment["findings"] = findings
            if structured:
                assessment.update(structured)
                used = assessment_sources(assessment)
                successors = self.source_successors(used)
                if successors:
                    raise Invalid(
                        "A linked source has a newer received version. Link the current version before saving."
                    )
                assessment["source_successors"] = sorted(successors)
            for old in c["approvals"]:
                if old["status"] in ("Approved", "Pending"):
                    old["status"] = "Superseded"
            self.state["pending"] = [
                p
                for p in self.state["pending"]
                if not (p["type"] == "approval" and p["claim_id"] == cid)
            ]
            c.update(assessment=assessment, decision=None, status="Open")
            if c.get("decision_review"):
                c["decision_review"]["status"] = "Superseded"
            self.event(op, cid, assessment=assessment)
        elif op == "approval":
            assessment, f = c.get("assessment"), self.finances(c)
            if (
                not assessment
                or assessment["coverage"] not in ("Covered", "Partially covered")
                or not self.assessment_current(c)
            ):
                raise Invalid(
                    "A current covered or partially covered assessment is required."
                )
            amount = cents(a.get("amount"))
            if amount <= 0 or amount != f["remaining_cents"]:
                raise Invalid(
                    "Request the unpaid balance after cleared and processing payments."
                )
            if any(
                x["assessment_version"] == assessment["version"]
                and x["status"] in ("Approved", "Pending")
                for x in c["approvals"]
            ):
                raise Invalid("Current authority already exists or is awaiting review.")
            authority = (
                "Adjuster"
                if f["net_cents"] <= self.scenario["rules"]["adjuster_authority_cents"]
                else "Supervisor"
            )
            approval = dict(
                id=f"APR-{cid}-{len(c['approvals'])+1}",
                amount_cents=amount,
                cumulative_cents=f["net_cents"],
                assessment_version=assessment["version"],
                authority=authority,
                status="Approved" if authority == "Adjuster" else "Pending",
                requested_at=self.now(),
                refs=assessment["refs"],
            )
            c["approvals"].append(approval)
            if authority == "Supervisor":
                self.state["pending"].append(
                    dict(type="approval", claim_id=cid, id=approval["id"])
                )
            self.event(op, cid, approval=approval)
        elif op == "payment":
            review_requirement = self.scenario.get(
                "decision_review_requirements", {}
            ).get(cid, {})
            if review_requirement.get("before_payment"):
                review, assessment = (
                    c.get("decision_review") or {},
                    c.get("assessment") or {},
                )
                if (
                    review.get("status") != "Approved"
                    or not self.assessment_current(c)
                    or review.get("assessment_version") != assessment.get("version")
                    or review.get("assessment") != assessment
                ):
                    raise Invalid(
                        "Obtain decision review for the current saved assessment before payment."
                    )
            required = list(self.scenario.get("payment_requirements", {}).get(cid, []))
            if any(x["status"] == "Returned" for x in c["payments"]):
                required += (
                    self.scenario.get("payment_behaviors", {})
                    .get(cid, {})
                    .get("retry_requires", [])
                )
            if any(d not in self.state["visible"] for d in required):
                raise Invalid(
                    "Finance verification is outstanding. Obtain the required source record before an instruction or retry."
                )
            p = next(
                (x for x in c["approvals"] if x["id"] == a.get("approval_id")), None
            )
            if not p or p["status"] != "Approved":
                raise Invalid("Select an approved authority record.")
            if (
                not c["assessment"]
                or c["assessment"]["version"] != p["assessment_version"]
                or not self.assessment_current(c)
            ):
                raise Invalid("Authority belongs to a superseded assessment.")
            if p["amount_cents"] != cents(a.get("amount")):
                raise Invalid("Payment must match the approved incremental amount.")
            if any(
                x.get("approval_id") == p["id"]
                and x["status"] in ("Processing", "Succeeded")
                for x in c["payments"]
            ):
                raise Invalid("This approved amount is already processing or settled.")
            if self.finances(c)["remaining_cents"] != p["amount_cents"]:
                raise Invalid(
                    "Reconcile existing transactions before another instruction."
                )
            payment = dict(
                id=f"PAY-{cid}-{len(c['payments'])+1}",
                approval_id=p["id"],
                amount_cents=p["amount_cents"],
                payee=c["insured"],
                status="Processing",
                issued_at=self.now(),
            )
            c["payments"].append(payment)
            self.state["pending"].append(
                dict(type="payment", claim_id=cid, id=payment["id"])
            )
            self.event(op, cid, payment=payment)
        elif op == "message":
            channel, to = a.get("channel"), text(a.get("to"), "Recipient", 200).lower()
            submit_assessment = a.get("submit_assessment", False)
            if type(submit_assessment) is not bool:
                raise Invalid("Assessment submission must be a true or false choice.")
            contact = next(
                (
                    x
                    for x in self.available_contacts()
                    if x["address"].lower() == to and x["channel"] == channel
                ),
                None,
            )
            if contact is None:
                raise Invalid("Select a recipient from the company contact directory.")
            if submit_assessment:
                reviewer = (
                    self.scenario.get("decision_review_requirements", {})
                    .get(cid, {})
                    .get("reviewer")
                )
                if not isinstance(reviewer, str) or to != reviewer.lower():
                    raise Invalid(
                        "Submit the assessment only to the assigned reviewer."
                    )
                if not c.get("assessment") or not self.assessment_current(c):
                    raise Invalid(
                        "Save a current assessment before submitting it for review."
                    )
            kind = a.get("kind", "Correspondence")
            if kind not in (
                "Correspondence",
                "Evidence request",
                "Customer notice",
                "Internal coordination",
            ):
                raise Invalid("Select a message category.")
            notice_version = a.get("assessment_notice_version")
            notice_review_seq = None
            if notice_version is not None:
                assessment = c.get("assessment") or {}
                if kind != "Customer notice" or to != c["customer_email"].lower():
                    raise Invalid(
                        "Send an itemised assessment only to this claim's customer."
                    )
                if (
                    type(notice_version) is not int
                    or notice_version != assessment.get("version")
                    or assessment.get("coverage") == "Undetermined"
                    or not assessment.get("occurrence_groups")
                    or not self.assessment_current(c)
                ):
                    raise Invalid(
                        "Select the current itemised assessment for this notice."
                    )
                review = c.get("decision_review") or {}
                if (
                    review.get("status") == "Approved"
                    and review.get("assessment") == assessment
                ):
                    notice_review_seq = review.get("approved_seq")
            reply_to = a.get("reply_to") or None
            if reply_to and not any(
                m["id"] == reply_to and m["claim_id"] == cid
                for m in self.state["messages"]
            ):
                raise Invalid("Reply to a message in this case.")
            task = None
            if a.get("workspace_task"):
                task = next(
                    (
                        t
                        for t in c["workspace"]["tasks"]
                        if t["id"] == a["workspace_task"]
                    ),
                    None,
                )
                if task is None:
                    raise Invalid("Select a task in this case workspace.")
            forwarded = a.get("forwarded_message_ids", [])
            if (not isinstance(forwarded, list) or len(forwarded) > 3
                or any(not isinstance(ref, str) for ref in forwarded)
                or len(forwarded) != len(set(forwarded))):
                raise Invalid("Select up to three actual case messages to forward.")
            body = text(a.get("body"), "Message")
            for ref in forwarded:
                original = next((m for m in self.state["messages"]
                                 if m["id"] == ref and m["claim_id"] == cid), None)
                if original is None:
                    raise Invalid("Forward an actual message from this case.")
                parent = next((m for m in self.state["messages"]
                               if m["id"] == original.get("reply_to")
                               and m["claim_id"] == cid), None)
                body += ("\n\n--- Forwarded message ---\nFrom: " + original["from"]
                         + "\nDate: " + original["at"] + "\nSubject: "
                         + original["subject"] + "\n\n" + original["body"])
                if parent:
                    body += "\n\nIn reply to:\n" + parent["body"]
            if notice_version is not None:
                body += "\n\n" + self.customer_assessment_statement(c)
            msg = self.message(
                cid,
                channel,
                self.scenario["adjuster"]["email"],
                to,
                text(a.get("subject"), "Subject", 240),
                body,
                "out",
                self.refs(a.get("refs", []), False),
                kind=kind,
                reply_to=reply_to,
            )
            if forwarded:
                msg["forwarded_message_ids"] = list(forwarded)
            if notice_version is not None:
                msg["assessment_notice_version"] = notice_version
            if submit_assessment:
                msg["submit_assessment"] = True
                msg["submitted_assessment_version"] = c["assessment"]["version"]
                msg["submitted_source_refs"] = sorted(
                    ref
                    for ref in assessment_sources(c["assessment"])
                    if self.documents[ref]["claim_id"] == cid
                )
                msg["submitted_correspondence_ids"] = [
                    m["id"] for m in c["assessment"].get("correspondence_snapshots", [])
                ]
            if task:
                task["message_ids"].append(msg["id"])
                task.update(status="Waiting", updated_at=self.now())
            self.event(
                op,
                cid,
                message=msg,
                financials=self.finances(c),
                assessment_current=self.assessment_current(c),
                assessment_version=(
                    c["assessment"]["version"] if c["assessment"] else None
                ),
                **(
                    {"assessment_notice_review_seq": notice_review_seq}
                    if notice_review_seq is not None
                    else {}
                ),
            )
            self.queue_reply(msg)
        elif op == "decision":
            status, reason = a.get("status"), a.get("reason")
            if status not in STATUSES or reason not in REASONS:
                raise Invalid("Select a case status and disposition reason.")
            refs, note = self.refs(a.get("refs", [])), text(
                a.get("note"), "Decision rationale"
            )
            if status == "Closed":
                if any(
                    update.get("material", True) or update.get("requires_response")
                    for update in incoming.pending(self, cid)
                ):
                    raise Invalid(
                        "An announced incoming submission is still outstanding. "
                        "Receive it or wait for the next incoming update before final closure."
                    )
                if incoming.unanswered(self, cid):
                    raise Invalid(
                        "Respond to the received customer challenge before closing "
                        "the claim. Independent complaint review may remain open "
                        "with a recorded handover."
                    )
                f = self.finances(c)
                if not self.assessment_current(c):
                    raise Invalid(
                        "Save a current assessment using the latest received sources before closure."
                    )
                if (
                    f["net_cents"] is None
                    or (
                        c["assessment"].get("structured_settlement")
                        and f["paid_cents"] > f["net_cents"]
                    )
                    or f["processing_cents"]
                    or f["remaining_cents"]
                ):
                    raise Invalid(
                        "Closure needs a resolved assessment and reconciled payments."
                    )
                if not any(
                    m["direction"] == "out"
                    and m["kind"] == "Customer notice"
                    and m["claim_id"] == cid
                    and m["to"] == c["customer_email"]
                    for m in self.state["messages"]
                ):
                    raise Invalid("Record the customer notice before closure.")
                if cid in self.scenario.get("decision_review_requirements", {}):
                    review = c.get("decision_review") or {}
                    if (
                        review.get("status") != "Approved"
                        or review.get("assessment_version")
                        != c["assessment"]["version"]
                        or review.get("assessment") != c["assessment"]
                    ):
                        raise Invalid(
                            "Obtain decision review for the current saved assessment before closure."
                        )
                    if not any(
                        e.get("op") == "message"
                        and e.get("claim_id") == cid
                        and e.get("assessment_version") == c["assessment"]["version"]
                        and e.get("seq", 0) > review.get("approved_seq", 0)
                        and e.get("message", {}).get("kind") == "Customer notice"
                        and e["message"].get("to") == c["customer_email"]
                        for e in self.state["audit"]
                    ):
                        raise Invalid(
                            "Record the current customer notice after decision review before closure."
                        )
            if status in ("Awaiting information", "SIU review"):
                owner = text(a.get("follow_up_owner"), "Follow-up owner", 100)
                due = text(a.get("follow_up_date"), "Follow-up date", 10)
                try:
                    day = datetime.strptime(due, "%Y-%m-%d").date()
                except ValueError:
                    raise Invalid("Use a valid YYYY-MM-DD follow-up date.") from None
                if day < datetime.fromisoformat(self.now()).date():
                    raise Invalid("Follow-up cannot be in the past.")
                c["follow_up"] = dict(
                    owner=owner,
                    date=due,
                    question=text(
                        a.get("open_question"), "Outstanding fact or next action"
                    ),
                )
            else:
                c["follow_up"] = None
            c.update(
                status=status,
                decision=dict(
                    status=status, reason=reason, note=note, refs=refs, at=self.now()
                ),
            )
            self.event(op, cid, decision=c["decision"], follow_up=c["follow_up"])
        else:
            raise Invalid("Unknown claims operation.")
        return dict(claim_id=cid)

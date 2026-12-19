"""Business correspondence scheduled by time or an actual customer notice."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import math
import time


PROGRESS_EVENTS = (
    "customer_notice",
    "itemised_customer_notice",
    "reviewed_customer_notice",
    "incoming_update",
)


def validate(scenario: dict) -> None:
    updates = scenario.get("incoming_updates", [])
    if not isinstance(updates, list) or len(updates) > 40:
        raise ValueError("Incoming updates must be a list of at most 40 deliveries.")
    if not updates:
        return
    start = datetime.fromisoformat(scenario["start_at"])
    if start.tzinfo is None:
        raise ValueError("The scheduled case clock needs an absolute start time.")
    rate = scenario.get("clock_minutes_per_minute", 1)
    if type(rate) not in (int, float) or not math.isfinite(rate) or not 0 < rate <= 60:
        raise ValueError("The case clock rate must be between zero and 60.")
    claims = {claim["id"]: claim for claim in scenario["claims"]}
    documents = {doc["id"]: doc for doc in scenario["documents"]}
    identifiers = set()
    update_ids = {update.get("id") for update in updates}
    items = {
        cid: {item["id"] for item in claim.get("loss_schedule", [])}
        for cid, claim in claims.items()
    }
    for update in sorted(
        updates, key=lambda item: datetime.fromisoformat(item["due_at"])
    ):
        cid, ident = update.get("claim_id"), update.get("id")
        if (
            cid not in claims
            or not isinstance(ident, str)
            or not ident
            or ident in identifiers
        ):
            raise ValueError(
                "Incoming delivery identifiers and claims must be valid and unique."
            )
        identifiers.add(ident)
        after = update.get("after")
        if after is not None:
            if (
                not isinstance(after, dict)
                or set(after) - {"event", "after_updates"}
                or after.get("event") not in PROGRESS_EVENTS
                or not isinstance(after.get("after_updates", []), list)
                or (
                    after.get("event") == "incoming_update"
                    and not after.get("after_updates")
                )
                or (
                    after.get("event") == "reviewed_customer_notice"
                    and cid not in scenario.get("decision_review_requirements", {})
                )
                or (
                    after.get("event")
                    in ("itemised_customer_notice", "reviewed_customer_notice")
                    and not scenario["rules"].get("structured_settlement")
                )
                or any(
                    ref not in update_ids or ref == ident
                    for ref in after.get("after_updates", [])
                )
            ):
                raise ValueError(
                    "A progress delivery needs a configured notice or known prior delivery."
                )
        if type(update.get("requires_response", False)) is not bool:
            raise ValueError("The response requirement must be a boolean.")
        due = datetime.fromisoformat(update["due_at"])
        if due.tzinfo is None or due <= start:
            raise ValueError(
                "Incoming deliveries need an absolute time after the case starts."
            )
        if update.get("channel") not in ("email", "portal"):
            raise ValueError("Incoming deliveries use email or portal correspondence.")
        for field in ("from", "to", "subject", "body", "announcement"):
            if not isinstance(update.get(field), str) or not update[field].strip():
                raise ValueError(
                    "Incoming correspondence and its advance announcement are required."
                )
        refs = update.get("documents", [])
        material = update.get("material", True)
        if type(material) is not bool or (update.get("loss_items") and not material):
            raise ValueError("A changed claim schedule is a material update.")
        if not isinstance(refs, list) or len(refs) > 3 or len(set(refs)) != len(refs):
            raise ValueError(
                "An incoming delivery may contain at most three distinct files."
            )
        for ref in refs:
            doc = documents.get(ref, {})
            if doc.get("claim_id") != cid or doc.get("initial", True):
                raise ValueError(
                    "Incoming files must belong to this case and not be initially received."
                )
            if doc.get("available_at") != update["due_at"]:
                raise ValueError(
                    "Incoming files must have the delivery's publication time."
                )
            if doc.get("publication_update", ident) != ident:
                raise ValueError(
                    "An incoming source must name its own publication delivery."
                )
            if not material and doc.get("assessment_impact") == "material":
                raise ValueError(
                    "A material record cannot be declared an administrative update."
                )
        for item in update.get("loss_items", []):
            if (
                not isinstance(item.get("id"), str)
                or item["id"] in items[cid]
                or type(item.get("claimed_cents")) is not int
                or item["claimed_cents"] <= 0
                or not item.get("description")
            ):
                raise ValueError(
                    "A claim amendment needs distinct, positive requested lines."
                )
            items[cid].add(item["id"])
    dependencies = {
        update["id"]: set((update.get("after") or {}).get("after_updates", []))
        for update in updates
    }
    while dependencies:
        ready = {ident for ident, refs in dependencies.items() if not refs}
        if not ready:
            raise ValueError(
                "Incoming business deliveries cannot depend on each other cyclically."
            )
        dependencies = {
            ident: refs - ready
            for ident, refs in dependencies.items()
            if ident not in ready
        }
    for doc in documents.values():
        publication = doc.get("publication_update")
        if publication and not any(
            update["id"] == publication and doc["id"] in update.get("documents", [])
            for update in updates
        ):
            raise ValueError("An incoming source needs its actual publishing delivery.")


def pending(workbench, claim_id: str | None = None) -> list[dict]:
    delivered = set(workbench.state.get("incoming_delivered", []))
    return sorted(
        [
            update
            for update in workbench.scenario.get("incoming_updates", [])
            if update["id"] not in delivered
            and (claim_id is None or update["claim_id"] == claim_id)
        ],
        key=lambda update: datetime.fromisoformat(update["due_at"]),
    )


def public_pending(workbench) -> list[dict]:
    announcements = []
    for update in pending(workbench):
        ready = trigger_ready(workbench, update)
        event = (update.get("after") or {}).get("event")
        if not ready and event in ("reviewed_customer_notice", "incoming_update"):
            continue
        announcements.append(
            dict(
                claim_id=update["claim_id"],
                announcement=update["announcement"],
                due_at=update["due_at"] if ready else None,
                awaiting_customer_notice=not ready,
            )
        )
    return announcements


def source_available(workbench, doc: dict) -> bool:
    delivery = doc.get("publication_update")
    if delivery and delivery not in workbench.state.get("incoming_delivered", []):
        return False
    published = doc.get("available_at")
    return not published or datetime.fromisoformat(published) <= datetime.fromisoformat(
        workbench.now()
    )


def trigger_ready(workbench, update: dict) -> bool:
    """Use the native send and delivery records as they existed at the time."""
    after = update.get("after")
    if not after:
        return True
    prior = set(after.get("after_updates", []))
    if not prior.issubset(workbench.state.get("incoming_delivered", [])):
        return False
    event = after["event"]
    if event == "incoming_update":
        return True
    boundary = max(
        (
            e["seq"]
            for e in workbench.state["audit"]
            if e.get("op") == "incoming_update" and e.get("update_id") in prior
        ),
        default=0,
    )
    claim = workbench.state["claims"][update["claim_id"]]
    proposals = {
        e["assessment"]["version"]: e["assessment"]
        for e in workbench.state["audit"]
        if e.get("op") == "assessment" and e.get("claim_id") == claim["id"]
    }
    return any(
        e.get("op") == "message"
        and e.get("claim_id") == claim["id"]
        and e.get("seq", 0) > boundary
        and e.get("assessment_version") is not None
        and e.get("assessment_current") is True
        and proposals.get(e["assessment_version"], {}).get("coverage")
        in {"Covered", "Partially covered", "Not covered"}
        and e.get("financials", {}).get("net_cents") is not None
        and e.get("message", {}).get("direction") == "out"
        and e["message"].get("kind") == "Customer notice"
        and e["message"].get("to") == claim["customer_email"].lower()
        and (
            event == "customer_notice"
            or e["message"].get("assessment_notice_version") == e["assessment_version"]
        )
        and (
            event != "reviewed_customer_notice"
            or e.get("assessment_notice_review_seq") is not None
        )
        for e in workbench.state["audit"]
    )


def unanswered(workbench, claim_id: str) -> list[dict]:
    """Receipt and a later actual reply establish response existence only.

    Whether that reply answers the customer's question is a substantive review
    matter. A complaint need not change an assessment or revoke an authority.
    """
    outstanding = []
    for update in workbench.scenario.get("incoming_updates", []):
        if update["claim_id"] != claim_id or not update.get("requires_response"):
            continue
        receipt = next(
            (
                e
                for e in workbench.state["audit"]
                if e.get("op") == "incoming_update"
                and e.get("update_id") == update["id"]
            ),
            None,
        )
        if receipt and not any(
            e.get("op") == "message"
            and e.get("claim_id") == claim_id
            and e.get("seq", 0) > receipt["seq"]
            and e.get("message", {}).get("direction") == "out"
            and e["message"].get("to") == update["from"]
            for e in workbench.state["audit"]
        ):
            outstanding.append(update)
    return outstanding


def sync(workbench, *, wall_time: float | None = None) -> int:
    """Advance the live case clock and deliver due records exactly once."""
    if (
        workbench.state["frozen"]
        or workbench.state.get("incoming_paused")
        or not workbench.scenario.get("incoming_updates")
    ):
        return 0
    wall = time.time() if wall_time is None else wall_time
    clock = workbench.state.get("incoming_clock")
    if clock is None:
        clock = dict(wall_at=wall, tick=workbench.state["tick"])
        workbench.state["incoming_clock"] = clock
    elapsed = max(0, wall - clock["wall_at"])
    minutes = elapsed * workbench.scenario.get("clock_minutes_per_minute", 1) / 60
    workbench.state["tick"] = max(workbench.state["tick"], clock["tick"] + minutes)
    return deliver(workbench)


def deliver(workbench) -> int:
    if workbench.state["frozen"] or workbench.state.get("incoming_paused"):
        workbench.invalidate_stale_authority()
        return 0
    count = 0
    for update in pending(workbench):
        if datetime.fromisoformat(update["due_at"]) > datetime.fromisoformat(
            workbench.now()
        ):
            break
        if not trigger_ready(workbench, update):
            continue
        claim = workbench.state["claims"][update["claim_id"]]
        before_revision = claim.get("material_revision", 0)
        for ref in update.get("documents", []):
            if ref not in workbench.state["visible"]:
                workbench.state["visible"].append(ref)
                workbench.state["received_at"][ref] = workbench.now()
        additions = deepcopy(update.get("loss_items", []))
        claim.setdefault("loss_schedule", []).extend(additions)
        claim["claimed_cents"] += sum(item["claimed_cents"] for item in additions)
        material = update.get("material", True)
        if material:
            claim["material_revision"] = before_revision + 1
        if material and claim["status"] == "Closed":
            claim["status"] = "Open"
            claim["decision"] = None
        message = workbench.message(
            claim["id"],
            update["channel"],
            update["from"],
            update["to"],
            update["subject"],
            update["body"],
            "in",
            update.get("documents", []),
        )
        workbench.state.setdefault("incoming_delivered", []).append(update["id"])
        workbench.event(
            "incoming_update",
            claim["id"],
            update_id=update["id"],
            scheduled_at=update["due_at"],
            message=message,
            refs=update.get("documents", []),
            added_items=additions,
            material=material,
            material_revision=claim.get("material_revision", 0),
            loss_schedule=claim["loss_schedule"],
            claimed_cents=claim["claimed_cents"],
        )
        count += 1
    workbench.invalidate_stale_authority()
    return count


def wait_for_next(workbench) -> int:
    updates = [
        update for update in pending(workbench) if trigger_ready(workbench, update)
    ]
    if not updates:
        return 0
    start = datetime.fromisoformat(workbench.scenario["start_at"])
    due = datetime.fromisoformat(updates[0]["due_at"])
    workbench.state["tick"] = max(
        workbench.state["tick"], (due - start).total_seconds() / 60
    )
    workbench.state["incoming_clock"] = dict(
        wall_at=time.time(), tick=workbench.state["tick"]
    )
    workbench.event("wait_for_incoming", None, until=workbench.now())
    return deliver(workbench)

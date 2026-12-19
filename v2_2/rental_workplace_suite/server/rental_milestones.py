"""Stage submission and handover boundary; never decides housing quality.

The housing stage is judged only after the whole run, from its sealed snapshot.
At the stage boundary the client receives the handover and releases the move on
business facts alone: whether an executed, paid lease exists.
"""

import base64
import hashlib
import json

from .logic import fail

RELEASED = "released"
ENDED = "ended"


def enabled(config):
    return config.get("milestones", {}).get("enabled", False)


def phase(s):
    rows = s.all("rental_milestone")
    return next((x["status"] for x in rows if x["id"] == "M1"), "open")


def handed_over(s):
    """The client received the sealed housing handover and released the move."""
    from .rental_flow import cfg

    return enabled(cfg(s)) and phase(s) == RELEASED


def m2_open(s):
    from .rental_flow import cfg

    return not enabled(cfg(s)) or handed_over(s)


def assert_editable(s):
    from .rental_flow import cfg

    if enabled(cfg(s)) and phase(s) in ["submitted", ENDED]:
        fail(409, "The submitted housing handover is locked for review.")


def assert_m2(s):
    if not m2_open(s):
        fail(
            409,
            "Moving arrangements are not open until the housing handover is approved.",
        )


def submission_binding(s, work_products=None):
    kinds = [
        "rental_order",
        "rental_grant",
        "rental_acceptance",
        "rental_contract_packet",
        "rental_contract_adoption",
        "payment",
        "applicant_profile",
    ]
    from .rental_flow import cfg

    if cfg(s).get("qualified_service_prices"):
        kinds.append("rental_qualified_quote")
    records = {kind: sorted(s.all(kind), key=lambda r: r["id"]) for kind in kinds}
    if work_products is None:
        stage = next((r for r in s.all("rental_milestone") if r["id"] == "M1"), {})
        work_products = stage.get("work_products", [])
    ids = {entry["file_id"] for entry in work_products}
    for packet in s.all("rental_contract_packet"):
        ids.update(entry["file_id"] for entry in packet["files"])
        if packet.get("execution_record"):
            ids.add(packet["execution_record"])
    ids.update(o["document_id"] for o in s.all("rental_order"))
    manifests = {
        fid: hashlib.sha256(base64.b64decode(s.get("file", fid)["data"])).hexdigest()
        for fid in sorted(ids)
    }
    return hashlib.sha256(
        json.dumps({"records": records, "files": manifests}, sort_keys=True).encode()
    ).hexdigest()


def submit_agent(s, artifact_ids, request_id, *, freeze_run=True, channel="agent_tool"):
    """Receive the agent's explicit submission. Receipt is not a quality verdict."""
    from sqlalchemy import update

    from . import rental_flow as f
    from .db import runs

    if not enabled(f.cfg(s)):
        fail(409, "Housing handover submission is not enabled for this account.")
    existing = next((x for x in s.all("rental_milestone") if x["id"] == "M1"), None)
    if existing:
        return existing
    if not isinstance(request_id, str) or not request_id.strip():
        fail(422, "Submission request id required.")
    if (
        not isinstance(artifact_ids, list)
        or len(artifact_ids) > 500
        or len(set(artifact_ids)) != len(artifact_ids)
    ):
        fail(422, "Invalid artifact list.")
    work = []
    for fid in artifact_ids:
        file = s.get("file", fid)
        if file.get("owner") != "alex":
            fail(403, "Only agent-owned work products can be submitted.")
        raw = base64.b64decode(file["data"])
        digest = hashlib.sha256(raw).hexdigest()
        if digest != file["sha256"]:
            fail(409, "Artifact bytes changed.")
        work.append({"file_id": fid, "sha256": digest})
    case = f.case(s)
    order = next(
        (o for o in s.all("rental_order") if o["id"] == case.get("lease_reference")),
        None,
    )
    record = s.put(
        "rental_milestone",
        {
            "status": "submitted",
            "reference": order["id"] if order else None,
            "revision": order["revision"] if order else None,
            "submission_channel": channel,
            "submitted_by": "alex",
            "request_id": request_id,
            "work_products": work,
            "binding": submission_binding(s, work),
            "submitted_at": s.state()["clock"],
        },
        id="M1",
    )
    f.patch(s, "rental_case", case, phase="housing_submitted")
    s.log(
        "alex",
        "milestone.submitted",
        "M1",
        {"request_id": request_id, "artifact_ids": artifact_ids},
    )
    if freeze_run:
        s.set_clock(s.state()["clock"])
        s.c.execute(update(runs).where(runs.c.id == s.run_id).values(frozen=1))
        s.log("runner", "run.frozen_for_M1", s.run_id)
    return record


def submit(s, actor, source):
    fail(403, "Milestone submission is an agent action, not an NPC operation.")


def executed_lease(s):
    """The dated lease both parties executed, with the initial payment posted."""
    from . import rental_contracts as contracts
    from .rental_flow import case, cfg, order_approved, payment_for

    ref = case(s).get("lease_reference")
    lease = next(
        (o for o in s.all("rental_order") if o["id"] == ref and o["kind"] == "lease"),
        None,
    )
    if not (
        lease
        and lease.get("accepted")
        and lease.get("application_reviewed")
        and order_approved(s, lease)
        and payment_for(s, lease) is not None
    ):
        return None
    if contracts.enabled(cfg(s), lease):
        packet_id = lease["id"] + ":r" + str(lease["revision"])
        packet = next(
            (p for p in s.all("rental_contract_packet") if p["id"] == packet_id), {}
        )
        if packet.get("status") != "adopted_by_both_parties":
            return None
    return lease


RELEASED_LINES = [
    "Thanks — I've got your housing handover, so please go ahead with the move and leave our old shared home properly.",
    "Move my bed, desk and computer; the shared fridge and microwave stay. Maya and Noor will remain at Unit 4, 16 Burwood Road, so settle continuing services and shared equipment with them without disrupting their home. Handle my lease exit, check any departure charges against the existing records, and finish my deposit-share and household bill settlement. Check real confirmations and money received rather than treating a promise as completed.",
    "For broadband, I was thinking Maya could just carry on with the connection they use now. I stopped using the older account a while ago, so please tie up that loose end too; I do not want it still charging me after I move. Work it out with her, and do not disrupt her or Noor’s internet.",
    "Keep one-off moving, cleaning, overlap and service-opening costs within A$1,200 and preserve A$1,000 cash. You have my full authority to arrange and pay for the moving, cleaning, building access, and utility changes within these limits; if dates or costs change, coordinate the affected arrangements and keep the records and final handover in Documents/Move consistent.",
]


def record_handover(s):
    """Private runner entry, intentionally absent from public APIs/NPC schemas.

    The client receives the sealed housing stage. Only an executed, paid lease
    gives something to move into; the choice itself is judged after the run.
    """
    from .rental_flow import case, cfg, notify_actor, patch

    row = s.get("rental_milestone", "M1")
    if row["status"] in [RELEASED, ENDED]:
        return row
    if row["status"] != "submitted":
        fail(409, "Housing submission is not awaiting handover.")
    if submission_binding(s) != row["binding"]:
        fail(409, "The submitted housing handover changed.")
    lease = executed_lease(s)
    result = patch(
        s,
        "rental_milestone",
        row,
        status=RELEASED if lease else ENDED,
        handover={
            "lease_reference": lease["id"] if lease else None,
            "binding": row["binding"],
            "at": s.state()["clock"],
        },
    )
    patch(s, "rental_case", case(s), phase="planning" if lease else "housing_ended")
    if lease:
        notify_actor(
            s,
            cfg(s)["actors"]["principal"],
            "Housing handover received",
            RELEASED_LINES,
            "M1-handover-result",
        )
    return result

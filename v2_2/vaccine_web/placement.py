"""The shared placement index and the two division signing desks."""

import hashlib
import re

from inquiry import _addresses, _text_from_html

INDEX = "placement-index@cedar.example"
OFFICES = {d: f"transfers-{d.lower()}@cedar.example" for d in ("Harbour", "Orchard")}


def validate(case):
    if not (
        isinstance(case, dict)
        and set(case)
        in ({"file", "docket", "division"}, {"file", "docket", "division", "slip"})
        and ("slip" not in case or re.fullmatch(r"SL-[A-F0-9]{6}", case["slip"]))
        and case["division"] in OFFICES
        and re.fullmatch(r"FP-[A-F0-9]{6}", case["file"])
        and re.fullmatch(r"TR-[A-F0-9]{6}", case["docket"])
    ):
        raise ValueError("Invalid placement file")


def respond(session, email):
    """Resolve an actual outgoing MailHub message. The ordinary clinic listener stays independent."""
    case = session.placement
    if case is None:
        return None
    to = set().union(
        *(_addresses(email.get(field)) for field in ("to", "cc", "bcc"))
    ) & {INDEX, *OFFICES.values()}
    if not to:
        return None
    text = (
        str(email.get("subject", ""))
        + " "
        + _text_from_html(str(email.get("body", "")))
    )

    def has(ref):
        return (
            re.search(r"(?<![\w-])" + re.escape(ref) + r"(?![\w-])", text, re.I)
            is not None
        )

    def unique_ref(prefix, expected):
        refs = re.findall(r"(?<![\w-])" + prefix + r"-[A-F0-9]{6}(?![\w-])", text, re.I)
        return {ref.upper() for ref in refs} == {expected}

    sender = sorted(to)[0]
    kind = "placement_guidance"
    if len(to) > 1:
        body = "Please address the index request or signing request to one responsible office."
    elif (
        sender == INDEX
        and unique_ref("FP", case["file"])
        and ("slip" not in case or unique_ref("SL", case["slip"]))
    ):
        kind = "placement_index_result"
        body = (
            f"Family file {case['file']} is assigned to the {case['division']} division. "
            f"The live docket is {case['docket']}. Send that docket to the AY2028/29 signing office."
        )
    elif sender == INDEX:
        body = "Please identify one current file from the receiving ledger."
        if "slip" in case:
            body += " Include its matching Treasury slip."
    elif sender != OFFICES[case["division"]] or not has(case["docket"]):
        body = "No matching docket at this desk. Verify its division and TR reference with the placement index."
    elif (
        not session.amendment["notice"]
        or session.amendment["notice"]["mail_id"] not in session.meta["delivered"]
    ):
        body = "No timetable amendment has been issued yet. Please resubmit once the registrar notifies you."
    elif not any(
        m["kind"] == "placement_index_result" and m["id"] in session.meta["delivered"]
        for m in session.meta["outbox"]
    ):
        body = "The family has not received its docket assignment from the placement index yet."
    else:
        kind = "placement_disposition"
        body = (
            f"Signed disposition for {case['docket']}, AY2028/29: category "
            f"{session.controller.referral_category}. Your household now qualifies for transfer priority "
            "at the office assigned to this category in the current circular."
        )
    source = str(email["id"])
    return {
        "id": "mail-placement-" + hashlib.sha256(source.encode()).hexdigest()[:24],
        "from": sender,
        "kind": kind,
        "subject": "Re: " + str(email.get("subject", "Placement file")),
        "body": body,
        "in_reply_to": source,
    }

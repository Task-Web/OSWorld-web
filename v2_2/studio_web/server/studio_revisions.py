"""Register a delivered client revision request against a Studio project."""

from copy import deepcopy
from datetime import datetime
import re


IDS = (
    "event_id",
    "project_id",
    "revision_id",
    "source_message_id",
    "request_message_id",
    "thread_id",
)
MESSAGE = ("sender", "sender_email", "subject", "body")
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


class RevisionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def request_revision(state, request):
    if not isinstance(request, dict) or set(request) != set(
        IDS + MESSAGE + ("actual_delivered_at",)
    ):
        raise RevisionError("A delivered client revision request is required")
    if any(
        not isinstance(request[key], str) or not SAFE_ID.fullmatch(request[key])
        for key in IDS
    ):
        raise RevisionError("Invalid revision or message identifier")
    if (
        any(not isinstance(request[key], str) for key in MESSAGE)
        or not request["body"].strip()
    ):
        raise RevisionError("The delivered client's message is required")
    delivered = request["actual_delivered_at"]
    try:
        if datetime.fromisoformat(delivered.replace("Z", "+00:00")).utcoffset() is None:
            raise ValueError()
    except (AttributeError, TypeError, ValueError):
        raise RevisionError("A delivery timestamp with timezone is required") from None

    project = next(
        (
            row
            for row in state.get("projects", [])
            if row.get("id") == request["project_id"]
        ),
        None,
    )
    if not project or project.get("deleted") or project.get("archived"):
        raise RevisionError("Project not found in this workspace", 404)
    email = str(project.get("client_email") or "").strip().casefold()
    if not email or request["sender_email"].strip().casefold() != email:
        raise RevisionError(
            "The revision request must come from the project client", 403
        )

    receipt = {key: request[key] for key in IDS}
    receipt.update(
        requested_at=delivered,
        actual_delivered_at=delivered,
        status="changes_requested",
        previous_delivery_approved=False,
    )
    message_id = "MAIL-" + request["request_message_id"]
    existing = next(
        (
            row
            for row in state.get("revision_requests", [])
            if row.get("event_id") == request["event_id"]
            or row.get("request_message_id") == request["request_message_id"]
        ),
        None,
    )
    if existing:
        message = next(
            (row for row in state.get("messages", []) if row.get("id") == message_id),
            {},
        )
        if any(
            existing.get(key) != receipt[key] for key in (*IDS, "actual_delivered_at")
        ) or any(message.get(key) != request[key] for key in MESSAGE):
            raise RevisionError(
                "Revision or delivered message already registered differently", 409
            )
        return False

    state.setdefault("revision_requests", []).append(receipt)
    previous = project.get("current_revision")
    if previous:
        project.setdefault("revision_history", []).append(deepcopy(previous))
    project["current_revision"] = {
        "id": request["revision_id"],
        "event_id": request["event_id"],
        "status": "changes_requested",
        "requested_at": delivered,
        "mail_thread_id": request["thread_id"],
        "request_message_id": request["request_message_id"],
    }
    project["stage"] = "Editing"
    state.setdefault("work_items", []).append(
        {
            "id": "RET-" + request["event_id"],
            "project_id": project["id"],
            "title": "Portrait revision",
            "kind": "retouch",
            "status": "open",
            "revision_id": request["revision_id"],
            "created_at": delivered,
            "mail_thread_id": request["thread_id"],
            "request_message_id": request["request_message_id"],
        }
    )
    state.setdefault("messages", []).append(
        {
            "id": message_id,
            "project_id": project["id"],
            "client_id": project.get("client_id"),
            **{key: request[key] for key in MESSAGE},
            "kind": "incoming",
            "read": False,
            "created_at": delivered,
            "native_mail_thread_id": request["thread_id"],
            "native_mail_message_id": request["request_message_id"],
        }
    )
    return True

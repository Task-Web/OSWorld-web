"""Read the public initial workspace input from the pinned companion assets."""

import json
from .campus_support import Bindings, required_path

TEACHER = "eleanor"
IDENTITY = "westbridge-eleanor-v9"


def seed():
    value = json.loads(required_path("TEACHER_SLACK_SEED").read_text())
    teamchat = value.get("data", {}).get("teamchat", {})
    if teamchat.get("currentUser", {}).get("userId") != TEACHER or not isinstance(
        teamchat.get("messages"), dict
    ):
        raise ValueError(
            "The supplied initial workspace is not the teacher public input"
        )
    return value


def colleague_roles(teamchat):
    """Bind declared colleagues to their actual public workspace identity."""
    roles = json.loads(
        Bindings.from_env()
        .material("operator_private/knowledge_ownership.json")
        .read_text()
    )["roles"]
    users = {u["userId"]: u for u in teamchat["users"]}
    return {
        actor: role_id
        for role_id, role in roles.items()
        if (actor := role.get("actor_id", role_id)) != TEACHER
        and actor in users
        and role.get("email")
        and users[actor].get("email", "").casefold() == role["email"].casefold()
    }


def conversation_members(teamchat, conversation_id):
    for rows, key, members in (
        ("channels", "channelId", "members"),
        ("dms", "dmId", "participants"),
    ):
        match = next(
            (row for row in teamchat[rows] if row[key] == conversation_id), None
        )
        if match is not None:
            return match.get(members, [])
    return []

"""Organization-approved Teams apps and per-person installation/pinning."""

import workplace_core.domain as D

CATALOG = [
    {"id": "mail", "name": "Outmail", "description": "Read and send company mail."},
    {
        "id": "spaces",
        "name": "Spaces",
        "description": "Find rooms and manage workplace reservations.",
    },
    {
        "id": "visitors",
        "name": "Visitors",
        "description": "Invite guests and coordinate reception.",
    },
    {
        "id": "expenses",
        "name": "Expenses",
        "description": "Prepare expense reports and manage approvals.",
    },
]


def action(s, actor, kind, d):
    app = d["app"]
    if app not in {r["id"] for r in CATALOG}:
        D.fail(422, "This app is not approved for your organization")
    old = next((r for r in s.all("app_install") if r["id"] == actor + "-" + app), None)
    if kind == "install":
        row = {"owner": actor, "app": app, "installed": True, "pinned": False}
    elif kind in ["pin", "remove"]:
        if not old or not old["installed"]:
            D.fail(409, "Install the app first")
        row = dict(
            old,
            **(
                {"pinned": bool(d.get("pinned"))}
                if kind == "pin"
                else {"installed": False, "pinned": False}
            )
        )
    else:
        D.fail(404, "Unknown app operation")
    result = s.put("app_install", row, id=actor + "-" + app)
    s.log(actor, "apps." + kind, app)
    return result

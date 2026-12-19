"""Configured activity records and authorized business projections."""

from workplace_core import extensions


def current(s):
    return next(iter(s.all("project_case")), None)


def active(s):
    return current(s) is not None


def editors(s):
    return (current(s) or {}).get("editors", [])


def principal(s, name):
    return (current(s) or {}).get("principals", {}).get(name, name)


def stamp(s, value):
    return (
        (current(s) or {}).get("date", s.state()["clock"][:10]) + "T" + value + ":00Z"
    )


def project_view(s, actor):
    case = current(s)
    if not case or actor not in editors(s) + [
        principal(s, n)
        for n in ["facilities", "primary_approver", "secondary_approver", "finance"]
    ]:
        return None
    return {
        k: case[k]
        for k in [
            "id",
            "version",
            "phase",
            "requirement_revision",
            "project_name",
            "budget_cents",
            "guest_start",
            "guest_end",
            "submitted",
            "closures",
            "schedule_revision",
            "programme_entry",
            "handbook_profile",
            "handbook_input_variant",
            "lifecycle_policy",
        ]
        if k in case
    }


def check_confirmation(s, actor, proposal):
    return extensions.invoke("check_confirmation", s, actor, proposal)


def issue_invoice(s):
    return extensions.invoke("issue_invoice", s)

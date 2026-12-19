"""Named visitor routes: one editable record per person, a joint coverage check.

Saving a proposal never checks whether the route solves the task. Historical
company-wide records retain their original interpretation.
"""

import workplace_core.domain as D
import activity_console_web.programme as P
import activity_console_web.project as Q
from workplace_core.submission_policy import time_value


def empty_form(d):
    """No person or route was entered; status/owner metadata is not content."""
    return (
        not d.get("visitor")
        and not d.get("projects")
        and not any(d.get("groups") or [])
        and not any((d.get("group_assignments") or {}).values())
    )


def save(s, actor, d):
    if empty_form(d):
        return {"saved": False, "reason": "empty_form"}
    visitor = d.get("visitor", "")
    if visitor:
        D.require(
            any(
                v["id"] == visitor and actor in [v["owner"], v["host"]]
                for v in s.all("visitor")
            )
        )
    # Anonymous/malformed proposals can still be saved and fail at hand-in.
    id = (
        "visitor-access:" + visitor if visitor else "visitor-access:unassigned:" + actor
    )
    r = s.put(
        "event_access",
        dict(
            scope="visitor",
            visitor=visitor,
            owner=actor,
            projects=d.get("projects", []),
            groups=d.get("groups", []),
            group_assignments=d.get("group_assignments", {}),
            requirement_revision=Q.current(s)["schedule_revision"],
            programme_revision=P.plan(s)["revision"],
            status="pending",
        ),
        id=id,
    )
    s.log(actor, "project.access_requested", r["id"])
    return r


def groups(s):
    """Distinct issued routes; people sharing a route share one escort event."""
    rows = s.all("event_access")
    named = [r for r in rows if r.get("scope") == "visitor" and not empty_form(r)]
    rows = [r for r in rows if r.get("scope") != "visitor" or not empty_form(r)]
    if named:
        rows = named  # Historical single-record answer is superseded, not merged.
    candidates = []
    for r in rows:
        for n, group in enumerate(r.get("groups", [])):
            labels = {str(r.get("group_assignments", {}).get(p, "")) for p in group}
            label = (
                next(iter(labels))
                if len(labels) == 1 and labels <= {"1", "2", "3", "4"}
                else str(n + 1)
            )
            candidates.append((label, tuple(sorted(group)), group))
    result = []
    seen = set()
    for label, key, group in sorted(candidates):
        if key not in seen:
            seen.add(key)
            result.append(group)
    return result

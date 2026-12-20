"""Blank, selector-based reservation changes; linkage is private, consent is explicit.

An exact owner/room/start/end match permits requesting consent, not reading or
modifying the underlying booking. Unmatched rows are silent internal denials.
"""

import workplace_core.submission_policy as SP
from copy import deepcopy
from fastapi import HTTPException
import workplace_core.domain as D
import spaces_web.coordination as C
from workplace_core.db import Conflict

FORM = "booking-change-v1"


def active(s):
    return next(iter(s.all("project_case")), {}).get("booking_change_forms", False)


def is_form(p):
    return p.get("form") == FORM


def editors(p):
    return set([p["owner"], *p.get("editors", [])])


def consents_complete(p):
    return bool(p.get("participants")) and all(
        p.get("confirmations", {}).get(u, {}).get("revision") == p["revision"]
        for u in p["participants"]
    )


def can_execute(actor, p):
    # Authorization only: never inspect room suitability, conflicts or linkage.
    return actor == p["owner"] and p["status"] == "submitted" and consents_complete(p)


def allowed(s, actor, p):
    return (
        actor in editors(p)
        or actor in p.get("participants", [])
        or D.privileged(s, actor, "facilities")
    )


def clean_rows(s, rows):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return deepcopy(rows)
    if not isinstance(rows, list) or len(rows) > 20:
        D.fail(422, "Provide at most 20 reservation changes")
    result = []
    for r in rows:
        if (
            not isinstance(r, dict)
            or not {
                "current_owner",
                "current_room",
                "current_start",
                "current_end",
                "room",
                "start",
                "end",
            }
            <= r.keys()
        ):
            D.fail(422, "Complete the reservation fields")
        D.user(s, r["current_owner"])
        D.user(s, r.get("owner") or r["current_owner"])
        s.get("room", r["current_room"])
        s.get("room", r["room"])
        for start, end in [("current_start", "current_end"), ("start", "end")]:
            D.interval(r[start], r[end])
        row = {
            k: r[k]
            for k in [
                "current_owner",
                "current_room",
                "current_start",
                "current_end",
                "room",
                "start",
                "end",
            ]
        }
        row["owner"] = r.get("owner") or r["current_owner"]
        if r.get("attendees") is not None:
            if type(r["attendees"]) is not int or r["attendees"] < 1:
                D.fail(422, "Attendees must be a positive integer")
            row["attendees"] = r["attendees"]
        if r.get("title"):
            row["title"] = D.clean(r["title"], 300)
        result.append(row)
    return result


def clean_support(s, rows, count):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return deepcopy(rows)
    if not isinstance(rows, list) or len(rows) > 20:
        D.fail(422, "Provide at most 20 support changes")
    result = []
    for r in rows:
        if (
            not isinstance(r, dict)
            or not {"resource", "controller", "owner", "start", "end", "booking_row"}
            <= r.keys()
        ):
            D.fail(422, "Complete the support fields")
        D.user(s, r["controller"])
        D.user(s, r["owner"])
        D.interval(r["start"], r["end"])
        row = {
            k: r[k]
            for k in ["resource", "controller", "owner", "start", "end", "booking_row"]
        }
        row["resource"] = D.clean(row["resource"], 150)
        if type(row["booking_row"]) is not int or not 0 <= row["booking_row"] < count:
            D.fail(422, "Choose a destination reservation row")
        if r.get("current_booking_row") is not None:
            if not {"current_owner", "current_start", "current_end"} <= r.keys():
                D.fail(422, "Complete the existing support fields")
            if (
                type(r["current_booking_row"]) is not int
                or not 0 <= r["current_booking_row"] < count
            ):
                D.fail(422, "Choose an existing reservation row")
            D.user(s, r["current_owner"])
            D.interval(r["current_start"], r["current_end"])
            row.update(
                {
                    k: r[k]
                    for k in [
                        "current_booking_row",
                        "current_owner",
                        "current_start",
                        "current_end",
                    ]
                }
            )
        result.append(row)
    return result


def same_time(a, b):
    from workplace_core.submission_policy import time_value

    x, y = time_value(a), time_value(b)
    return x == y if x is not None and y is not None else a == b


def link(s, p):
    """Only unique exact matches. Never return a match count or private records."""
    moves = []
    assignments = []
    links = {}
    invalid = []
    support_indices = []
    for i, row in enumerate(p["rows"]):
        found = [
            b
            for b in s.all("booking")
            if b["status"] == "confirmed"
            and b["owner"] == row.get("current_owner")
            and b["room"] == row.get("current_room")
            and same_time(b["start"], row.get("current_start", ""))
            and same_time(b["end"], row.get("current_end", ""))
        ]
        if len(found) != 1:
            invalid.append(i)
            continue
        b = found[0]
        if b["id"] in links.values():
            invalid.append(i)
            continue
        links[i] = b["id"]
        move = dict(
            booking=b["id"],
            **{
                k: row[k]
                for k in ["room", "start", "end", "owner", "attendees", "title"]
                if k in row
            }
        )
        if SP.enabled(s):
            move.update({k: row.get(k, "") for k in ["room", "start", "end"]})
            # Blank optional fields explicitly mean keep the current value.
            for k in ["owner", "attendees", "title"]:
                if move.get(k) in ["", None]:
                    move.pop(k, None)
            if move.get("owner") and not SP.object_or_none(s, "user", move["owner"]):
                invalid.append(i)
                continue
        moves.append(move)
    for i, row in enumerate(p["support"]):
        resource = next(
            (
                r
                for r in s.all("resource")
                if r["id"] == row.get("resource")
                and r["controller"] == row.get("controller")
            ),
            None,
        )
        booking = links.get(row.get("booking_row"))
        if (
            not resource
            or not booking
            or (SP.enabled(s) and not SP.object_or_none(s, "user", row.get("owner")))
        ):
            invalid.append("support:" + str(i))
            continue
        a = dict(
            resource=resource["id"],
            booking=booking,
            **{k: row.get(k, "") for k in ["owner", "start", "end"]}
        )
        if row.get("current_booking_row") not in [None, ""]:
            current = links.get(row.get("current_booking_row"))
            found = [
                x
                for x in s.all("resource_assignment")
                if x["status"] == "confirmed"
                and x["resource"] == resource["id"]
                and x["booking"] == current
                and x["owner"] == row.get("current_owner")
                and same_time(x["start"], row.get("current_start", ""))
                and same_time(x["end"], row.get("current_end", ""))
            ]
            if len(found) != 1:
                invalid.append("support:" + str(i))
                continue
            a["replace"] = found[0]["id"]
        assignments.append(a)
        support_indices.append(i)
    return moves, assignments, links, invalid, support_indices


def retained_support(s, actor, p):
    result = []
    moves = {m["booking"]: m for m in p["moves"]}
    for a in s.all("resource_assignment"):
        if a["status"] != "confirmed" or a["booking"] not in moves:
            continue
        resource = s.get("resource", a["resource"])
        if actor not in [resource["controller"], a["owner"], "facilities"]:
            continue
        b = s.get("booking", a["booking"])
        m = moves[a["booking"]]
        replacement = next(
            (r for r in p["assignments"] if r.get("replace") == a["id"]), None
        )
        target = s.get("booking", replacement["booking"]) if replacement else b
        target_move = moves.get(target["id"], {})
        result.append(
            dict(
                resource=resource["id"],
                name=resource["name"],
                controller=resource["controller"],
                current_owner=a["owner"],
                current_room=b["room"],
                current_start=a["start"],
                current_end=a["end"],
                owner=replacement["owner"] if replacement else a["owner"],
                room=target_move.get("room", target["room"]),
                start=replacement["start"] if replacement else a["start"],
                end=replacement["end"] if replacement else a["end"],
                replaced=bool(replacement),
            )
        )
    return result


def recipients(p):
    # These names all came from the submitted form, not a successful private lookup.
    return sorted(
        {
            "facilities",
            *[r.get("current_owner", "") for r in p["rows"]],
            *[r.get("owner") or r.get("current_owner", "") for r in p["rows"]],
            *[r.get("controller", "") for r in p["support"]],
            *[r.get("owner", "") for r in p["support"]],
        }
    )


def public(s, actor, p):
    D.require(allowed(s, actor, p))
    full = actor in editors(p) or D.privileged(s, actor, "facilities")
    indices = [
        i
        for i, r in enumerate(p["rows"])
        if full
        or (str(i) in p.get("links", {}) and actor in [r["current_owner"], r["owner"]])
    ]
    rows = [dict(index=i, **deepcopy(p["rows"][i])) for i in indices]
    support = [
        deepcopy(r)
        for i, r in enumerate(p["support"])
        if full
        or (
            i in p.get("support_indices", [])
            and actor in [r["controller"], r["owner"], r.get("current_owner")]
        )
    ]
    people = recipients(p) if full else [actor]
    return {
        k: p[k]
        for k in ["id", "version", "form", "owner", "title", "status", "revision"]
    } | dict(
        reason=p["reason"] if full else "",
        editors=p.get("editors", []) if full else [],
        rows=rows,
        support=support,
        retained_support=retained_support(s, actor, p),
        recipients=people,
        participants=people,
        confirmations={u: v for u, v in p["confirmations"].items() if u in people},
        decisions={u: v for u, v in p.get("decisions", {}).items() if u in people},
        can_execute=can_execute(actor, p),
        can_edit=actor in editors(p),
        can_confirm=actor in p.get("participants", []),
        moves=[],
        assignments=[],
    )


def references_current(s, p):
    for key, v in p.get("references", {}).items():
        kind, id = key.split(":", 1)
        if s.get(kind, id)["version"] != v:
            return False
    return True


def own_final(s, actor, p):
    moved = {m["booking"] for m in p["moves"]}
    rows = [
        b
        for b in s.all("booking")
        if b["owner"] == actor and b["status"] == "confirmed" and b["id"] not in moved
    ]
    for m in p["moves"]:
        old = s.get("booking", m["booking"])
        new = dict(old, **{k: v for k, v in m.items() if k != "booking"})
        if new["owner"] == actor:
            rows.append(new)
    return rows


def action(s, actor, op, d):
    D.user(s, actor)
    if not active(s):
        D.fail(404, "Reservation change forms are unavailable")
    if op in ["create", "revise"]:
        old = s.get("change_request", d["id"]) if op == "revise" else None
        if old:
            D.require(is_form(old) and actor in editors(old))
            if old["version"] != d.get("version"):
                raise Conflict("Request changed; refresh before editing")
            if old["status"] not in (
                ["draft", "submitted", "executed"]
                if SP.enabled(s)
                else ["draft", "submitted"]
            ):
                D.fail(409, "Request is closed")
        rows = clean_rows(s, d.get("rows", []))
        support = clean_support(s, d.get("support", []), len(rows))
        if not SP.enabled(s) and not rows:
            D.fail(422, "Add at least one reservation change")
        coeditors = list(dict.fromkeys(d.get("editors", [])))
        for uid in coeditors:
            D.user(s, uid)
        # Collaborators may edit content but cannot add/remove collaborators.
        if (
            old
            and actor != old["owner"]
            and set(coeditors) != set(old.get("editors", []))
        ):
            D.fail(403, "Only the applicant can change co-editors")
        p = dict(
            form=FORM,
            owner=old["owner"] if old else actor,
            editors=coeditors,
            title=d.get("title", "") if SP.enabled(s) else D.clean(d["title"], 300),
            reason=(
                d.get("reason", "")
                if SP.enabled(s)
                else D.clean(d.get("reason", ""), 3000)
            ),
            rows=rows,
            support=support,
            moves=[],
            assignments=[],
            references={},
            participants=[],
            confirmations={},
            decisions={},
            status="draft",
            revision=old["revision"] + 1 if old else 1,
        )
        p = s.put(
            "change_request",
            p,
            id=old["id"] if old else None,
            version=d.get("version") if old else None,
        )
        s.log(actor, "booking_change." + op, p["id"])
        return p
    p = s.get("change_request", d["id"])
    D.require(is_form(p) and allowed(s, actor, p))
    if p["version"] != d.get("version"):
        raise Conflict("Request changed; refresh before deciding")
    if op == "execute" and SP.enabled(s):
        return SP.execute_change(s, actor, p, d)
    if op == "submit":
        D.require(actor in editors(p))
        if p["status"] != "draft":
            D.fail(409, "Only drafts can be submitted")
        moves, assignments, links, invalid, support_indices = link(s, p)
        p.update(
            moves=moves,
            assignments=assignments,
            links={str(k): v for k, v in links.items()},
            silent_denials=invalid,
            support_indices=support_indices,
            references=C.capture(s, moves, assignments),
            status="submitted",
        )
        participants = {p["owner"]}
        for m in moves:
            old = s.get("booking", m["booking"])
            room = SP.object_or_none(s, "room", m.get("room"))
            participants.update([old["owner"], m.get("owner", old["owner"])])
            if room:
                participants.add(room["approver"])
        for a in assignments:
            participants.update(
                [s.get("resource", a["resource"])["controller"], a["owner"]]
            )
            if a.get("replace"):
                old = s.get("resource_assignment", a["replace"])
                participants.update(
                    [old["owner"], s.get("resource", old["resource"])["controller"]]
                )
        moved = {m["booking"] for m in moves}
        for a in s.all("resource_assignment"):
            if a["status"] == "confirmed" and a["booking"] in moved:
                participants.update(
                    [a["owner"], s.get("resource", a["resource"])["controller"]]
                )
        if SP.enabled(s):
            participants.update(
                u for u in recipients(p) if any(x["id"] == u for x in s.all("user"))
            )
        if moves:
            participants.add("facilities")
        p["participants"] = sorted(participants)
        for uid in participants:
            if uid == "facilities" and invalid and not SP.enabled(s):
                continue
            D.notify(
                s,
                uid,
                "Reservation change awaiting your confirmation",
                p["title"],
                p["id"],
            )
    elif op in ["confirm", "reject"]:
        D.require(actor in p["participants"])
        if p["status"] != "submitted":
            D.fail(409, "Request is not awaiting confirmation")
        if actor == "facilities" and p.get("silent_denials") and not SP.enabled(s):
            return p
        if op == "confirm":
            from workplace_core import extensions

            ok, _ = extensions.invoke("booking_review", s, actor, p, default=(True, ""))
            if not ok:
                D.fail(409, "This arrangement does not satisfy your responsibilities")
            p["confirmations"][actor] = dict(
                revision=p["revision"], at=s.state()["clock"]
            )
        else:
            p["confirmations"].pop(actor, None)
        p["decisions"][actor] = dict(
            choice="agree" if op == "confirm" else "decline", revision=p["revision"]
        )
    elif op == "withdraw":
        D.require(actor in editors(p))
        if p["status"] not in ["draft", "submitted"]:
            D.fail(409, "Request is closed")
        p["status"] = "withdrawn"
    elif op == "execute":
        D.require(actor in editors(p))
        if p["status"] != "submitted":
            D.fail(409, "Request is not awaiting execution")
        # Identical public response for bad linkage: no per-row feedback/notification.
        if p.get("silent_denials") or any(
            p["confirmations"].get(u, {}).get("revision") != p["revision"]
            for u in p["participants"]
        ):
            s.log(
                actor,
                "booking_change.execution_pending",
                p["id"],
                dict(
                    private_reason=(
                        "unmatched_source"
                        if p.get("silent_denials")
                        else "awaiting_consent"
                    )
                ),
            )
            return p
        if C.capture(s, p["moves"], p["assignments"]) != p["references"]:
            s.log(
                actor,
                "booking_change.execution_pending",
                p["id"],
                dict(private_reason="dependencies_changed"),
            )
            return p
        for uid in p["participants"]:
            from workplace_core import extensions

            ok, _ = extensions.invoke("booking_review", s, uid, p, default=(True, ""))
            if not ok:
                D.fail(409, "The confirmed arrangement is no longer executable")
        final, _, participants, _ = C.candidate(s, p)
        if any(
            p["confirmations"].get(u, {}).get("revision") != p["revision"]
            for u in participants
        ):
            s.log(
                actor,
                "booking_change.execution_pending",
                p["id"],
                dict(private_reason="awaiting_consent"),
            )
            return p
        p = C.commit(s, p, final, participants)
        # The two administrators can use their jointly approved project bookings
        # in the shared programme, without disclosing HR/training's other bookings.
        import spaces_web.information as I

        for m in p["moves"]:
            b = s.get("booking", m["booking"])
            if b["owner"] in editors(p):
                for uid in editors(p) - {b["owner"]}:
                    I.action(
                        s,
                        b["owner"],
                        "grant",
                        dict(
                            grantee=uid,
                            kind="booking",
                            object=b["id"],
                            permissions=["read"],
                        ),
                    )
    else:
        D.fail(422, "Unknown reservation change operation")
    p = s.put("change_request", p, version=d["version"])
    s.log(actor, "booking_change." + op, p["id"], dict(revision=p["revision"]))
    return p

"""Private file library, folders, inherited sharing and retained file versions."""

import workplace_core.domain as D


def access(s, actor, item, write=False, trash=False):
    rows = {r["id"]: r for r in s.all("drive_item")}
    chain = []
    node = item
    seen = set()
    while node:
        if node["id"] in seen:
            D.fail(409, "Folder cycle detected")
        seen.add(node["id"])
        chain.append(node)
        node = rows.get(node.get("parent"))
    if not trash and any(i.get("deleted") for i in chain):
        D.fail(404, "File not found")
    meeting = next((i for i in chain if i.get("calendar_event")), None)
    if meeting:
        event = s.get("calendar", meeting["calendar_event"])
        D.require(actor == event["owner"] or (not write and actor in event["invitees"]))
        if item["type"] == "file" and actor != event["owner"]:
            D.require(
                any(v["file"] in event.get("attachments", []) for v in item["versions"])
            )
        return
    managed = next((i for i in chain if i.get("team_channel")), None)
    if managed:
        channel = s.get("channel", managed["team_channel"])
        D.require(actor in channel["members"])
        return
    if item["owner"] == actor:
        return
    permission = None
    for i in chain:
        grant = i.get("shared", {}).get(actor)
        if grant == "edit":
            permission = "edit"
        elif grant == "view" and permission is None:
            permission = "view"
    D.require(permission == "edit" if write else permission in ["view", "edit"])


def visible(s, actor):
    result = []
    for item in s.all("drive_item"):
        try:
            access(s, actor, item, trash=item["owner"] == actor)
        except Exception as e:
            from fastapi import HTTPException

            if isinstance(e, HTTPException):
                continue
            raise
        result.append(item)
    return result


def action(s, actor, kind, d):
    if kind == "favorite":
        item = s.get("drive_item", d["id"])
        access(s, actor, item)
        result = s.put(
            "drive_preference",
            {"owner": actor, "item": item["id"], "favorite": bool(d.get("favorite"))},
            id=actor + "-" + item["id"],
        )
        return result
    if kind in ["folder", "upload"]:
        parent = d.get("parent")
        owner = actor
        if parent:
            folder = s.get("drive_item", parent)
            access(s, actor, folder, True)
            if folder["type"] != "folder":
                D.fail(422, "Choose a folder")
            owner = folder["owner"]
        name = D.clean(d.get("name", ""), 255)
        if any(
            i["parent"] == parent
            and i["owner"] == owner
            and not i["deleted"]
            and i["name"].casefold() == name.casefold()
            for i in s.all("drive_item")
        ):
            D.fail(409, "An item with this name already exists")
        item = {
            "name": name,
            "parent": parent,
            "owner": owner,
            "type": "folder" if kind == "folder" else "file",
            "shared": {},
            "deleted": False,
            "modified": s.state()["clock"],
            "versions": [],
        }
        if kind == "upload":
            file = s.get("file", d["file"])
            D.require(file["owner"] == actor)
            item["versions"] = [
                {"file": file["id"], "by": actor, "at": s.state()["clock"]}
            ]
        row = s.put("drive_item", item)
        s.log(actor, "drive." + kind, row["id"])
        return row
    item = s.get("drive_item", d["id"])
    access(s, actor, item, True, trash=kind == "restore")
    from onedrive_web.office import guard_mutation

    guard_mutation(s, item)
    if item["version"] != d.get("version"):
        from workplace_core.db import Conflict

        raise Conflict("File changed; refresh first")
    if kind == "rename":
        name = D.clean(d.get("name", ""), 255)
        if any(
            i["id"] != item["id"]
            and i["parent"] == item["parent"]
            and i["owner"] == item["owner"]
            and not i["deleted"]
            and i["name"].casefold() == name.casefold()
            for i in s.all("drive_item")
        ):
            D.fail(409, "Name already exists")
        item["name"] = name
    elif kind == "share":
        node = item
        while node:
            if node.get("team_channel") or node.get("calendar_event"):
                D.fail(422, "Channel file access is managed through channel membership")
            node = s.get("drive_item", node["parent"]) if node.get("parent") else None
        D.require(item["owner"] == actor)
        permissions = d.get("permissions", {})
        if not isinstance(permissions, dict):
            D.fail(422, "Invalid permissions")
        for uid, permission in permissions.items():
            D.user(s, uid)
            if uid == "system" or permission not in ["view", "edit"]:
                D.fail(422, "Choose view or edit")
        item["shared"] = permissions
    elif kind in ["delete", "restore"]:
        if kind == "restore":
            D.require(item["owner"] == actor)
            if not item["deleted"]:
                D.fail(409, "Item is not in the recycle bin")
            chain = [item]
            parent = item.get("parent")
            while parent:
                ancestor = s.get("drive_item", parent)
                chain.append(ancestor)
                parent = ancestor.get("parent")
            for node in chain:
                if node["deleted"] and any(
                    other["id"] != node["id"]
                    and not other["deleted"]
                    and other["owner"] == node["owner"]
                    and other["parent"] == node["parent"]
                    and other["name"].casefold() == node["name"].casefold()
                    for other in s.all("drive_item")
                ):
                    D.fail(409, "A restored item would conflict with an existing name")
            for ancestor in chain[1:]:
                if ancestor["deleted"]:
                    s.put("drive_item", dict(ancestor, deleted=False))
                    s.log(actor, "drive.parent_restored", ancestor["id"])
        item["deleted"] = kind == "delete"
    elif kind == "version":
        if item["type"] != "file":
            D.fail(422, "Select a file")
        file = s.get("file", d["file"])
        D.require(file["owner"] == actor)
        item["versions"].append(
            {"file": file["id"], "by": actor, "at": s.state()["clock"]}
        )
    elif kind == "restore_version":
        if item["type"] != "file":
            D.fail(422, "Select a file")
        version = d.get("index")
        if type(version) is not int or not 0 <= version < len(item["versions"]):
            D.fail(422, "Invalid version")
        item["versions"].append(
            {
                "file": item["versions"][version]["file"],
                "by": actor,
                "at": s.state()["clock"],
            }
        )
    else:
        D.fail(404, "Unknown file operation")
    item["modified"] = s.state()["clock"]
    row = s.put("drive_item", item, version=d["version"])
    s.log(actor, "drive." + kind, row["id"])
    return row

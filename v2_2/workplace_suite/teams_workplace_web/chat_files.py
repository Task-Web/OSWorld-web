"""Chat uploads are backed by the user's file library; channel uploads by the channel library."""

import workplace_core.domain as D


def register(s, actor, channel, files):
    if not files:
        return
    rows = s.all("drive_item")
    is_channel = bool(channel.get("team"))
    owner = channel["owner"] if is_channel else actor
    label = channel["name"] if is_channel else "Microsoft Teams Chat Files"
    folder = next(
        (
            i
            for i in rows
            if i["type"] == "folder"
            and not i["deleted"]
            and (
                i.get("team_channel") == channel["id"]
                if is_channel
                else i["owner"] == actor
                and i["parent"] is None
                and i["name"] == label
                and not i.get("team_channel")
            )
        ),
        None,
    )
    if not folder:
        if any(
            i["owner"] == owner
            and i["parent"] is None
            and i["name"] == label
            and not i["deleted"]
            for i in rows
        ):
            label += " — " + channel["id"][:8]
        folder = s.put(
            "drive_item",
            {
                "owner": owner,
                "parent": None,
                "name": label,
                "type": "folder",
                "shared": {},
                "deleted": False,
                "modified": s.state()["clock"],
                "versions": [],
                **({"team_channel": channel["id"]} if is_channel else {}),
            },
        )
    for fid in files:
        file = D.attachment_access(s, actor, fid)
        item = next(
            (
                i
                for i in s.all("drive_item")
                if i["parent"] == folder["id"]
                and not i["deleted"]
                and i["versions"]
                and i["versions"][-1]["file"] == fid
            ),
            None,
        )
        if item:
            if not is_channel:
                s.put(
                    "drive_item",
                    dict(
                        item,
                        shared=dict(
                            item["shared"],
                            **{
                                u: item["shared"].get(u, "view")
                                for u in channel["members"]
                                if u != owner
                            }
                        ),
                    ),
                )
            continue
        names = {
            i["name"]
            for i in s.all("drive_item")
            if i["parent"] == folder["id"] and not i["deleted"]
        }
        name = file["name"]
        n = 1
        while name in names:
            name = file["name"] + " (" + str(n) + ")"
            n += 1
        s.put(
            "drive_item",
            {
                "owner": owner,
                "parent": folder["id"],
                "name": name,
                "type": "file",
                "shared": (
                    {}
                    if is_channel
                    else {u: "view" for u in channel["members"] if u != owner}
                ),
                "deleted": False,
                "modified": s.state()["clock"],
                "versions": [{"file": fid, "by": actor, "at": s.state()["clock"]}],
            },
        )


def register_meeting(s, actor, event):
    files = event.get("attachments", [])
    if not files:
        return
    folder = next(
        (
            i
            for i in s.all("drive_item")
            if i.get("calendar_event") == event["id"] and not i["deleted"]
        ),
        None,
    )
    if not folder:
        folder = s.put(
            "drive_item",
            {
                "owner": actor,
                "parent": None,
                "name": "Meeting files — " + event["title"] + " — " + event["id"][:8],
                "type": "folder",
                "shared": {},
                "deleted": False,
                "modified": s.state()["clock"],
                "versions": [],
                "calendar_event": event["id"],
            },
        )
    for fid in files:
        if any(
            i["parent"] == folder["id"]
            and not i["deleted"]
            and any(v["file"] == fid for v in i["versions"])
            for i in s.all("drive_item")
        ):
            continue
        file = D.attachment_access(s, actor, fid)
        names = {
            i["name"]
            for i in s.all("drive_item")
            if i["parent"] == folder["id"] and not i["deleted"]
        }
        name = file["name"]
        n = 1
        while name in names:
            name = file["name"] + " (" + str(n) + ")"
            n += 1
        s.put(
            "drive_item",
            {
                "owner": actor,
                "parent": folder["id"],
                "name": name,
                "type": "file",
                "shared": {},
                "deleted": False,
                "modified": s.state()["clock"],
                "versions": [{"file": fid, "by": actor, "at": s.state()["clock"]}],
            },
        )

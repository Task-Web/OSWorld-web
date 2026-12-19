"""Team and channel membership. Standard channels follow their parent team."""

import workplace_core.domain as D


def members(s, ids, owner):
    if not isinstance(ids, list):
        D.fail(422, "Members must be a list")
    result = sorted(set([owner, *ids]))
    for uid in result:
        D.user(s, uid)
        if uid == "system":
            D.fail(422, "Select a person")
    return result


def action(s, actor, kind, d):
    if kind == "create":
        people = members(s, d.get("members", []), actor)
        team = s.put(
            "team",
            {
                "name": D.clean(d.get("name", ""), 100),
                "description": str(d.get("description", ""))[:1000],
                "owner": actor,
                "members": people,
            },
        )
        channel = s.put(
            "channel",
            {
                "name": D.clean(d.get("channel_name") or "General", 100),
                "description": "",
                "team": team["id"],
                "type": "standard",
                "owner": actor,
                "members": people,
            },
        )
        s.log(actor, "team.created", team["id"])
        return dict(team, first_channel=channel["id"])
    team = s.get("team", d["team"])
    D.require(actor in team["members"])
    if kind == "channel":
        privacy = d.get("type", "standard")
        if privacy not in ["standard", "private"]:
            D.fail(422, "Select standard or private")
        people = (
            team["members"]
            if privacy == "standard"
            else members(s, d.get("members", []), actor)
        )
        if not set(people) <= set(team["members"]):
            D.fail(422, "Private channel members must belong to the team")
        name = D.clean(d.get("name", ""), 100)
        if any(
            c.get("team") == team["id"] and c["name"].casefold() == name.casefold()
            for c in s.all("channel")
        ):
            D.fail(409, "A channel with this name already exists")
        row = s.put(
            "channel",
            {
                "name": name,
                "description": str(d.get("description", ""))[:1000],
                "team": team["id"],
                "type": privacy,
                "owner": actor,
                "members": people,
            },
        )
        s.log(actor, "team.channel_created", row["id"])
        return row
    if kind == "members":
        D.require(team["owner"] == actor)
        people = members(s, d.get("members", []), actor)
        # A channel owner cannot be silently removed from its parent team.
        if any(
            c.get("team") == team["id"] and c["owner"] not in people
            for c in s.all("channel")
        ):
            D.fail(409, "Keep channel owners in the team")
        row = s.put("team", dict(team, members=people), version=d.get("version"))
        for c in s.all("channel"):
            if c.get("team") == team["id"]:
                c["members"] = (
                    people
                    if c["type"] == "standard"
                    else [u for u in c["members"] if u in people]
                )
                s.put("channel", c)
                for share in s.all("screen_share"):
                    if share["channel"] != c["id"] or share["status"] != "active":
                        continue
                    if share["presenter"] not in c["members"]:
                        s.put("screen_share", dict(share, status="ended"))
                        s.log(actor, "share.membership_ended", share["id"])
                    for peer in s.all("share_peer"):
                        if (
                            peer["session"] == share["id"]
                            and peer["viewer"] not in c["members"]
                        ):
                            s.put("share_peer", dict(peer, status="revoked"))
        s.log(actor, "team.members_updated", team["id"])
        return row
    D.fail(404, "Unknown team operation")

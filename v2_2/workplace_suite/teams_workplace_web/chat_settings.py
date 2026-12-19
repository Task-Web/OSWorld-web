import workplace_core.domain as D

DEFAULTS = {
    "view": "combined",
    "previews": False,
    "compact": False,
    "read_receipts": True,
}


def settings(s, actor):
    return dict(
        DEFAULTS, **next((r for r in s.all("chat_settings") if r["id"] == actor), {})
    )


def action(s, actor, kind, d):
    if kind == "settings":
        old = settings(s, actor)
        view = d.get("view", old["view"])
        if view not in ["combined", "separate"]:
            D.fail(422, "Choose a chat layout")
        row = {"owner": actor, "view": view}
        for key in ["previews", "compact", "read_receipts"]:
            value = d.get(key, old[key])
            if type(value) is not bool:
                D.fail(422, "Invalid setting")
            row[key] = value
        result = s.put("chat_settings", row, id=actor)
        s.log(actor, "chat.settings", actor)
        return result
    if kind == "section":
        sections = [
            r
            for r in s.all("chat_section")
            if r["owner"] == actor and not r.get("deleted")
        ]
        if len(sections) >= 50:
            D.fail(422, "You can have up to 50 sections")
        name = D.clean(d.get("name", ""), 100)
        if any(r["name"].casefold() == name.casefold() for r in sections):
            D.fail(409, "Section already exists")
        result = s.put("chat_section", {"owner": actor, "name": name})
        s.log(actor, "chat.section_created", result["id"])
        return result
    if kind == "delete_section":
        section = s.get("chat_section", d["id"])
        D.require(section["owner"] == actor)
        for pref in s.all("chat_preference"):
            if pref.get("section") == section["id"]:
                s.put("chat_preference", dict(pref, section=None))
        result = s.put(
            "chat_section", dict(section, deleted=True), version=d.get("version")
        )
        s.log(actor, "chat.section_deleted", section["id"])
        return result
    D.fail(404, "Unknown chat setting")

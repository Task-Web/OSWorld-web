import workplace_core.domain as D
import onedrive_web.drive as drive
from workplace_core.db import Conflict


def archive(s, actor, data):
    import workplace_core.submission_policy as SP

    source = SP.object_or_none(s, "drive_item", data.get("source"))
    if source:
        drive.access(s, actor, source)
    for fid in [data.get("public_handbook"), *data.get("diagram_sources", [])]:
        if fid:
            D.attachment_access(s, actor, fid)
    versions = source.get("versions", []) if source else []
    return {
        "source": data.get("source", ""),
        "source_file": versions[-1]["file"] if versions else "",
        "source_version": len(versions),
        "public_handbook": data.get("public_handbook", ""),
        "diagram_sources": data.get("diagram_sources", []),
    }

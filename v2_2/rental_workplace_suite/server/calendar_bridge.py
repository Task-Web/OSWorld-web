"""Project confirmed business appointments into a dedicated native calendar.

Calendar edits never approve or change a provider booking. Conditional CalDAV
writes preserve user edits as conflicts rather than silently overwriting them.
"""

import base64, fcntl, hashlib, json, os, signal, time
from datetime import datetime, timezone
from pathlib import Path
import urllib.request, urllib.error
from urllib.parse import quote, unquote, urlsplit
import xml.etree.ElementTree as ET

from .cloud_quota import FREE_QUOTA_BYTES


def text(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def stamp(value):
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("Appointment timezone required")
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def calendar_body(run, row):
    uid = hashlib.sha256((run + ":" + row["id"]).encode()).hexdigest() + "@rental.test"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Rental workplace//Appointments//EN",
        "BEGIN:VEVENT",
        "UID:" + uid,
        "DTSTAMP:" + stamp(row["start"]),
        "DTSTART:" + stamp(row["start"]),
        "DTEND:" + stamp(row["end"]),
        "SEQUENCE:" + str(row["version"]),
        "STATUS:CONFIRMED",
        "SUMMARY:" + text(row["title"]),
        "LOCATION:" + text(row.get("location", "")),
        "DESCRIPTION:"
        + text(
            "Calendar copy of a confirmed booking. Changes to this calendar do not reschedule the booking. "
            + row.get("note", "")
        ),
        "X-RENTAL-REVISION:" + str(row["version"]),
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    # RFC5545 folding counts UTF-8 octets, not Python characters.
    folded = []
    for line in lines:
        chunk = ""
        size = 0
        for char in line:
            length = len(char.encode())
            if size + length > 74:
                folded.append(chunk)
                chunk = " "
                size = 1
            chunk += char
            size += length
        folded.append(chunk)
    return ("\r\n".join(folded) + "\r\n").encode()


def calendar_collection(user, run):
    suffix = "rental-appointments"
    if run.startswith("formal-"):
        suffix += "-" + hashlib.sha256(run.encode()).hexdigest()[:12]
    return "/remote.php/dav/calendars/" + user + "/" + suffix + "/"


class CalendarBridge:
    def __init__(self):
        self.config = json.loads(Path("/run/secrets/calendar.json").read_text())
        self.operator_key = dict(
            line.split("=", 1)
            for line in Path("/run/secrets/operator.env").read_text().splitlines()
            if "=" in line
        )["OPERATOR_KEY"]
        self.operator_url = os.getenv("OPERATOR_URL", "http://operator:8000")
        self.cloud = os.getenv("CLOUD_URL", "http://cloud")
        root = Path(os.getenv("CALENDAR_STATE_DIR", "/var/lib/calendar-bridge"))
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "journal.json"
        self.lock = (root / "worker.lock").open("a")
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.collection = (
            "/remote.php/dav/calendars/" + self.config["user"] + "/rental-appointments/"
        )

    def save(self):
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w") as output:
            os.chmod(temporary, 0o600)
            json.dump(self.state, output)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(self.path)
        fd = os.open(self.path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def native(self, method, path, body=None, **headers):
        auth = base64.b64encode(
            (self.config["user"] + ":" + self.config["password"]).encode()
        ).decode()
        request = urllib.request.Request(
            self.cloud + path,
            data=body,
            method=method,
            headers={
                "Host": "cloud.rental.test",
                "Authorization": "Basic " + auth,
                **headers,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def cloud_properties(self, path, depth, properties):
        body = (
            '<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
            f"<d:prop>{properties}</d:prop></d:propfind>"
        ).encode()
        status, _, data = self.native(
            "PROPFIND", path, body, Depth=depth, **{"Content-Type": "application/xml"}
        )
        if status == 404 and "cloud_baseline" in self.state:
            return {}
        if status != 207:
            raise RuntimeError("Move folder metadata unavailable")
        rows = {}
        for response in ET.fromstring(data).findall("{DAV:}response"):
            path = unquote(urlsplit(response.findtext("{DAV:}href")).path).rstrip("/")
            props = {}
            for stat in response.findall("{DAV:}propstat"):
                if stat.findtext("{DAV:}status").split()[1] == "200":
                    props.update((item.tag, item) for item in stat.find("{DAV:}prop"))
            rows[path] = props
        if not rows:
            raise ValueError("Empty WebDAV multistatus")
        return rows

    def poll_cloud_usage(self, last_bytes):
        move = (
            "/remote.php/dav/files/"
            + quote(self.config["user"], safe="")
            + "/Documents/Move"
        )
        incoming = self.cloud_properties(
            move + "/Incoming/Household%20records",
            "1",
            "<d:resourcetype/><d:getetag/><d:getcontentlength/>",
        )
        files = {
            path: [
                props["{DAV:}getetag"].text,
                int(props["{DAV:}getcontentlength"].text),
            ]
            for path, props in incoming.items()
            if props["{DAV:}resourcetype"].find("{DAV:}collection") is None
        }
        if "cloud_baseline" not in self.state:
            self.state["cloud_baseline"] = files
            self.save()
        folder = self.cloud_properties(move, "0", "<oc:size/>")
        total = (
            int(folder[unquote(move)]["{http://owncloud.org/ns}size"].text)
            if folder
            else 0
        )
        excluded = sum(
            size
            for path, (etag, size) in self.state["cloud_baseline"].items()
            if path in files and files[path][0] == etag
        )
        current = max(0, total - excluded)
        # Keep the observed high-water mark even if the operator POST fails
        # and the files are deleted before the next successful sample.
        if current > self.state.get("cloud_peak_bytes", -1):
            self.state["cloud_peak_bytes"] = current
            self.save()
        if current != last_bytes:
            request = urllib.request.Request(
                self.operator_url + "/operator/cloud-usage",
                data=json.dumps(
                    {"current_bytes": current, "free_quota_bytes": FREE_QUOTA_BYTES}
                ).encode(),
                headers={
                    "Content-Type": "application/json",
                    "x-operator-key": self.operator_key,
                },
            )
            with urllib.request.urlopen(request, timeout=20):
                pass

    def once(self):
        request = urllib.request.Request(
            self.operator_url + "/operator/calendar/items",
            headers={"x-operator-key": self.operator_key},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            source = json.load(response)
        if source["frozen"]:
            return
        try:
            self.poll_cloud_usage(source["cloud_current_bytes"])
        except Exception as error:
            print(
                json.dumps(
                    {"event": "cloud_usage_failed", "error_type": type(error).__name__}
                ),
                flush=True,
            )
        if source["run"].startswith("formal-"):
            self.collection = calendar_collection(self.config["user"], source["run"])
        status, _, _ = self.native("PROPFIND", self.collection, Depth="0")
        if status == 404:
            body = b'<?xml version="1.0"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:set><d:prop><d:displayname>Move appointments</d:displayname><c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>'
            status, _, _ = self.native(
                "MKCALENDAR",
                self.collection,
                body,
                **{"Content-Type": "application/xml"},
            )
            if status != 201:
                raise RuntimeError("Native calendar creation rejected")
        elif status != 207:
            raise RuntimeError("Native calendar unavailable")
        for row in source["items"]:
            key = hashlib.sha256((source["run"] + ":" + row["id"]).encode()).hexdigest()
            path = self.collection + key + ".ics"
            saved = self.state.get(key)
            status, headers, existing = self.native("GET", path)
            if status not in [200, 404]:
                raise RuntimeError("Native calendar read rejected")
            desired = (
                calendar_body(source["run"], row)
                if row["status"] in ["confirmed", "completed"]
                else None
            )
            if desired is None and not saved:
                continue
            digest = hashlib.sha256(existing).hexdigest() if status == 200 else None
            if desired is not None and existing == desired and status == 200:
                self.state[key] = {
                    "hash": digest,
                    "version": row["version"],
                    "status": "synced",
                }
                self.save()
                continue
            if (
                status == 404
                and saved
                and saved.get("status") == "synced"
                and desired is not None
            ):
                print(
                    json.dumps(
                        {
                            "event": "calendar_user_deletion_conflict",
                            "object_id": row["id"],
                        }
                    ),
                    flush=True,
                )
                continue
            if status == 200 and (not saved or saved.get("hash") != digest):
                print(
                    json.dumps(
                        {"event": "calendar_user_edit_conflict", "object_id": row["id"]}
                    ),
                    flush=True,
                )
                continue
            if desired is None:
                if status == 200:
                    result, _, _ = self.native(
                        "DELETE", path, **{"If-Match": headers["ETag"]}
                    )
                    if result != 204:
                        raise RuntimeError("Conditional native deletion rejected")
                self.state[key] = {
                    "hash": None,
                    "version": row["version"],
                    "status": "removed",
                }
                self.save()
                continue
            condition = (
                {"If-Match": headers["ETag"]}
                if status == 200
                else {"If-None-Match": "*"}
            )
            result, _, _ = self.native(
                "PUT",
                path,
                desired,
                **{"Content-Type": "text/calendar; charset=utf-8", **condition},
            )
            if result not in [201, 204]:
                raise RuntimeError("Conditional native update rejected")
            result, _, actual = self.native("GET", path)
            if result != 200 or actual != desired:
                raise RuntimeError("Native calendar receipt mismatch")
            self.state[key] = {
                "hash": hashlib.sha256(desired).hexdigest(),
                "version": row["version"],
                "status": "synced",
            }
            self.save()
            print(
                json.dumps(
                    {
                        "event": "calendar_projected",
                        "object_id": row["id"],
                        "version": row["version"],
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    bridge = CalendarBridge()
    while True:
        try:
            bridge.once()
        except Exception as error:
            print(
                json.dumps(
                    {
                        "event": "calendar_cycle_failed",
                        "error_type": type(error).__name__,
                    }
                ),
                flush=True,
            )
        time.sleep(2)

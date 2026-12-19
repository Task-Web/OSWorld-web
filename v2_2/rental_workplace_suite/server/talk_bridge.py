"""Private official Talk API adapter, durable cursors and uncertain-send journal."""

import base64
import json
import os
import signal
import time
import urllib.error
import urllib.parse
import urllib.request

from .mail_bridge import Bridge


class TalkBridge(Bridge):
    def __init__(self):
        super().__init__()
        self.rooms = json.loads(self.mail_env.get("TALK_ROOMS_JSON", "[]"))
        self.cloud = os.getenv("CLOUD_URL", "http://cloud").rstrip("/")

    def api(self, room, path, data=None, query=None):
        url = self.cloud + "/ocs/v2.php/apps/spreed/api/" + path
        url += "?" + urllib.parse.urlencode(dict(query or {}, format="json"))
        credential = (
            room["npc_user"] + ":" + self.mail_env[room["password_key"]]
        ).encode()
        headers = {
            "Authorization": "Basic " + base64.b64encode(credential).decode(),
            "OCS-APIRequest": "true",
            "Accept": "application/json",
            "Host": "cloud.rental.test",
        }
        payload = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return []
            print(
                json.dumps(
                    {
                        "event": "talk_api_rejected",
                        "status": exc.code,
                        "endpoint": "/".join(path.split("/")[:2]),
                    }
                ),
                flush=True,
            )
            raise
        if result["ocs"]["meta"]["statuscode"] not in [100, 200, 201]:
            raise RuntimeError("Native Talk operation rejected")
        return result["ocs"]["data"]

    def history(self, room, **query):
        return self.api(
            room,
            "v1/chat/" + room["token"],
            query=dict(
                limit=200,
                setReadMarker=0,
                noStatusUpdate=1,
                markNotificationsAsRead=0,
                **query,
            ),
        )

    def assert_room(self, room):
        verified = self.state.setdefault("verified_rooms", [])
        if room["token"] in verified:
            return
        try:
            info = self.api(room, "v4/room/" + room["token"])
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            info = self.api(
                room,
                "v4/room",
                {"roomType": 1, "invite": room["creator_user"]},
            )
        if info["token"] != room["token"] or info["type"] != 1:
            raise RuntimeError("Only pinned one-to-one conversations are enabled")
        verified.append(room["token"])
        self.save()

    def inbound_talk(self):
        count = 0
        for room in self.rooms:
            self.assert_room(room)
            token = room["token"]
            if token not in self.state["cursors"]:
                old = self.history(room, lookIntoFuture=0)
                self.state["cursors"][token] = (
                    max([x["id"] for x in old], default=0)
                    if os.getenv("BRIDGE_BOOTSTRAP", "all") == "tail"
                    else 0
                )
                self.save()
            while True:
                cursor = self.state["cursors"][token]
                query = (
                    {"lookIntoFuture": 0}
                    if cursor == 0
                    else {
                        "lookIntoFuture": 1,
                        "lastKnownMessageId": cursor,
                        "timeout": 0,
                    }
                )
                messages = self.history(room, **query)
                if not messages:
                    break
                advanced = False
                for msg in sorted(messages, key=lambda x: x["id"]):
                    if msg["id"] <= self.state["cursors"][token]:
                        continue
                    advanced = True
                    if (
                        msg.get("actorType") == "users"
                        and msg.get("actorId") == room["creator_user"]
                        and not msg.get("systemMessage")
                        and msg.get("messageType") == "comment"
                    ):
                        text = msg["message"]
                        parameters = msg.get("messageParameters") or {}
                        for key, value in (
                            parameters.items() if isinstance(parameters, dict) else []
                        ):
                            if isinstance(value, dict) and isinstance(
                                value.get("name"), str
                            ):
                                text = text.replace("{" + key + "}", value["name"])
                        result = self.operator(
                            "/operator/native-talk/import",
                            {
                                "token": token,
                                "from_user": room["creator_user"],
                                "message_id": msg["id"],
                                "body": text,
                            },
                        )
                        print(
                            json.dumps(
                                {
                                    "event": "native_talk_inbound",
                                    "job_id": result["job_id"],
                                    "duplicate": result["duplicate"],
                                }
                            ),
                            flush=True,
                        )
                        count += 1
                    self.state["cursors"][token] = msg["id"]
                    self.save()
                if not advanced or len(messages) < 200:
                    break
        return count

    def outbound_talk(self):
        count = 0
        rooms = {r["token"]: r for r in self.rooms}
        for item in self.operator("/operator/native-talk/outbox"):
            room = rooms.get(item["token"])
            if not room:
                continue
            self.assert_room(room)
            if item["actor"] != room["actor"] or item["npc_user"] != room["npc_user"]:
                raise RuntimeError("Native role mapping mismatch")
            ref = item["reference_id"]
            receipt = next(
                (
                    m
                    for m in self.history(room, lookIntoFuture=0)
                    if m.get("referenceId") == ref
                    and m.get("actorId") == room["npc_user"]
                ),
                None,
            )
            if not receipt and ref not in self.state["outbox"]:
                self.state["outbox"][ref] = {
                    "status": "uncertain",
                    "record_id": item["id"],
                }
                self.save()
                receipt = self.api(
                    room,
                    "v1/chat/" + room["token"],
                    {
                        "message": item["body"],
                        "replyTo": item["reply_to"],
                        "referenceId": ref,
                    },
                )
            if not receipt:
                continue
            if (
                receipt.get("referenceId") != ref
                or receipt.get("actorId") != room["npc_user"]
                or receipt.get("token") != room["token"]
            ):
                raise RuntimeError("Native send receipt identity mismatch")
            self.operator(
                "/operator/native-talk/ack",
                {
                    "id": item["id"],
                    "reference_id": ref,
                    "provider_message_id": receipt["id"],
                    "receipt_verified": True,
                },
            )
            self.state["outbox"][ref] = {
                "status": "delivered",
                "record_id": item["id"],
                "provider_message_id": receipt["id"],
            }
            self.save()
            count += 1
            print(
                json.dumps(
                    {"event": "native_talk_outbound_delivered", "record_id": item["id"]}
                ),
                flush=True,
            )
        return count

    def once(self):
        with self._locked():
            if self.operator("/operator/readiness")["frozen"]:
                return {"status": "run_frozen"}
            return {"imported": self.inbound_talk(), "delivered": self.outbound_talk()}


if __name__ == "__main__":
    import sys

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    bridge = TalkBridge()
    while True:
        try:
            result = bridge.once()
            if (
                result.get("imported")
                or result.get("delivered")
                or os.getenv("BRIDGE_ONCE") == "1"
            ):
                print(json.dumps({"event": "talk_bridge_cycle", **result}), flush=True)
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "event": "talk_bridge_cycle_failed",
                        "error_type": type(exc).__name__,
                    }
                ),
                flush=True,
            )
            if os.getenv("BRIDGE_ONCE") == "1":
                sys.exit(1)
        if os.getenv("BRIDGE_ONCE") == "1":
            break
        time.sleep(3)

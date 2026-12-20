"""Private NodeBB adapter; durable inbound cursors, native idempotent delivery."""

import fcntl, hashlib, json, os, signal, time, urllib.parse, urllib.request
from pathlib import Path


def envfile(path):
    return dict(
        x.split("=", 1)
        for x in Path(path).read_text().splitlines()
        if "=" in x and not x.lstrip().startswith("#")
    )


class SocialBridge:
    def __init__(self):
        self.directory = Path(os.getenv("BRIDGE_STATE_DIR", "/var/lib/social-bridge"))
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = (self.directory / "worker.lock").open("a")
        self.config = json.loads(
            Path(
                os.getenv("SOCIAL_SECRET_FILE", "/run/secrets/social.json")
            ).read_text()
        )
        self.key = envfile(
            os.getenv("OPERATOR_SECRET_FILE", "/run/secrets/operator.env")
        )["OPERATOR_KEY"]
        self.operator_url = os.getenv("OPERATOR_URL", "http://operator:8000").rstrip(
            "/"
        )
        self.native_url = os.getenv("SOCIAL_URL", "http://social:4567").rstrip("/")
        self.store = self.directory / "state.json"
        self.registered = False
        with self._locked():
            if not self.store.exists():
                self.state = {"cursors": {}, "receipts": {}}
                self.save()

    def _reload_state(self):
        self.state = (
            json.loads(self.store.read_text())
            if self.store.exists()
            else {"cursors": {}, "receipts": {}}
        )

    def _locked(self):
        import contextlib

        @contextlib.contextmanager
        def _guard():
            fcntl.flock(self.lock, fcntl.LOCK_EX)
            try:
                self._reload_state()
                yield
            finally:
                fcntl.flock(self.lock, fcntl.LOCK_UN)

        return _guard()

    def save(self):
        temp = self.directory / "state.tmp"
        temp.write_text(json.dumps(self.state))
        temp.chmod(0o600)
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temp, self.store)
        fd = os.open(self.directory, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    @staticmethod
    def request(url, key_header, key, data=None):
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode() if data is not None else None,
            headers={
                key_header: key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)

    def operator(self, path, data=None):
        self.last_endpoint = "operator:" + urllib.parse.urlsplit(path).path
        return self.request(self.operator_url + path, "x-operator-key", self.key, data)

    def native(self, path, data=None):
        self.last_endpoint = "native:" + urllib.parse.urlsplit(path).path
        return self.request(
            self.native_url + "/rental-transport" + path,
            "x-rental-transport-key",
            self.config["key"],
            data,
        )

    def once(self):
        with self._locked():
            return self._once_unlocked()

    def _once_unlocked(self):
        if self.operator("/operator/readiness")["frozen"]:
            return {"status": "run_frozen"}
        if not self.registered:
            for actor, uid in self.config["actors"].items():
                self.operator(
                    "/operator/native-social/actor",
                    {
                        "actor": actor,
                        "creator_uid": self.config["creator_uid"],
                        "npc_uid": uid,
                    },
                )
            self.registered = True
        imported = delivered = 0
        for actor, uid in self.config["actors"].items():
            cursor = self.state["cursors"].get(actor, 0)
            data = self.native(
                "/inbox/" + urllib.parse.quote(actor, safe="") + "?after=" + str(cursor)
            )
            for message in data["messages"]:
                if (
                    message["actor"] != actor
                    or message["npc_uid"] != uid
                    or message["creator_uid"] != self.config["creator_uid"]
                ):
                    raise RuntimeError("Native source role mismatch")
                result = self.operator("/operator/native-social/import", message)
                self.state["cursors"][actor] = message["message_id"]
                self.save()
                imported += not result["duplicate"]
                print(
                    json.dumps(
                        {
                            "event": "native_social_imported",
                            "job_id": result["job_id"],
                            "duplicate": result["duplicate"],
                        }
                    ),
                    flush=True,
                )
            self.state["cursors"][actor] = max(
                self.state["cursors"].get(actor, 0), data["watermark"]
            )
            self.save()
        for item in self.operator("/operator/native-social/outbox"):
            if (
                self.config["actors"].get(item["actor"]) != item["npc_uid"]
                or self.config["creator_uid"] != item["creator_uid"]
            ):
                raise RuntimeError("Native delivery audience mismatch")
            ref = item["reference_id"]
            proof = self.native("/receipt/" + ref)["receipt"]
            if not proof:
                self.native(
                    "/send",
                    {
                        "actor": item["actor"],
                        "delivery_key": ref,
                        "room_id": item["room_id"],
                        "source_mid": item["source_mid"],
                        "source_hash": item["source_hash"],
                        "body": item["body"],
                    },
                )
                proof = self.native("/receipt/" + ref)["receipt"]
            expected = hashlib.sha256(item["body"].encode()).hexdigest()
            if (
                not proof
                or proof["reference_id"] != ref
                or proof["npc_uid"] != item["npc_uid"]
                or proof["creator_uid"] != item["creator_uid"]
                or proof["room_id"] != item["room_id"]
                or proof["body_hash"] != expected
                or proof["receipt_verified"] is not True
            ):
                raise RuntimeError("Native recipient receipt mismatch")
            self.operator(
                "/operator/native-social/ack",
                {
                    "id": item["id"],
                    "reference_id": ref,
                    "provider_message_id": proof["message_id"],
                    "receipt_verified": True,
                },
            )
            self.state["receipts"][ref] = proof["message_id"]
            self.save()
            delivered += 1
            print(
                json.dumps(
                    {
                        "event": "native_social_delivered",
                        "record_id": item["id"],
                        "provider_message_id": proof["message_id"],
                    }
                ),
                flush=True,
            )
        return {"imported": imported, "delivered": delivered}


if __name__ == "__main__":
    import sys

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    bridge = SocialBridge()
    while True:
        try:
            result = bridge.once()
            if (
                result.get("imported")
                or result.get("delivered")
                or os.getenv("BRIDGE_ONCE") == "1"
            ):
                print(
                    json.dumps({"event": "social_bridge_cycle", **result}), flush=True
                )
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "event": "social_bridge_failed",
                        "error_type": type(exc).__name__,
                        "http_status": getattr(exc, "code", None),
                        "endpoint": getattr(bridge, "last_endpoint", None),
                    }
                ),
                flush=True,
            )
            if os.getenv("BRIDGE_ONCE") == "1":
                sys.exit(1)
        if os.getenv("BRIDGE_ONCE") == "1":
            break
        time.sleep(2)

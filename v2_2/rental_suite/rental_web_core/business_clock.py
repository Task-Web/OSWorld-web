"""Publish committed task time to read-only native application clock mounts."""

from datetime import datetime, timezone
from pathlib import Path
import json
import os
import signal
import time


def publish(state, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o755)
    moment = datetime.fromisoformat(state["clock"])
    if moment.tzinfo is None:
        raise ValueError("Business time must include timezone")
    offset = state.get("clock_offset_seconds")
    values = {
        "utc.txt": (
            f"{offset:+.6f}"
            if offset is not None
            else moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        )
        + "\n",
        "state.json": json.dumps(
            {
                "clock": state["clock"],
                "frozen": bool(state["frozen"]),
                "timezone": "Australia/Sydney",
                "running": not bool(state["frozen"]),
                "business_clock_mode": state.get("business_clock_mode", "wall"),
            }
        )
        + "\n",
    }
    for name, value in values.items():
        path = directory / name
        if path.exists() and path.read_text() == value:
            continue
        temp = directory / (name + ".tmp")
        temp.write_text(value)
        temp.chmod(0o644)
        os.replace(temp, path)
    return values


def main():
    from .db import transaction

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    while True:
        try:
            with transaction(os.getenv("RENTAL_RUN", "development")) as store:
                store.anchor_clock()
                state = store.state()
            if state["frozen"]:
                time.sleep(0.25)
                continue
            publish(state, os.getenv("CLOCK_DIR", "/clock"))
        except Exception as exc:
            print(
                json.dumps(
                    {"event": "clock_publish_failed", "error_type": type(exc).__name__}
                ),
                flush=True,
            )
        time.sleep(0.25)


if __name__ == "__main__":
    main()

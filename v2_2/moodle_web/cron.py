"""Run the official Moodle cron inside the prepared companion lifecycle."""

from pathlib import Path
import signal
import os
import socket
import subprocess
import threading
import time


def stop_child(child):
    if child.poll() is None:
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()


def run(php, program, admitted, *, smtp_port=18613, interval=60, stop=None):
    php, program = Path(php).resolve(strict=True), Path(program).resolve(strict=True)
    script = (program / "admin/cli/cron.php").resolve(strict=True)
    if not script.is_relative_to(program) or not script.is_file() or not php.is_file():
        raise ValueError("Official Moodle cron and PHP executable required")
    if not 1 <= int(smtp_port) <= 65535 or not 0 < interval <= 60:
        raise ValueError(
            "A loopback SMTP port and at-most-minute cron interval required"
        )
    stop = stop or threading.Event()
    child, next_run, started = None, 0, 0
    try:
        while not stop.is_set():
            active = admitted()
            if child is not None:
                if not active:
                    stop_child(child)
                    child = None
                    next_run = 0
                elif child.poll() is not None:
                    if child.returncode != 0:
                        raise RuntimeError(
                            "Official Moodle cron failed; inspect its native log"
                        )
                    child = None
            if active and child is None and time.monotonic() >= next_run:
                # Refuse a silent sendmail fallback if the private capture is unavailable.
                ready_deadline = time.monotonic() + 30
                while not stop.is_set() and admitted():
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", int(smtp_port)), timeout=1
                        ):
                            break
                    except OSError:
                        if time.monotonic() >= ready_deadline:
                            raise RuntimeError(
                                "Private SMTP capture is unavailable"
                            ) from None
                        stop.wait(0.25)
                else:
                    continue
                child = subprocess.Popen(
                    [str(php), str(script), "--keep-alive=0"],
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
                started = time.monotonic()
                next_run = started + interval
            stop.wait(0.25)
    finally:
        if child is not None:
            stop_child(child)


def main(php, program, *, smtp_port=18613):
    from .config import Bindings, read_mail_config

    bindings, config = Bindings.from_env(), read_mail_config()
    clock = bindings.clock_class()(config["attempt_ledger"])

    def admitted():
        actual = clock.at_native_event(
            config["attempt_id"], clock.clock.monotonic_ns(), clock.clock.boot_id()
        )
        return actual.get("admitted") is True

    stop = threading.Event()

    def terminate(*_):
        stop.set()

    old = {
        sig: signal.signal(sig, terminate) for sig in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        run(php, program, admitted, smtp_port=smtp_port, stop=stop)
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)

"""Durable, capability-separated web service for fictional claims sessions."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen
import zipfile

from .engine import Invalid, Workbench
from . import incoming
from .mail_exchange import MailExchange

PDFJS = Path(__file__).with_name("node_modules") / "pdfjs-dist"
PDFJS_ROUTE = "/vendor/pdfjs/"


def pdfjs_file(name: str) -> Path:
    relative = PurePosixPath(name)
    if name in {"pdf.min.mjs", "pdf.worker.min.mjs"}:
        return PDFJS / "legacy" / "build" / name
    if (
        len(relative.parts) == 2
        and relative.parts[0] == "standard_fonts"
        and relative.suffix in {".ttf", ".pfb"}
        and str(relative) == name
        and "\\" not in name
    ):
        return PDFJS / relative
    raise FileNotFoundError(name)


COOKIE = "aster_session"
MAX_BODY = 3 * 1024 * 1024


class Store:
    def __init__(self, root: Path, ttl: int, capacity: int):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.ttl, self.capacity = ttl, capacity
        self.lock = threading.RLock()
        self.locks_guard = threading.Lock()
        self.session_locks = {}

    def request_lock(self, path: str, cookie: str):
        parts = path.strip("/").split("/")
        sid = None
        if parts[:2] == ["api", "sessions"] and len(parts) in (3, 4):
            sid = parts[2]
        elif path not in ("/api/sessions", "/launch"):
            try:
                sid = SimpleCookie(cookie)[COOKIE].value.split(".", 1)[0]
            except (CookieError, KeyError):
                pass
        if sid is None:
            return self.lock
        if not self.path(sid).is_file():
            return self.lock
        with self.locks_guard:
            return self.session_locks.setdefault(sid, threading.RLock())

    def path(self, sid: str) -> Path:
        if (
            not isinstance(sid, str)
            or not len(sid) == 32
            or any(c not in "0123456789abcdef" for c in sid)
        ):
            raise KeyError("Session unavailable")
        return self.root / (sid + ".json")

    def load(self, sid: str) -> dict:
        record = json.loads(self.path(sid).read_text())
        if time.time() - record["created"] >= self.ttl:
            self.path(sid).unlink(missing_ok=True)
            raise KeyError("Session expired")
        return record

    def save(self, sid: str, record: dict) -> None:
        target = self.path(sid)
        staging = target.with_suffix(".tmp")
        descriptor = os.open(staging, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(record, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        staging.replace(target)

    def purge(self) -> None:
        for path in self.root.glob("*.json"):
            if time.time() - json.loads(path.read_text())["created"] >= self.ttl:
                path.unlink(missing_ok=True)
                with self.locks_guard:
                    self.session_locks.pop(path.stem, None)


def restore_assets(cache: Path, pin: dict) -> Path:
    """Fetch a fixed HF asset bundle directly on the service, never via host."""
    digest, size = pin.get("sha256"), pin.get("bytes")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("Invalid asset digest")
    if not isinstance(size, int) or not 0 < size <= 150 * 1024 * 1024:
        raise ValueError("Invalid asset size")
    target = cache / digest
    if target.is_dir():
        return target
    url = pin.get("url", "")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not (
            parsed.hostname == "huggingface.co"
            or parsed.hostname.endswith(".hf.co")
            or parsed.hostname.endswith(".huggingface.co")
        )
    ):
        raise ValueError("Pinned downloads must use the Hugging Face HTTPS CDN")
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / (digest + ".zip")
    total, hasher = 0, hashlib.sha256()
    try:
        with urlopen(url, timeout=90) as response, archive.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > size:
                    raise ValueError("Asset download exceeded its pinned size")
                hasher.update(chunk)
                output.write(chunk)
        if total != size or hasher.hexdigest() != digest:
            raise ValueError("Asset download does not match its pin")
        staging = cache / (digest + "-extract")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir()
        with zipfile.ZipFile(archive) as bundle:
            if (
                len(bundle.infolist()) > 1000
                or sum(x.file_size for x in bundle.infolist()) > 250 * 1024 * 1024
            ):
                raise ValueError("Asset bundle is too large")
            for item in bundle.infolist():
                p = PurePosixPath(item.filename)
                mode = item.external_attr >> 16
                if (
                    p.is_absolute()
                    or ".." in p.parts
                    or "\\" in item.filename
                    or (mode & 0o170000) == 0o120000
                ):
                    raise ValueError("Unsafe asset archive entry")
            bundle.extractall(staging)
        staging.replace(target)
    except Exception:
        shutil.rmtree(cache / (digest + "-extract"), ignore_errors=True)
        raise
    finally:
        archive.unlink(missing_ok=True)
    return target


def make_server(
    *,
    origin: str,
    data_root: Path,
    asset_root: Path | None = None,
    bind: str = "127.0.0.1",
    port: int = 0,
    version: str = "",
    ttl: int = 43200,
    capacity: int = 100,
    mailhub_url: str | None = None,
    mailhub_public_url: str | None = None,
    persona_settings=None,
    persona_responder=None,
) -> ThreadingHTTPServer:
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("A bare service origin is required")
    if (
        parsed.scheme == "http"
        and parsed.hostname not in {"127.0.0.1", "localhost"}
        and not parsed.hostname.endswith(".test")
    ):
        raise ValueError("HTTPS is required outside local development")
    if ttl <= 0 or capacity <= 0:
        raise ValueError("Positive session limits required")
    store = Store(data_root / "sessions", ttl, capacity)
    static = Path(__file__).with_name("static")
    origin = origin.rstrip("/")
    exchange = MailExchange(mailhub_url, mailhub_public_url, origin)
    from .persona_service import DRAIN_IDLE_SECONDS, PersonaService

    characters = PersonaService(
        store, data_root / "private-correspondence", persona_settings, persona_responder
    )
    characters.recover()

    incoming_stop = threading.Event()

    def advance_incoming(sid, record, workbench, *, persist_clock=True):
        arrivals = incoming.sync(workbench)
        record["state"] = workbench.state
        if persist_clock or arrivals:
            store.save(sid, record)
        if arrivals or record.get("incoming_mail_delayed"):
            try:
                exchange.mirror(record, workbench)
            except OSError:
                record["incoming_mail_delayed"] = True
            else:
                record.pop("incoming_mail_delayed", None)
            store.save(sid, record)
        return arrivals

    def incoming_worker():
        # Delivery also runs while the adjuster is reading another application.
        # Use the same session lock as HTTP actions and sealing.
        while not incoming_stop.wait(4):
            for path in list(store.root.glob("*.json")):
                if incoming_stop.is_set():
                    return
                sid = path.stem
                try:
                    with store.request_lock("/api/sessions/" + sid, ""):
                        record = store.load(sid)
                        if (
                            record["state"]["frozen"]
                            or not record["scenario"].get("incoming_updates")
                            or record["state"].get("incoming_clock") is None
                        ):
                            continue
                        workbench = Workbench(record["scenario"], record["state"])
                        if incoming.pending(workbench) or record.get(
                            "incoming_mail_delayed"
                        ):
                            advance_incoming(
                                sid, record, workbench, persist_clock=False
                            )
                except (FileNotFoundError, KeyError):
                    continue
                except (OSError, ValueError, TypeError) as exc:
                    logging.getLogger(__name__).error(
                        "Incoming delivery failed for %s: %s", sid, type(exc).__name__
                    )

    incoming_thread = threading.Thread(
        target=incoming_worker, daemon=True, name="claims-incoming"
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, payload, mime="application/json", headers=None):
            data = (
                payload
                if isinstance(payload, bytes)
                else json.dumps(payload, allow_nan=False).encode()
            )
            self.send_response(status)
            for key, value in {
                "Content-Type": mime,
                "Content-Length": str(len(data)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "SAMEORIGIN",
                **(headers or {}),
            }.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def body(self):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= MAX_BODY:
                raise Invalid("Request too large")
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise Invalid("A JSON object is required")
            return body

        def dispatch(self):
            try:
                self.connection.settimeout(20)
                path = urlsplit(self.path).path
                body = self.body() if self.command == "POST" else {}
                if path == "/__osworld_version" and self.command == "GET":
                    return self.send(
                        200 if version else 503, version.encode(), "text/plain"
                    )
                if path == "/_osworld/healthz" and self.command == "GET":
                    return self.send(
                        200,
                        {"ok": True, "site": "insurance", "ready": True, "status": "ok"},
                    )
                if path == "/health" and self.command == "GET":
                    return self.send(
                        200, dict(service="aster-claims", schema="aster-claims-1")
                    )
                with store.request_lock(path, self.headers.get("Cookie", "")):
                    if path == "/api/sessions" and self.command == "POST":
                        store.purge()
                        if self.headers.get("Origin"):
                            return self.send(403, dict(error="Controller endpoint"))
                        if len(list(store.root.glob("*.json"))) >= capacity:
                            return self.send(
                                503, dict(error="Session capacity reached")
                            )
                        workbench = Workbench(body["scenario"])
                        if body["scenario"].get("conversation_roles"):
                            characters.configured()
                        if body.get("asset_bundle"):
                            files = restore_assets(
                                data_root / "asset-cache", body["asset_bundle"]
                            )
                        elif asset_root is not None:
                            files = asset_root.resolve()
                        else:
                            raise Invalid("A pinned asset bundle is required")
                        for doc in body["scenario"]["documents"]:
                            rel = PurePosixPath(doc["file"])
                            if (
                                rel.is_absolute()
                                or ".." in rel.parts
                                or not (files / str(rel)).is_file()
                            ):
                                raise Invalid(
                                    "The scenario contains a missing or unsafe document file"
                                )
                        sid = secrets.token_hex(16)
                        record = dict(
                            created=time.time(),
                            scenario=body["scenario"],
                            state=workbench.state,
                            key=secrets.token_urlsafe(32),
                            launch=secrets.token_urlsafe(32),
                            browser=None,
                            assets=str(files),
                            mailbox=secrets.token_hex(20),
                            mail_cursor=0,
                            mail_mirrored=[],
                        )
                        exchange.seed(record, workbench)
                        store.save(sid, record)
                        return self.send(
                            201,
                            dict(
                                session=sid,
                                operator_key=record["key"],
                                launch_path="/launch?token=" + record["launch"],
                                scenario_id=workbench.scenario["id"],
                            ),
                        )
                    if path == "/launch" and self.command == "GET":
                        token = parse_qs(urlsplit(self.path).query).get("token", [""])[
                            0
                        ]
                        match = None
                        for file in store.root.glob("*.json"):
                            try:
                                candidate = store.load(file.stem)
                            except (KeyError, FileNotFoundError):
                                continue
                            if (
                                candidate["launch"]
                                and time.time() - candidate["created"] < 1800
                                and hmac.compare_digest(token, candidate["launch"])
                            ):
                                match = file.stem, candidate
                                break
                        if match is None:
                            return self.send(
                                403, dict(error="Entry expired or already used")
                            )
                        sid, record = match
                        record.update(launch=None, browser=secrets.token_urlsafe(32))
                        store.save(sid, record)
                        secure = "; Secure" if parsed.scheme == "https" else ""
                        return self.send(
                            303,
                            b"",
                            "text/plain",
                            {
                                "Location": "/",
                                "Set-Cookie": f"{COOKIE}={sid}.{record['browser']}; Path=/; Max-Age={ttl}; HttpOnly; SameSite=Strict{secure}",
                            },
                        )
                    parts = path.strip("/").split("/")
                    operator = parts[:2] == ["api", "sessions"] and len(parts) in (3, 4)
                    if operator:
                        sid = parts[2]
                        record = store.load(sid)
                        if not hmac.compare_digest(
                            self.headers.get("Authorization", ""),
                            "Bearer " + record["key"],
                        ):
                            return self.send(404, dict(error="Session unavailable"))
                    else:
                        try:
                            value = SimpleCookie(self.headers.get("Cookie", ""))[
                                COOKIE
                            ].value
                            sid, token = value.split(".", 1)
                            record = store.load(sid)
                            if not record["browser"] or not hmac.compare_digest(
                                token, record["browser"]
                            ):
                                raise KeyError("Session unavailable")
                        except (CookieError, KeyError, ValueError, OSError):
                            return self.send(
                                401, dict(error="Open your assigned claims session")
                            )
                    workbench = Workbench(record["scenario"], record["state"])
                    if operator:
                        if (
                            self.command == "POST"
                            and len(parts) == 4
                            and parts[3] == "pause-incoming"
                        ):
                            # Quiesce new external business before draining
                            # already accepted correspondence and sealing.
                            workbench.state["incoming_paused"] = True
                            record["state"] = workbench.state
                            store.save(sid, record)
                            return self.send(200, dict(paused=True))
                        if len(parts) == 4 and parts[3] == "correspondence":
                            if self.command == "POST" and not workbench.state["frozen"]:
                                exchange.ingest(record, workbench)
                                record["state"] = workbench.state
                                store.save(sid, record)
                                characters.schedule(sid)
                            if self.command in ("GET", "POST"):
                                jobs = workbench.state.get("persona_requests", [])
                                return self.send(
                                    200,
                                    dict(
                                        pending=sum(
                                            j["status"] in ("queued", "running")
                                            for j in jobs
                                        ),
                                        incomplete=sum(
                                            j["status"] == "incomplete" for j in jobs
                                        ),
                                        replied=sum(
                                            j["status"] == "replied" for j in jobs
                                        ),
                                        active_turn=characters.active_turn(sid),
                                        **({"drain_idle_seconds": DRAIN_IDLE_SECONDS}
                                           if self.command == "POST" else {}),
                                    ),
                                )
                        if (
                            self.command == "POST"
                            and len(parts) == 4
                            and parts[3] == "stop"
                        ):
                            if not workbench.state["frozen"]:
                                # Import already-sent mail, without delivering future
                                # replies, approvals or bank events after Creator stops.
                                exchange.ingest(record, workbench)
                                exchange.seal_egress(record, workbench)
                            for job in workbench.state.get("persona_requests", []):
                                if job["status"] in ("queued", "running"):
                                    from .persona_service import record_failure
                                    record_failure(job, "sealed", "SealedBeforeReply")
                                    job.update(
                                        status="incomplete",
                                        error_type="SealedBeforeReply",
                                    )
                            workbench.freeze()
                            record["state"] = workbench.state
                            store.save(sid, record)
                            return self.send(200, dict(frozen=True))
                        if self.command == "GET" and len(parts) == 3:
                            if not workbench.state["frozen"]:
                                return self.send(
                                    409, dict(error="Seal the session before export")
                                )
                            evidence = workbench.evidence()
                            evidence["mail_egress"] = record.get(
                                "mail_egress",
                                {
                                    "version": "mailhub-egress-1",
                                    "status": (
                                        "incomplete" if exchange.backend else "disabled"
                                    ),
                                    "last_seq": 0,
                                    "events": [],
                                    "files": {},
                                    "issues": (
                                        ["Mail egress was not captured"]
                                        if exchange.backend
                                        else []
                                    ),
                                },
                            )
                            return self.send(200, evidence)
                        if self.command == "DELETE" and len(parts) == 3:
                            store.path(sid).unlink()
                            exchange.release(record)
                            return self.send(200, dict(released=True))
                        return self.send(404, dict(error="Not found"))
                    # External submissions are persisted before an adjuster's
                    # action, including one subsequently rejected as invalid.
                    # Operator stop/export never advances the live case clock.
                    if path in ("/api/state", "/api/report", "/api/action"):
                        advance_incoming(sid, record, workbench)
                    if self.command == "GET":
                        if path == "/":
                            return self.send(
                                200,
                                (static / "index.html").read_bytes(),
                                "text/html; charset=utf-8",
                            )
                        if path in ("/app.js", "/style.css"):
                            return self.send(
                                200,
                                (static / path[1:]).read_bytes(),
                                (
                                    "text/javascript; charset=utf-8"
                                    if path.endswith(".js")
                                    else "text/css; charset=utf-8"
                                ),
                            )
                        if path.startswith(PDFJS_ROUTE):
                            asset = pdfjs_file(path.removeprefix(PDFJS_ROUTE))
                            mime = (
                                "text/javascript"
                                if asset.suffix == ".mjs"
                                else mimetypes.guess_type(asset.name)[0]
                                or "application/octet-stream"
                            )
                            return self.send(200, asset.read_bytes(), mime)
                        if path == "/api/state":
                            state = workbench.public()
                            state["mailhub_url"] = exchange.browser_url(record)
                            if record.get("incoming_mail_delayed"):
                                state["mail_warning"] = (
                                    "New records are saved here. MailHub delivery is delayed; check updates to retry."
                                )
                            return self.send(200, state)
                        if path == "/api/report":
                            if not workbench.state["frozen"]:
                                exchange.ingest(record, workbench)
                                workbench.event(
                                    "handover_export",
                                    None,
                                    message_count=len(workbench.state["messages"]),
                                )
                                store.save(sid, record)
                                characters.schedule(sid)
                            return self.send(
                                200,
                                json.dumps(workbench.public(), indent=2).encode(),
                                headers={
                                    "Content-Disposition": 'attachment; filename="claims-handover.json"'
                                },
                            )
                        if len(parts) == 2 and parts[0] == "files":
                            doc = workbench.document(parts[1])
                            file = Path(record["assets"]) / doc.get(
                                "file", doc.get("filename", "document")
                            )
                            mime = (
                                doc.get("mime")
                                or mimetypes.guess_type(file.name)[0]
                                or "application/octet-stream"
                            )
                            name = re_filename(doc.get("filename", file.name))
                            encoded_name = quote(
                                doc.get("filename", file.name), safe=""
                            )
                            disposition = (
                                "attachment"
                                if "download" in parse_qs(urlsplit(self.path).query)
                                else "inline"
                            )
                            return self.send(
                                200,
                                (
                                    base64.b64decode(
                                        workbench.state["uploads"][doc["id"]][
                                            "content_base64"
                                        ]
                                    )
                                    if doc.get("uploaded")
                                    else file.read_bytes()
                                ),
                                mime,
                                {
                                    "Content-Disposition": f"{disposition}; filename=\"{name}\"; filename*=UTF-8''{encoded_name}"
                                },
                            )
                    elif self.command == "POST" and path == "/api/action":
                        if self.headers.get("Origin") != origin:
                            return self.send(
                                403, dict(error="Same-origin request required")
                            )
                        warning = None
                        if body.get("op") == "check_updates":
                            try:
                                exchange.ingest(record, workbench)
                            except OSError:
                                warning = "MailHub is temporarily unavailable. Workspace updates remain available; retry to import sent mail."
                        result = workbench.act(body)
                        if warning:
                            result["warning"] = warning
                        record["state"] = workbench.state
                        # A mail outage must never discard an accepted ledger action.
                        store.save(sid, record)
                        try:
                            exchange.mirror(record, workbench)
                        except OSError:
                            result["warning"] = (
                                "Records saved. MailHub delivery is delayed; check updates to retry."
                            )
                        else:
                            store.save(sid, record)
                        characters.schedule(sid)
                        return self.send(200, result)
                    return self.send(404, dict(error="Not found"))
            except (
                Invalid,
                ValueError,
                TypeError,
                IndexError,
                zipfile.BadZipFile,
            ) as exc:
                return self.send(400, dict(error=str(exc)[:300]))
            except (KeyError, FileNotFoundError):
                return self.send(404, dict(error="Session or resource unavailable"))
            except Exception as exc:
                return self.send(
                    503, dict(error="Service operation failed: " + type(exc).__name__)
                )

        do_GET = do_POST = do_DELETE = dispatch

    server = ThreadingHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    incoming_thread.start()
    server.characters = characters
    original_close = server.server_close

    def close():
        incoming_stop.set()
        incoming_thread.join(timeout=30)
        characters.close()
        original_close()

    server.server_close = close
    return server


def re_filename(name: str) -> str:
    return (
        "".join(
            c for c in Path(name).name if c.isascii() and (c.isalnum() or c in "._- ")
        )[:160]
        or "document"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--bind", default=os.getenv("BIND", "0.0.0.0"))
    args = parser.parse_args()
    root = os.environ.get("INSURANCE_ASSET_ROOT")
    server = make_server(
        origin=os.environ["INSURANCE_PUBLIC_ORIGIN"],
        data_root=Path(os.environ["INSURANCE_DATA_ROOT"]),
        asset_root=Path(root) if root else None,
        bind=args.bind,
        port=args.port,
        version=os.environ["OSWORLD_DEV_WEB_COMMIT"],
        ttl=int(os.getenv("INSURANCE_SESSION_TTL_SECONDS", "43200")),
        capacity=int(os.getenv("INSURANCE_MAX_SESSIONS", "100")),
        mailhub_url=os.getenv("MAILHUB_URL"),
        mailhub_public_url=os.getenv("MAILHUB_PUBLIC_URL"),
    )
    server.serve_forever()


if __name__ == "__main__":
    main()

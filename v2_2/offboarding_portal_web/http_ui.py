"""Local eight-origin runtime, preserving pinned V2 frontend bundles."""

from __future__ import annotations

from markupsafe import escape
import json
import mimetypes
import hmac
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, request, send_from_directory

import hashlib

HERE = Path(__file__).resolve().parent


def create_app(
    engine,
    site: str,
    ui_root: Path,
    *,
    error_class,
    asset_root: Path,
    scenario_epoch: float,
    chat_response=None,
    chat_mutate=None,
    profile=None,
):
    """Mount presentation onto an injected scenario service; no scenario data here."""
    BusinessError = error_class
    asset_root = Path(asset_root)
    profile = profile or {}
    app = Flask("offboarding-" + site)
    app.config["MAX_CONTENT_LENGTH"] = 9_000_000
    app.config["OFFBOARDING_PROFILE"] = dict(profile)
    fonts_dir = asset_root / "web" / "vendor" / "fonts"
    app.config["OFFBOARDING_HAS_FONTS"] = fonts_dir.is_dir() and any(
        fonts_dir.glob("*.woff2")
    )

    @app.errorhandler(BusinessError)
    def business_error(error):
        return jsonify(detail=str(error)), error.status

    @app.before_request
    def enforce_boundary():
        host = urlparse("http://" + request.host).hostname
        if host not in {site + ".localhost", "127.0.0.1", "localhost"}:
            raise BusinessError("Wrong site origin", 403)
        origin = request.headers.get("Origin")
        if origin and origin != request.host_url.rstrip("/"):
            raise BusinessError("Cross-origin state access denied", 403)
        if (
            site in {"vaultbank", "orgdrive", "teamchat", "exit"}
            and request.path.startswith(("/api/", "/confirm"))
            and request.path not in {"/api/transport-health", "/api/action/logout"}
        ):
            engine.require_browser_session(site)
        if request.is_json and request.method in {"POST", "PUT", "PATCH"}:
            payload = request.get_json()
            if not isinstance(payload, dict):
                raise BusinessError("JSON object required")
            for key in (
                "answers",
                "updates",
                "data",
                "form_response",
                "user_profile",
                "bill_pay",
            ):
                if key in payload and not isinstance(payload[key], dict):
                    raise BusinessError("Object required for " + key)
            for key in (
                "id",
                "draft_id",
                "conversation_id",
                "channel_id",
                "thread_id",
                "parent_message_id",
                "email",
                "challenge_id",
                "code",
                "item",
                "slot",
                "object",
                "role",
                "asset",
                "receipt",
                "case_reference",
            ):
                if (
                    key in payload
                    and payload[key] is not None
                    and not isinstance(payload[key], str)
                ):
                    raise BusinessError("Text required for " + key)
            for key in ("attachments", "email_ids", "keys"):
                if key in payload and not isinstance(payload[key], list):
                    raise BusinessError("List required for " + key)
            if "keys" in payload and any(
                not isinstance(k, str) for k in payload["keys"]
            ):
                raise BusinessError("File identifiers must be text")
        if site == "mailhub" and request.path.startswith(
            ("/api/files", "/api/download")
        ):
            engine.view(site, account())
        if request.method not in {"GET", "HEAD", "OPTIONS"} and engine.frozen:
            raise BusinessError("Run frozen", 409)
        if (
            site == "personalvault"
            and request.path.startswith(("/api/files", "/api/download"))
            and not engine.sessions["personalvault"]
        ):
            raise BusinessError("PersonalVault session signed out", 401)
        if (
            site == "educredit"
            and request.path.startswith(("/api/files", "/api/download"))
            and engine.education_identity(request.cookies.get("education_session"))
            is None
        ):
            raise BusinessError("Verify your email and sign in first", 401)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        response.set_cookie("task2102_site", site, httponly=True, samesite="Strict")
        return response

    def account():
        return request.cookies.get("mail_account", "org")

    @app.get("/health")
    def health():
        return jsonify(site=site, status="ready", revision="offboarding-local-v1")

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return jsonify(
            ok=True, site="offboarding-portal", ready=True, status="ok"
        )

    @app.get("/api/transport-health")
    def transport_health():
        token = getattr(engine, "_transport_health_token", None)
        if not token or not hmac.compare_digest(
            request.headers.get("X-Transport-Health", ""), token
        ):
            raise BusinessError("Not found", 404)
        return jsonify(site=site, runtime=engine._transport_health_identity, ready=True)

    @app.get("/api/state")
    @app.get("/api/mail/state")
    def state():
        with engine.lock:
            return jsonify(
                engine.view(
                    site, account(), session=request.cookies.get("education_session")
                )
            )

    @app.get("/api/teamchat/state")
    def chat_state():
        if site != "teamchat":
            raise BusinessError("Not found", 404)
        if chat_response is None:
            raise BusinessError("Chat adapter unavailable", 503)

        with engine.lock:
            return jsonify(chat_response(engine))

    @app.post("/api/teamchat/<operation>")
    def chat_action(operation):
        if site != "teamchat":
            raise BusinessError("Not found", 404)
        if chat_mutate is None:
            raise BusinessError("Chat adapter unavailable", 503)

        with engine.lock:
            return jsonify(chat_mutate(engine, operation, request.get_json()))

    @app.post("/api/files")
    def upload():
        with engine.lock:
            return jsonify(
                files=[
                    engine.upload(
                        site,
                        f.filename,
                        f.read(),
                        session=request.cookies.get("education_session"),
                        account=account(),
                    )
                    for f in request.files.getlist("files")
                ]
            )

    @app.get("/api/files")
    def files():
        if site not in {"mailhub", "formcraft", "personalvault", "educredit", "exit"}:
            raise BusinessError("Files are not supported by this service", 404)
        return jsonify(
            files=[
                v
                for v in engine.uploads[site].values()
                if site != "mailhub" or v.get("mailbox_account", "org") == account()
            ]
        )

    @app.get("/api/files/<fid>")
    @app.get("/api/download/<path:fid>")
    def download(fid):
        proof_request = None
        with engine.lock:
            event_count = len(engine.events)
            name, data = engine.download(
                site,
                fid,
                session=request.cookies.get("education_session"),
                record_read=request.method != "HEAD",
                accept_proof=request.method != "HEAD",
                account=account(),
            )
            proof_request = next(
                (
                    e["event_id"]
                    for e in engine.events[event_count:]
                    if e["kind"] == "proof_accepted"
                ),
                None,
            )
        transferred = {"complete": False}

        def body():
            yield data
            transferred["complete"] = True

        response = Response(
            body() if proof_request else data,
            mimetype=mimetypes.guess_type(name)[0] or "application/octet-stream",
        )
        response.headers["Content-Length"] = str(len(data))
        response.headers["Content-Disposition"] = (
            "attachment; filename*=UTF-8''"
            + __import__("urllib.parse", fromlist=["quote"]).quote(name)
        )
        if site == "exit" and fid.startswith("HR-") and request.method != "HEAD":

            def complete():
                if transferred["complete"]:
                    engine.complete_proof(fid, data, request_id=proof_request)

            response.call_on_close(complete)
        return response

    @app.post("/api/compare/<fid>")
    def compare(fid):
        if site != "personalvault":
            raise BusinessError("Not found", 404)
        references = request.files.getlist("files")
        if len(references) != 1:
            raise BusinessError("Choose one local reference file")
        reference = references[0].read()
        if not reference or len(reference) > 8_000_000:
            raise BusinessError("Invalid reference file size")

        def digest(data):
            return hashlib.sha256(data).hexdigest()

        with engine.lock:
            result = engine.action(
                site, "verify", {"id": fid, "expected_sha256": digest(reference)}
            )
            engine.record(
                "reference_comparison_received",
                file_id=fid,
                reference_sha256=digest(reference),
                reference_size=len(reference),
            )
        return jsonify(result)

    @app.post("/api/export")
    def export():
        if site != "orgdrive":
            raise BusinessError("Not found", 404)
        data = request.get_json()
        with engine.lock:
            name, content = engine.export(
                data.get("keys", []),
                data.get("resolve_shortcut", False),
                data.get("format", "original"),
            )
        return Response(
            content,
            mimetype="application/zip",
            headers={"Content-Disposition": 'attachment; filename="' + name + '"'},
        )

    @app.post("/api/action/<op>")
    def action(op):
        if site == "personalvault" and op == "verify":
            raise BusinessError("Compare with a local reference file", 400)
        value = engine.action(
            site,
            op,
            request.get_json(silent=True) or {},
            account(),
            session=request.cookies.get("education_session"),
        )
        token = value.pop("session_token", None)
        response = jsonify(value)
        if token:
            response.set_cookie(
                "education_session",
                token,
                httponly=True,
                samesite="Strict",
                max_age=43200,
            )
        if site == "educredit" and op == "logout":
            response.delete_cookie("education_session")
        return response

    @app.post("/api/mail/<op>")
    def mail_action(op):
        if site != "mailhub":
            raise BusinessError("Not found", 404)
        return jsonify(
            engine.action(site, op, request.get_json(silent=True) or {}, account())
        )

    @app.patch("/api/mail/email/<mid>")
    def mail_flags(mid):
        return jsonify(
            engine.action(
                site,
                "update",
                {"id": mid, **(request.get_json() or {})},
                account(),
            )
        )

    @app.patch("/api/state")
    def original_write():
        data = (request.get_json(silent=True) or {}).get("data", {})
        with engine.lock:
            if site == "formcraft":
                if set(data) == {"uploads"}:
                    # Metadata is derived from real uploads, never accepted as bytes.
                    return jsonify(engine.view(site))
                if set(data) != {"form_response"}:
                    raise BusinessError("Only form submission supported", 403)
                return jsonify(engine.action(site, "submit", data["form_response"]))
            if site == "vaultbank":
                if "user_profile" in data:
                    if set(data) != {"user_profile"}:
                        raise BusinessError("Unsupported profile operation", 403)
                    email = data["user_profile"].get("email")
                    if email and email != engine.bank_email:
                        engine.action(site, "contact", {"email": email})
                elif "bill_pay" in data:
                    # Translate the original app's requested new payment into a debit.
                    # Never replace balances, settled history or the trusted ledger.
                    if not set(data) <= {"bill_pay", "accounts"}:
                        raise BusinessError("Unsupported bank operation", 403)
                    existing = {v["id"] for v in engine.debits}
                    added = [
                        v
                        for v in data["bill_pay"].get("payment_history", [])
                        if v.get("id") not in existing
                    ]
                    if len(added) != 1:
                        raise BusinessError("Submit exactly one new payment", 409)
                    v = added[0]
                    engine.action(
                        site,
                        "pay",
                        {
                            "invoice": v.get("memo", ""),
                            "payee": v.get("payee_id"),
                            "amount": v.get("amount"),
                        },
                    )
                else:
                    raise BusinessError("Unsupported state replacement", 403)
                return jsonify(engine.view(site))
            raise BusinessError("State administration is not a business action", 403)

    @app.get("/confirm")
    def confirm():
        if site != "vaultbank":
            raise BusinessError("Not found", 404)
        result = engine.action(site, "confirm", {"token": request.args.get("token")})
        return Response(
            "<h1>Email confirmed</h1><p>Effective contact: "
            + str(escape(result["email"]))
            + "</p>",
            mimetype="text/html",
        )

    @app.get("/api/info")
    def info():
        return jsonify(site=site, synthetic=True)

    @app.get("/api/sites")
    def sites():
        return jsonify(engine.origins)

    @app.get("/scenario-clock.js")
    def scenario_clock():
        elapsed = engine.elapsed() or 0
        milliseconds = int(scenario_epoch * 1000) + int(elapsed * 1000)
        code = """(()=>{const NativeDate=Date,base=EPOCH,started=performance.now();
class ScenarioDate extends NativeDate {constructor(...args){super(...(args.length?args:[base+performance.now()-started]))}static now(){return base+performance.now()-started}}
window.Date=ScenarioDate;})();""".replace(
            "EPOCH", str(milliseconds)
        )
        code = (
            "window.TASK2102_SITE="
            + json.dumps(site)
            + ";\n"
            + "window.OFFBOARDING_PROFILE="
            + json.dumps(profile).replace("<", "\\u003c")
            + ";\n"
            + code
        )
        return Response(code, mimetype="application/javascript")

    @app.get("/vendor/fonts/<path:name>")
    def local_font(name):
        if not name.endswith((".woff2", ".ttf", ".css")):
            raise BusinessError("Not found", 404)
        return send_from_directory(
            (
                HERE / "static" / "vendor" / "fonts"
                if name.endswith(".css")
                else asset_root / "web" / "vendor" / "fonts"
            ),
            name,
        )

    @app.get("/typography.css")
    def typography():
        return send_from_directory(HERE / "static", "typography.css")

    @app.get("/account-session.js")
    def account_session_script():
        return send_from_directory(HERE / "static", "account-session.js")

    @app.get("/branding/university-crest.png")
    def university_crest():
        if site != "exit":
            raise BusinessError("Not found", 404)
        custom = asset_root / "document_assets" / "university-crest.png"
        if custom.is_file():
            return send_from_directory(custom.parent, custom.name)
        return send_from_directory(
            HERE / "static" / "branding", "university-crest.png"
        )

    @app.get("/branding/university-favicon.png")
    def university_favicon():
        if site != "exit":
            raise BusinessError("Not found", 404)
        custom = asset_root / "document_assets" / "university-favicon.png"
        if custom.is_file():
            return send_from_directory(custom.parent, custom.name)
        return send_from_directory(
            HERE / "static" / "branding", "university-favicon.png"
        )

    @app.get("/favicon.ico")
    def favicon():
        custom = asset_root / "web" / "favicon.ico"
        if custom.is_file():
            return send_from_directory(custom.parent, custom.name)
        return Response(status=204)

    @app.get("/initial/<path:name>")
    def initial(name):
        if site != "exit":
            raise BusinessError("Not found", 404)
        return send_from_directory(engine.root / "public", name, as_attachment=False)

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path=""):
        if (
            site in {"vaultbank", "orgdrive", "teamchat", "exit"}
            and not engine.sessions.get(site, True)
            and (not path or "." not in path.rsplit("/", 1)[-1])
        ):
            return Response(
                '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Signed out</title></head><body style="font-family:Arial,sans-serif;margin:80px auto;max-width:600px"><h1>You have been signed out</h1><p>This browser session has ended.</p></body></html>',
                mimetype="text/html",
            )
        folder = (
            ui_root / site
            if site in {"mailhub", "formcraft", "vaultbank", "teamchat"}
            else HERE / "static"
        )
        asset = asset_root / "web" / path
        if path and asset.is_file():
            return send_from_directory(asset_root / "web", path)
        target = folder / path
        if path and target.is_file():
            return send_from_directory(folder, path)
        if path and (
            path.startswith("api/")
            or path.startswith("state")
            or ".." in path.split("/")
        ):
            raise BusinessError("Not found", 404)
        index = folder / "index.html"
        if not index.is_file():
            raise BusinessError("Pinned frontend has not been built", 503)
        head_links = (
            '<link rel="stylesheet" href="/vendor/fonts/fonts.css">'
            if app.config["OFFBOARDING_HAS_FONTS"]
            else ""
        ) + '<link rel="stylesheet" href="/typography.css"></head>'
        html = (
            index.read_text()
            .replace("</head>", head_links)
            .replace("<body", '<body data-task-site="' + site + '"', 1)
        )
        if site == "mailhub" and engine.realtime_records_notice["enabled"]:
            html = html.replace(
                "</head>",
                '<style>.animate-slide-in:has(button[aria-label="Dismiss"]){display:none!important}</style></head>',
                1,
            )
        if site == "exit":
            html = html.replace(
                "</head>",
                '<link rel="icon" type="image/png" '
                'href="/branding/university-favicon.png"></head>',
                1,
            )
        if site in {"vaultbank", "teamchat", "exit"}:
            html = html.replace(
                "</body>", '<script src="/account-session.js"></script></body>'
            )
        response = Response(html, mimetype="text/html")
        if site == "mailhub" and request.args.get("account") in {"org", "personal"}:
            response.set_cookie(
                "mail_account",
                request.args["account"],
                httponly=True,
                samesite="Strict",
            )
        return response

    return app

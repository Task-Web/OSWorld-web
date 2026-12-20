"""The requesting student uses only their received native recovery message.

No model receives credentials. Password changes and login use Moodle's ordinary
forms in a separate cookie session, after SMTP delivery has returned.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
from html.parser import HTMLParser
import json
import os
import re
import secrets
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx


class Form(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.forms, self.current = [], None
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = {"action": attrs.get("action", ""), "fields": {}}
            self.forms.append(self.current)
        elif tag == "input" and self.current is not None and attrs.get("name"):
            if attrs.get("type") not in {"button", "reset", "checkbox", "radio"} and (
                attrs.get("type") != "submit" or attrs["name"] == "submitbutton"
            ):
                self.current["fields"][attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None

    def with_fields(self, *names):
        matches = [f for f in self.forms if set(names) <= f["fields"].keys()]
        if len(matches) != 1:
            raise RuntimeError("The native student form is unavailable or ambiguous")
        return matches[0]


def message_action(mail, origin, username):
    """Identify a native reset link or individually addressed temporary credential."""
    body = html.unescape(mail.get("body", ""))
    links = re.findall(r'https?://[^\s<>"\']+', body)
    links = [u.rstrip(".,;)") for u in links]
    tokens = [
        u
        for u in links
        if urlsplit(u).path == "/login/forgot_password.php"
        and urlsplit(u)._replace(path="", query="", fragment="").geturl() == origin
        and set(parse_qs(urlsplit(u).query)) == {"token"}
        and re.fullmatch(
            r"[A-Za-z0-9]{20,128}", parse_qs(urlsplit(u).query)["token"][0]
        )
    ]
    if len(set(tokens)) == 1:
        return {"kind": "reset_link", "url": tokens[0]}
    visible = html.unescape(re.sub(r"<[^>]*>", " ", body))
    match = re.search(
        r"(?:temporary\s+|initial\s+|new\s+)?(?:password|passcode)\s*(?:is\s*)?[:=\-]\s*[`\"']?([^\s<>`\"']{8,128})",
        visible,
        re.I,
    )
    if match and re.search(r"\b" + re.escape(username) + r"\b", body):
        return {"kind": "temporary", "password": match[1]}
    return None


def use_native_forms(
    origin,
    action,
    username,
    userid,
    courseid,
    password,
    *,
    transport=None,
    resume=False,
):
    """Return only after an independent login proves the student's own identity."""
    headers = {
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-User": "?1",
        "Origin": origin,
        "Host": urlsplit(origin).netloc,
    }
    local = "http://127.0.0.1:" + str(urlsplit(origin).port or 80)

    def path(url, previous=origin + "/"):
        value = urlsplit(urljoin(previous, url))
        if value._replace(path="", query="", fragment="").geturl() != origin:
            raise RuntimeError("Native student navigation left this Moodle origin")
        return value.path + ("?" + value.query if value.query else "")

    def request(client, method, url, data=None):
        target = urljoin(origin + "/", url)
        response = client.request(
            method,
            local + path(target),
            data=data,
            headers={**headers, "Referer": target},
        )
        for _ in range(10):
            if not response.is_redirect:
                response.raise_for_status()
                return response
            target = urljoin(target, response.headers["Location"])
            response = client.get(
                local + path(target), headers={**headers, "Referer": target}
            )
        raise RuntimeError("Native student navigation did not finish")

    def submit(client, response, names, values):
        form = Form(response.text).with_fields(*names)
        fields = {**form["fields"], **values}
        if not fields.get("sesskey") and "logintoken" not in fields:
            raise RuntimeError("Native student form has no session CSRF token")
        target = form["action"] or response.request.url.path
        return request(client, "POST", target, fields)

    def login(client, secret):
        page = request(client, "GET", "/login/index.php")
        return submit(
            client,
            page,
            ["username", "password", "logintoken"],
            {"username": username, "password": secret},
        )

    def verify_login():
        with httpx.Client(
            timeout=30, trust_env=False, follow_redirects=False, transport=transport
        ) as client:
            result = login(client, password)
            if any("logintoken" in f["fields"] for f in Form(result.text).forms):
                return False
            profile = request(client, "GET", "/user/edit.php")
            identity = Form(profile.text).with_fields("id", "email")["fields"]
            if str(identity["id"]) != str(userid):
                raise RuntimeError("The student session belongs to another account")
            if courseid is not None:
                course = request(client, "GET", "/course/view.php?id=" + str(courseid))
                if (
                    "/login/logout.php" not in course.text
                    or 'id="page-course-view-' not in course.text
                ):
                    raise RuntimeError("The recovered student cannot open the course")
        return True

    # A dropped response may occur after Moodle consumes the one-time token.
    # Reuse this private pending password to verify that completed action first.
    if resume and verify_login():
        return True
    with httpx.Client(
        timeout=30, trust_env=False, follow_redirects=False, transport=transport
    ) as client:
        if action["kind"] == "reset_link":
            page = request(client, "GET", action["url"])
            if "There is no record of that reset request" in page.text or (
                "password reset link" in page.text and "has expired" in page.text
            ):
                return False
            form = Form(page.text).with_fields(
                "username", "token", "password", "password2"
            )
            if form["fields"]["username"] != username:
                raise ValueError(
                    "The received native recovery token names another student"
                )
            submit(
                client,
                page,
                ["token", "password", "password2"],
                {
                    "password": password,
                    "password2": password,
                    "logoutothersessions": "1",
                },
            )
        else:
            page = login(client, action["password"])
            if any("logintoken" in f["fields"] for f in Form(page.text).forms):
                return False
            submit(
                client,
                page,
                ["password", "newpassword1", "newpassword2"],
                {
                    "password": action["password"],
                    "newpassword1": password,
                    "newpassword2": password,
                    "logoutothersessions": "1",
                },
            )
    # A reset success page alone is insufficient: authenticate with the new
    # password in a fresh session, then inspect our own native profile and course.
    if not verify_login():
        raise RuntimeError("Native recovery did not establish the new student login")
    return True


async def run_pending(extension):
    """Serialize this mailbox's student action across concurrent event polls."""
    lock = getattr(extension, "student_recovery_lock", None)
    if lock is None:
        extension.student_recovery_lock = lock = asyncio.Lock()
    async with lock:
        await _run_pending(extension)


async def _run_pending(extension):
    """One student action per real source; called from the existing event poll."""
    if extension.clock.status(extension.attempt).get("status") != "running":
        return
    # The student requested recovery in the scenario. Other cohort members and
    # arbitrary incoming links never gain an autonomous account operation.
    from .runtime import BINDINGS, roles
    from .smtp_delivery import native_accounts

    person = roles().get("phys090_s2609102", {})
    username, email = person.get("username"), person.get("email", "").casefold()
    if username != "s2609102" or not email:
        return
    from runtime.production.integration.config import moodle_state

    teacher = await extension.state()
    originals = [
        m
        for m in teacher.data.get("emails", [])
        if m.get("from", {}).get("email", "").casefold() == email
        and {r.get("email", "").casefold() for r in m.get("to", [])}
        == {extension.config["teacher"].casefold()}
    ]
    if not originals:
        return
    originals.sort(key=lambda m: (m.get("timestamp") or "", m["id"]))
    origin = extension.config["moodle_url"].rstrip("/")
    index = teacher.data.get("_v9_system_deliveries", {})
    sources = []
    for key, row in index.items():
        box = await extension.context.store.get_state(row["mailbox_identity"])
        if box.data.get("user", {}).get("email", "").casefold() != email:
            continue
        receipt = box.data.get("_v9_delivery_receipts", {}).get(key, {})
        mail = receipt.get("canonical_mail", {})
        if (
            receipt.get("committed") is True
            and receipt.get("native_committed") is True
            and mail.get("id") == row["message_id"]
        ):
            sources.append((key, mail))
    for row in teacher.data.get("sent_log", []):
        clock = row.get("native_commit_clock") or {}
        if extension.clock.at_native_event(
            extension.attempt, clock.get("monotonic_ns"), clock.get("boot_id")
        )["admitted"]:
            sources.append(("teacher:" + row["email"]["id"], row["email"]))
    done = teacher.data.get("_v9_student_recovery", {}).get(username, {})
    for key, mail in sorted(
        sources, key=lambda item: item[1].get("timestamp", ""), reverse=True
    ):
        if (
            {r.get("email", "").casefold() for r in mail.get("to", [])} != {email}
            or mail.get("cc")
            or mail.get("bcc")
            or key in done.get("handled_sources", [])
        ):
            continue
        action = message_action(mail, origin, username)
        if not action or (
            action["kind"] == "reset_link" and not key.startswith("moodle-smtp:")
        ):
            continue
        native = await asyncio.to_thread(moodle_state, "guard")
        account = native["accounts"].get(username, {})
        if (
            not account.get("confirmed")
            or account.get("suspended")
            or account.get("email", "").casefold() != email
            or account.get("auth") != "manual"
        ):
            return
        # Account recovery does not wait for a course to be created or opened.
        courses = [
            c
            for key, c in native["courses"].items()
            if c.get("idnumber") == "phys090-2026"
            and native.get("access", {})
            .get("course_access", {})
            .get(key, {})
            .get(username)
            is True
        ]
        courseid = courses[0]["id"] if len(courses) == 1 else None
        folder = BINDINGS.state_root / "mailhub/student-recovery"
        pending = folder / (hashlib.sha256(key.encode()).hexdigest() + ".json")
        resume = pending.exists()
        if (
            action["kind"] == "temporary"
            and not account.get("force_password_change")
            and not resume
        ):
            continue
        folder.mkdir(mode=0o700, exist_ok=True)
        if resume:
            saved = json.loads(pending.read_text())
            password = saved["password"]
            baseline_update = saved["baseline_update"]
            reply = saved["reply"]
        else:
            password = "Aa1!" + secrets.token_hex(20)
            baseline_update = account.get("password_update_log_id", 0)
            reply = {
                "threadId": originals[0].get("threadId", originals[0]["id"]),
                "subject": "Re: " + originals[0].get("subject", "My university login"),
            }
            with open(pending, "x", opener=lambda p, f: os.open(p, f, 0o600)) as handle:
                json.dump(
                    {
                        "password": password,
                        "baseline_update": baseline_update,
                        "reply": reply,
                    },
                    handle,
                )
        try:
            success = await asyncio.to_thread(
                use_native_forms,
                origin,
                action,
                username,
                account["id"],
                courseid,
                password,
                resume=resume,
            )
        except (httpx.HTTPError, RuntimeError, ValueError):
            raise RuntimeError(
                "Native student account recovery failed; inspect the private action stage"
            ) from None
        if extension.clock.status(extension.attempt).get("status") != "running":
            raise RuntimeError(
                "Student recovery is pending until the active attempt resumes"
            )
        after = (await asyncio.to_thread(native_accounts))[username]
        if success and (
            not after.get("password_changed")
            or after.get("force_password_change")
            or after.get("password_update_log_id", 0) <= baseline_update
            or after.get("login_log_id", 0) <= after.get("password_update_log_id", 0)
        ):
            raise RuntimeError(
                "The native password and login history did not confirm student recovery"
            )
        observation = (
            "I have used the university recovery message, chosen my own password, and signed in to my university account successfully. Thank you."
            if success
            else (
                "The university recovery link says it is no longer valid. Could you request a fresh recovery email for my account?"
                if action["kind"] == "reset_link"
                else "The temporary credential was not accepted by the university login. Could you check my individual recovery?"
            )
        )
        record = {
            "username": username,
            "student_userid": account["id"],
            "course_id": courseid,
            "own_observation": observation,
            "source_message_id": mail["id"],
            "source_delivery_key": key,
            "password_update_log_id": after.get("password_update_log_id", 0),
            "login_log_id": after.get("login_log_id", 0),
            "completed": success,
            "handled_sources": list(
                dict.fromkeys(done.get("handled_sources", []) + [k for k, _ in sources])
            ),
        }
        await extension.deliver(
            {
                "idempotency_key": "student-recovery-result:" + key,
                "envelope": {
                    "from": {"name": person["name"], "email": email},
                    **reply,
                    "body": observation,
                },
            }
        )

        def remember(state):
            state.data.setdefault("_v9_student_recovery", {})[username] = record
            return True

        await extension.context.store.update_state(
            extension.identity, remember, create_if_missing=False
        )
        pending.unlink()
        return

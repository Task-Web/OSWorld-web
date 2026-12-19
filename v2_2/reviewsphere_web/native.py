"""Website-owned adapters for real GitLab CE, Overleaf CE and MailHub."""

from datetime import datetime, timezone
from contextlib import contextmanager
from html.parser import HTMLParser
import base64
import fcntl
import json
import hmac
from pathlib import Path
import re
import secrets
import time
from collections import defaultdict
from threading import Lock
from urllib.parse import parse_qs, quote, urlsplit
import zipfile

import httpx
from .config import ACCOUNTS, COLLEAGUES, ACCOUNT_TITLES
from .workspace_catalog import (
    resolve_source,
    WorkspaceCatalog,
    validate_catalog,
    validate_source,
)


class NativeUpstreamError(RuntimeError):
    def __init__(self, message, status, retry_after=2):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class CSRF(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.token = None
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "meta" and attrs.get("name") in {"ol-csrfToken", "csrf-token"}:
            self.token = attrs.get("content")
        if tag == "input" and attrs.get("name") == "_csrf":
            self.token = attrs.get("value")


class NativeServices:
    def __init__(self, settings, store, *, transport=None):
        self.settings, self.store, self.transport = settings, store, transport
        self._editor_cookies = {}
        self.on_event = None
        self._editor_locks = defaultdict(Lock)

    def config(self):
        if not self.settings.native_config:
            raise RuntimeError(
                "Native research services are not configured in the web deployment"
            )
        value = json.loads(Path(self.settings.native_config).read_text())
        for service in ("gitlab", "overleaf", "mailhub", "teamchat"):
            for name in ("internal_url", "origin"):
                parsed = urlsplit(value[service][name])
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                ):
                    raise ValueError("Native service origin is invalid")
        return value

    def client(self, service):
        return httpx.Client(
            base_url=service["internal_url"],
            headers={"Host": urlsplit(service["origin"]).netloc},
            follow_redirects=True,
            timeout=60,
            transport=self.transport,
            trust_env=False,
        )

    def provision_slides(self, sid, accounts, config, sources=None):
        service = config.get("slides")
        if not service:
            return []
        wanted = self.store.session(sid)["context"].get("presentations", [])
        if not isinstance(wanted, list) or len(wanted) > 12:
            raise ValueError("Invalid presentation library")
        headers = {"Authorization": "Bearer " + service["operator_token"]}
        with self.client(service) as client:
            existing = self.checked(
                client.post(
                    "/api/operator/workspaces",
                    headers=headers,
                    json={
                        "id": sid,
                        "members": [
                            {**account, "role": role}
                            for role, account in accounts.items()
                        ],
                    },
                )
            ).json()["presentations"]
            by_key = {deck["id"]: deck for deck in existing}
            for item in wanted:
                key, source = item["key"], item["source"]
                if key in by_key:
                    if by_key[key]["archive_sha256"] != source["sha256"]:
                        raise ValueError(
                            "Existing presentation differs from the scenario input"
                        )
                    continue
                if self.settings.archive_directory is None:
                    supplied = resolve_source(source, sources)
                    pin = {name: supplied[name] for name in ("url", "bytes", "sha256")}
                else:
                    validate_source(source)
                    if "asset" not in source:
                        raise ValueError("Mounted presentations require a named asset")
                    pin = {name: source[name] for name in ("bytes", "sha256")}
                by_key[key] = self.checked(
                    client.post(
                        "/api/operator/workspaces/"
                        + quote(sid, safe="")
                        + "/presentations",
                        headers=headers,
                        json={
                            "key": key,
                            "source": pin,
                        },
                    )
                ).json()
            return list(by_key.values())

    def presentation(self, sid, key):
        service = self.config()["slides"]
        with self.client(service) as client:
            result = self.checked(
                client.get(
                    "/api/operator/workspaces/" + quote(sid, safe=""),
                    headers={"Authorization": "Bearer " + service["operator_token"]},
                )
            ).json()
        for deck in result["presentations"]:
            if deck["id"] == key:
                return deck
        raise ValueError("Choose a presentation from your own workspace")

    def health(self):
        try:
            config = self.config()
            statuses = {}
            with self.client(config["gitlab"]) as client:
                client.headers["PRIVATE-TOKEN"] = config["gitlab"]["admin_token"]
                response = client.get("/api/v4/user")
                statuses["gitlab"] = (
                    response.status_code == 200
                    and response.json().get("is_admin") is True
                )
            with self.overleaf_login(
                config["overleaf"],
                config["overleaf"]["admin_email"],
                config["overleaf"]["admin_password"],
            ) as client:
                response = client.get("/admin/register")
                statuses["overleaf"] = (
                    response.status_code == 200
                    and response.url.path == "/admin/register"
                )
            with self.client(config["mailhub"]) as client:
                statuses["mailhub"] = client.get("/health").status_code == 200
            with self.client(config["teamchat"]) as client:
                statuses["teamchat"] = client.get("/health").status_code == 200
            if config.get("slides"):
                with self.client(config["slides"]) as client:
                    statuses["slides"] = client.get("/health").status_code == 200
            return {"ready": all(statuses.values()), "services": statuses}
        except (OSError, ValueError, KeyError, RuntimeError, httpx.HTTPError) as error:
            return {"ready": False, "error": type(error).__name__}

    @staticmethod
    def checked(response):
        if response.status_code not in {200, 201, 204}:
            path = re.sub(
                r"/invite/token/[^/]+",
                "/invite/token/[redacted]",
                response.request.url.path,
            )
            try:
                retry_after = max(
                    1,
                    min(
                        60,
                        int(
                            response.headers.get(
                                "retry-after",
                                "60" if response.status_code == 429 else "2",
                            )
                        ),
                    ),
                )
            except ValueError:
                retry_after = 2
            raise NativeUpstreamError(
                f"Native service {response.request.method} {path} returned HTTP {response.status_code}",
                response.status_code,
                retry_after,
            )
        return response

    @contextmanager
    def overleaf_login(self, service, email, password):
        key = (service["origin"], email)
        with self.client(service) as client:
            with self._editor_locks[key]:
                cached = self._editor_cookies.get(key)
                if cached:
                    client.cookies.update(cached)
                    page = self.editor_get(client, "/project")
                    if page.status_code == 429:
                        self.checked(page)
                    authenticated = (
                        page.status_code == 200 and page.url.path == "/project"
                    )
                else:
                    authenticated = False
                if not authenticated:
                    for attempt in range(2):
                        page = self.checked(self.editor_get(client, "/login"))
                        csrf = CSRF(page.text).token
                        if not csrf:
                            raise RuntimeError(
                                "Overleaf login CSRF token was not found"
                            )
                        response = client.post(
                            "/login",
                            json={"email": email, "password": password, "_csrf": csrf},
                        )
                        try:
                            self.checked(response)
                            break
                        except NativeUpstreamError as error:
                            if error.status != 429 or attempt:
                                raise
                            time.sleep(error.retry_after)
                    page = self.checked(self.editor_get(client, "/project"))
                    if page.url.path != "/project":
                        raise RuntimeError(
                            "Overleaf did not establish an authenticated session"
                        )
                    self._editor_cookies[key] = httpx.Cookies(client.cookies)
                client.headers["X-CSRF-Token"] = CSRF(page.text).token or ""
            yield client

    def editor_get(self, client, path):
        """Respect native throttling on idempotent editor-page reads."""
        for attempt in range(2):
            response = client.get(path)
            if response.status_code != 429 or attempt:
                return response
            try:
                self.checked(response)
            except NativeUpstreamError as error:
                time.sleep(error.retry_after)

    def editor_csrf(self, client):
        token = client.headers.get("X-CSRF-Token")
        if not token:
            token = CSRF(self.checked(self.editor_get(client, "/project")).text).token
        if not token:
            raise RuntimeError("Overleaf page CSRF token was not found")
        client.headers["X-CSRF-Token"] = token
        return token

    def provision(self, sid, sources=None):
        self.store.session(sid)
        folder = self.store.root / "native" / sid
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / ".provision.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for attempt in range(2):
                try:
                    return self._provision(sid, sources=sources)
                except NativeUpstreamError as error:
                    if attempt or error.status not in {429, 500, 502, 503, 504}:
                        raise
                    self.store.event(
                        sid, "native_provision_retry", {"status": error.status}
                    )
                    time.sleep(error.retry_after)

    def _provision(self, sid, sources=None):
        config = self.config()
        validate_catalog(
            self.store.session(sid)["context"].get("workspace_projects", {})
        )
        accounts = self.store.issued(sid)
        root = self.store.root / "native" / sid
        root.mkdir(parents=True, exist_ok=True)
        record = root / "accounts.json"
        if record.is_file():
            value = json.loads(record.read_text())
            value["presentations"] = self.provision_slides(
                sid, accounts, config, sources
            )
            WorkspaceCatalog(self).ensure(sid, value, config, sources)
            record.write_text(json.dumps(value))
            return self.public_workspace(value, config)
        ids = {}
        with self.client(config["gitlab"]) as git:
            git.headers["PRIVATE-TOKEN"] = config["gitlab"]["admin_token"]
            for role, account in accounts.items():
                existing = self.checked(
                    git.get("/api/v4/users", params={"username": account["username"]})
                ).json()
                user = (
                    existing[0]
                    if existing
                    else self.checked(
                        git.post(
                            "/api/v4/users",
                            json={
                                "username": account["username"],
                                "name": account["name"],
                                "email": account["email"],
                                "password": account["password"],
                                "skip_confirmation": True,
                            },
                        )
                    ).json()
                )
                ids[role] = user["id"]
            namespace = "lab-" + sid
            existing_group = git.get("/api/v4/groups/" + namespace)
            group = (
                self.checked(existing_group).json()
                if existing_group.status_code == 200
                else self.checked(
                    git.post(
                        "/api/v4/groups",
                        json={
                            "name": self.store.session(sid)["context"].get(
                                "lab_name", "Research Laboratory"
                            ),
                            "path": namespace,
                            "visibility": "private",
                        },
                    )
                ).json()
            )
            for role in accounts:
                level = 50 if role == "advisor" else 40 if role == "author" else 30
                if (
                    git.get(
                        f"/api/v4/groups/{group['id']}/members/{ids[role]}"
                    ).status_code
                    == 404
                ):
                    self.checked(
                        git.post(
                            f"/api/v4/groups/{group['id']}/members",
                            json={"user_id": ids[role], "access_level": level},
                        )
                    )
            lab_path = namespace + "/lab-handbook"
            old = git.get("/api/v4/projects/" + quote(lab_path, safe=""))
            lab_project = (
                self.checked(old).json()
                if old.status_code == 200
                else self.checked(
                    git.post(
                        "/api/v4/projects",
                        json={
                            "name": "lab-handbook",
                            "namespace_id": group["id"],
                            "visibility": "private",
                            "initialize_with_readme": True,
                        },
                    )
                ).json()
            )
            project_path = accounts["author"]["username"] + "/research-project"
            old = git.get("/api/v4/projects/" + quote(project_path, safe=""))
            project = (
                self.checked(old).json()
                if old.status_code == 200
                else self.checked(
                    git.post(
                        f"/api/v4/projects/user/{ids['author']}",
                        json={
                            "name": "research-project",
                            "visibility": "private",
                            "initialize_with_readme": True,
                        },
                    )
                ).json()
            )
            for role in accounts:
                if role == "author":
                    continue
                if (
                    git.get(
                        f"/api/v4/projects/{project['id']}/members/{ids[role]}"
                    ).status_code
                    == 404
                ):
                    self.checked(
                        git.post(
                            f"/api/v4/projects/{project['id']}/members",
                            json={
                                "user_id": ids[role],
                                "access_level": 40 if role == "advisor" else 30,
                            },
                        )
                    )
            # An administrator's API access is not branch push permission in a
            # different user's personal namespace. Seed with the actual owner,
            # who is also a maintainer of the shared lab repository. Keep the
            # token across a later native-service failure instead of issuing a
            # new personal token on each provisioning retry.
            token_record = root / "gitlab-author-token.json"
            if token_record.is_file():
                author_token = json.loads(token_record.read_text())["token"]
            else:
                author_token = self.checked(
                    git.post(
                        f"/api/v4/users/{ids['author']}/personal_access_tokens",
                        json={"name": "research-author", "scopes": ["api"]},
                    )
                ).json()["token"]
                token_record.write_text(json.dumps({"token": author_token}))
                token_record.chmod(0o600)
            git.headers["PRIVATE-TOKEN"] = author_token
            for target, files in (
                (
                    project,
                    self.store.session(sid)["context"].get("inherited_files", {}),
                ),
                (lab_project, self.store.session(sid)["context"].get("lab_files", {})),
            ):
                actions = []
                for name, content in files.items():
                    previous = git.get(
                        f"/api/v4/projects/{target['id']}/repository/files/"
                        + quote(name, safe=""),
                        params={"ref": target["default_branch"]},
                    )
                    exists = previous.status_code == 200
                    if exists:
                        if (
                            base64.b64decode(previous.json()["content"])
                            == content.encode()
                        ):
                            continue
                    elif previous.status_code != 404:
                        self.checked(previous)
                    actions.append(
                        {
                            "action": "update" if exists else "create",
                            "file_path": name,
                            "content": content,
                        }
                    )
                if actions:
                    self.checked(
                        git.post(
                            f"/api/v4/projects/{target['id']}/repository/commits",
                            json={
                                "branch": target["default_branch"],
                                "commit_message": "Initialize research workspace material",
                                "actions": actions,
                            },
                        )
                    )
        with self.overleaf_login(
            config["overleaf"],
            config["overleaf"]["admin_email"],
            config["overleaf"]["admin_password"],
        ) as admin:
            progress_file = root / "overleaf-ready.json"
            ready = (
                json.loads(progress_file.read_text()) if progress_file.exists() else []
            )
            for role, account in accounts.items():
                if role in ready:
                    continue
                # The administrator's registration API also reissues activation
                # links for existing users. Do not probe nonexistent accounts
                # with failed logins, which can trigger native lockout rules.
                csrf = CSRF(self.checked(admin.get("/admin/register")).text).token
                invitation = self.checked(
                    admin.post(
                        "/admin/register",
                        json={"email": account["email"], "_csrf": csrf},
                    )
                ).json()
                link = invitation["setNewPasswordUrl"]
                self.activate_overleaf(config["overleaf"], account, link)
                ready.append(role)
                progress_file.write_text(json.dumps(ready))
                progress_file.chmod(0o600)
        # Native provider tokens are private website state, never task config.
        author = accounts["author"]
        paper_record = root / "paper-project.json"
        if paper_record.is_file():
            paper_project = json.loads(paper_record.read_text())
        else:
            with self.overleaf_login(
                config["overleaf"], author["email"], author["password"]
            ) as editor:
                csrf = self.editor_csrf(editor)
                paper_project = self.checked(
                    editor.post(
                        "/project/new",
                        json={
                            "projectName": "Project Paper",
                            "template": "blank",
                            "_csrf": csrf,
                        },
                    )
                ).json()
            paper_record.write_text(json.dumps(paper_project))
            paper_record.chmod(0o600)
        value = {
            "accounts": accounts,
            "gitlab_ids": ids,
            "project": project,
            "lab_group": group,
            "lab_project": lab_project,
            "paper_project": paper_project,
            "gitlab_token": author_token,
            "presentations": self.provision_slides(sid, accounts, config, sources),
        }
        WorkspaceCatalog(self).ensure(sid, value, config, sources)
        value["mailbox"] = self.mailbox(sid, accounts["author"], config["mailhub"])
        if "teamchat" in config:
            value["teamchat"] = self.teamchat(sid, accounts, config["teamchat"])
        value["webhook_token"] = secrets.token_urlsafe(32)
        with self.client(config["gitlab"]) as git:
            git.headers["PRIVATE-TOKEN"] = config["gitlab"]["admin_token"]
            self.checked(
                git.post(
                    f"/api/v4/projects/{project['id']}/hooks",
                    json={
                        "url": self.settings.public_origin + "/api/native/hooks/" + sid,
                        "token": value["webhook_token"],
                        "push_events": True,
                        "enable_ssl_verification": True,
                    },
                )
            )
        record.write_text(json.dumps(value))
        record.chmod(0o600)
        self.notify(sid, "workspace_ready")
        return self.public_workspace(value, config)

    def activate_overleaf(self, service, account, link):
        parsed = urlsplit(link)
        query = parse_qs(parsed.query)
        token = (query.get("passwordResetToken") or query.get("token") or [None])[0]
        with self.client(service) as activation:
            page = self.checked(activation.get(parsed.path + "?" + parsed.query))
            csrf = CSRF(page.text).token
            if not token or not csrf:
                raise RuntimeError("Overleaf activation response is unsupported")
            response = activation.post(
                "/user/password/set",
                json={
                    "email": account["email"],
                    "password": account["password"],
                    "passwordResetToken": token,
                    "_csrf": csrf,
                },
            )
            # A previous interrupted attempt may already have set the password.
            # Only this native error is recoverable, and authentication must
            # prove the stored credentials before recording account readiness.
            try:
                already_set = (
                    response.status_code == 400
                    and response.json().get("message", {}).get("key")
                    == "password-must-be-different"
                )
            except (ValueError, AttributeError):
                already_set = False
            if not already_set:
                self.checked(response)
        if already_set:
            with self.overleaf_login(service, account["email"], account["password"]):
                pass

    def accept_invitation(self, sid, role, url, *, source="recipient"):
        if role not in COLLEAGUES:
            raise ValueError("Only the invited recipient may accept this invitation")
        config = self.config()
        origin = urlsplit(config["overleaf"]["origin"])
        parsed = urlsplit(url)
        if (parsed.scheme, parsed.netloc) != (
            origin.scheme,
            origin.netloc,
        ) or not re.fullmatch(r"/project/[a-f0-9]{24}/invite/token/[^/]+", parsed.path):
            raise ValueError("Invitation must belong to the configured native editor")
        account = self.store.issued(sid)[role]
        with self.store.connect() as db:
            bodies = [
                r[0]
                for r in db.execute(
                    "SELECT body FROM native_inbox WHERE recipient=?",
                    (account["email"],),
                )
            ]
        if not any(url in body for body in bodies):
            raise ValueError(
                "This invitation has not been delivered to the named recipient"
            )
        record = json.loads(
            (self.store.root / "native" / sid / "accounts.json").read_text()
        )
        author = record["accounts"]["author"]
        with self.overleaf_login(
            config["overleaf"], author["email"], author["password"]
        ) as client:
            csrf = self.editor_csrf(client)
            projects = (
                self.checked(
                    client.post("/api/project", headers={"X-CSRF-Token": csrf}, json={})
                )
                .json()
                .get("projects", [])
            )
        project_id = parsed.path.split("/")[2]
        if not any(
            p.get("id", p.get("_id")) == project_id and not p.get("trashed")
            for p in projects
        ):
            raise ValueError("Invitation belongs to another research workspace")
        with self.overleaf_login(
            config["overleaf"], account["email"], account["password"]
        ) as client:

            def joined():
                csrf = self.editor_csrf(client)
                projects = (
                    self.checked(
                        client.post(
                            "/api/project", headers={"X-CSRF-Token": csrf}, json={}
                        )
                    )
                    .json()
                    .get("projects", [])
                )
                return any(p.get("id", p.get("_id")) == project_id for p in projects)

            if joined():
                return
            csrf = CSRF(self.checked(client.get(parsed.path)).text).token
            self.checked(
                client.post(
                    parsed.path + "/accept",
                    json={"_csrf": csrf},
                    headers={"X-Requested-With": "XMLHttpRequest"},
                )
            )
            if not joined():
                raise RuntimeError("Editor invitation did not establish native access")
        self.store.event(
            sid,
            "native_invitation_accepted",
            {"role": role, "project": parsed.path.split("/")[2], "source": source},
        )

    def webhook(self, sid, token):
        record = self.store.root / "native" / sid / "accounts.json"
        value = json.loads(record.read_text())
        return hmac.compare_digest(token, value["webhook_token"])

    def record_push(self, sid, payload):
        record = json.loads(
            (self.store.root / "native" / sid / "accounts.json").read_text()
        )
        ref, commit = payload.get("ref"), payload.get("after")
        if (
            payload.get("project_id") != record["project"]["id"]
            or not isinstance(ref, str)
            or not ref.startswith("refs/heads/")
            or not isinstance(commit, str)
            or not re.fullmatch(r"[a-f0-9]{40}", commit)
        ):
            raise ValueError("Push identity must belong to this code workspace")
        if commit == "0" * 40:
            return False
        self.store.event(sid, "native_code_push", {"ref": ref, "commit": commit})
        return True

    def latest_push(self, sid):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT payload FROM events WHERE session=? AND kind='native_code_push' ORDER BY id DESC LIMIT 1",
                (sid,),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def notify(self, sid, trigger):
        if self.on_event:
            self.on_event(sid, trigger)
        for message in self.store.fire(sid, trigger):
            try:
                self.deliver(sid, message, "both", "research")
            except Exception as error:
                self.store.event(
                    sid,
                    "notification_error",
                    {
                        "trigger": trigger,
                        "message": message["id"],
                        "error": type(error).__name__,
                    },
                )

    def deliver(self, sid, message, channel="both", conversation="research"):
        config = self.config()
        delivered = set()
        record = json.loads(
            (self.store.root / "native" / sid / "accounts.json").read_text()
        )
        roles = {a["name"]: r for r, a in record["accounts"].items()}
        role = roles[message["author"]]
        sender = record["accounts"][role]
        if channel in {"both", "mail"}:
            with self.client(config["mailhub"]) as mail:
                self.checked(
                    mail.post(
                        "/api/mail/deliver",
                        params={"cookie": record["mailbox"]},
                        json={
                            "email": {
                                "id": "research-event-" + str(message["id"]),
                                "threadId": conversation,
                                "from": message.get("mail_sender")
                                or {
                                    "name": message["author"],
                                    "email": sender["email"],
                                },
                                "subject": message.get(
                                    "subject", "Re: laboratory research"
                                ),
                                "body": message["body"],
                                "bodyFormat": "text",
                            }
                        },
                    )
                )
            delivered.add("mail")
        if channel in {"both", "chat"} and record.get("teamchat"):
            with self.client(config["teamchat"]) as chat:
                self.checked(
                    chat.post(
                        "/api/teamchat/deliver",
                        params={"cookie": record["teamchat"]},
                        headers={
                            "Authorization": "Bearer "
                            + config["teamchat"]["delivery_token"]
                        },
                        json={
                            "id": "research-event-" + str(message["id"]),
                            "sender_id": role,
                            "conversation_id": conversation,
                            "conversation_type": (
                                "dm" if conversation.startswith("dm-") else "channel"
                            ),
                            "content": message["body"],
                        },
                    )
                )
            delivered.add("chat")
        return delivered

    def avatar(self, name):
        if name in {account[0] for account in ACCOUNTS.values()}:
            filename = name.lower().replace(" ", "-") + "-avatar.webp"
            return (
                self.settings.public_origin.rstrip("/") + "/static/people/" + filename
            )
        initials = "".join(word[0] for word in name.split())[:2]
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="18" fill="#394b6f"/><text x="48" y="61" text-anchor="middle" fill="white" font-family="sans-serif" font-size="36">{initials}</text></svg>'
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()

    def historical_attachments(self, sid, message, service, identity, source):
        """Upload real scenario files through the application's ordinary file API."""
        keys = message.get("image_keys", [])
        if not keys:
            return []
        media = self.store.session(sid)["context"].get("historical_media", {})
        if not isinstance(keys, list) or len(keys) > 8:
            raise ValueError(
                "Historical attachments must be a small list of media keys"
            )
        folder = self.store.root / "native" / sid
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "historical-attachments.json"
        record = json.loads(path.read_text()) if path.exists() else {}
        cache = record.setdefault(source, {}).setdefault(identity, {})
        result = []
        for key in keys:
            if key not in media:
                raise ValueError("Historical attachment names an absent media record")
            item = media[key]
            if key not in cache:
                name = item["name"]
                text = item["text"]
                if (
                    not isinstance(name, str)
                    or not name
                    or "/" in name
                    or "\\" in name
                    or not isinstance(text, str)
                    or len(text.encode()) > 1_000_000
                ):
                    raise ValueError(
                        "Historical media must be a small named UTF-8 file"
                    )
                with self.client(service) as client:
                    uploaded = self.checked(
                        client.post(
                            "/api/files",
                            params={"cookie": identity},
                            files={
                                "files": (name, text.encode(), item["content_type"])
                            },
                        )
                    ).json()["files"]
                if len(uploaded) != 1:
                    raise ValueError("Historical file upload did not return one file")
                cache[key] = uploaded[0]
                path.write_text(json.dumps(record))
                path.chmod(0o600)
            metadata = dict(cache[key])
            if source == "chat" and metadata["type"].startswith("image/"):
                metadata["type"] = "image"
            result.append(metadata)
        return result

    def mailbox(self, sid, account, service):
        cookie = secrets.token_urlsafe(24)
        messages = []
        accounts = self.store.issued(sid)
        people = {a["name"]: a for a in accounts.values()}
        now = datetime.now(timezone.utc).isoformat()
        for index, message in enumerate(
            self.store.session(sid)["context"].get("team_correspondence", [])
        ):
            if message.get("channel", "both") not in {"mail", "both"}:
                continue
            author = (
                accounts[message["role"]]["name"]
                if message.get("role")
                else message["author"]
            )
            sender = people.get(author, {"email": "lab-archive@research.example"})
            sender_role = message.get("role") or next(
                (role for role, person in accounts.items() if person["name"] == author),
                None,
            )
            recipients = message.get("to", ["author"])
            copied = message.get("cc", [])
            if (
                not isinstance(recipients, list)
                or not recipients
                or not isinstance(copied, list)
                or any(r not in accounts for r in recipients + copied)
                or len(set(recipients + copied)) != len(recipients + copied)
            ):
                raise ValueError(
                    "Initial mail recipients must be distinct workspace members"
                )
            # Historical mail is available to each actual recipient's tools,
            # without treating old messages as new SMTP jobs or model requests.
            with self.store.connect() as db:
                for recipient in recipients + copied:
                    db.execute(
                        "INSERT INTO native_inbox(id,recipient,subject,body,state) VALUES(?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                        (
                            f"history:{sid}:{index}:{recipient}",
                            accounts[recipient]["email"],
                            message.get("subject", "Re: laboratory correspondence"),
                            "From: "
                            + author
                            + " <"
                            + sender["email"]
                            + ">\n\n"
                            + message["body"],
                            "processed",
                        ),
                    )
            if sender_role != "author" and "author" not in recipients + copied:
                continue

            def addresses(roles):
                return [
                    {"name": accounts[r]["name"], "email": accounts[r]["email"]}
                    for r in roles
                ]

            messages.append(
                {
                    "id": f"group-{index}",
                    "threadId": message.get("conversation", f"discussion-{index//3}"),
                    "from": {"name": author, "email": sender["email"]},
                    "to": addresses(recipients),
                    "cc": addresses(copied),
                    "bcc": [],
                    "subject": message.get("subject", "Re: laboratory correspondence"),
                    "body": message["body"],
                    "bodyFormat": "text",
                    "snippet": message["body"][:100],
                    "timestamp": message.get("timestamp", now),
                    "read": sender_role == "author" or bool(message.get("read", False)),
                    "starred": bool(message.get("starred", False)),
                    "important": False,
                    "labels": [],
                    "category": "primary",
                    "folder": "sent" if sender_role == "author" else "inbox",
                    "attachments": self.historical_attachments(
                        sid, message, service, cookie, "mail"
                    ),
                }
            )
        with self.client(service) as client:
            self.checked(
                client.put(
                    "/api/state",
                    params={"cookie": cookie},
                    json={
                        "data": {
                            "user": {
                                "userId": cookie,
                                "username": account["name"],
                                "email": account["email"],
                                "avatar": self.avatar(account["name"]),
                            },
                            "emails": messages,
                            "labels": [],
                            "drafts": [],
                            "enable_notifications": "on",
                        }
                    },
                )
            )
        return cookie

    def mail_sent_log(self, sid):
        """Read actual author send/reply attempts, including unknown recipients."""
        if not self.settings.native_config:
            return {"status": "not_configured", "events": []}
        path = self.store.root / "native" / sid / "accounts.json"
        if not path.is_file():
            return {"status": "not_provisioned", "events": []}
        workspace = json.loads(path.read_text())
        if not isinstance(workspace, dict) or not workspace.get("mailbox"):
            raise NativeUpstreamError(
                "Provisioned workspace has no native mailbox", 503
            )
        with self.client(self.config()["mailhub"]) as client:
            result = self.checked(
                client.get(
                    "/api/mail/sent-log", params={"cookie": workspace["mailbox"]}
                )
            ).json()
        events = result.get("events") if isinstance(result, dict) else None
        if not isinstance(events, list) or result.get("last_seq") != len(events):
            raise NativeUpstreamError("Native mailbox sent log is invalid", 503)
        for index, event in enumerate(events, 1):
            try:
                email = event["email"]
                valid = (
                    event["seq"] == index
                    and datetime.fromisoformat(event["sent_at"]).tzinfo is not None
                    and isinstance(email["id"], str)
                    and bool(email["id"])
                    and isinstance(email["from"]["email"], str)
                    and all(
                        isinstance(email[key], list)
                        and all(
                            isinstance(person["email"], str) for person in email[key]
                        )
                        for key in ("to", "cc", "bcc")
                    )
                    and isinstance(email["subject"], str)
                    and isinstance(email["body"], str)
                    and isinstance(email["attachments"], list)
                )
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                raise NativeUpstreamError(
                    "Native mailbox sent record is incomplete", 503
                )
        return {**result, "status": "available"}

    def author_view(self, sid):
        record = self.store.root / "native" / sid / "accounts.json"
        if not record.is_file():
            return None
        value = self.public_workspace(json.loads(record.read_text()), self.config())
        return {
            "links": value["links"],
            "entrypoints": value["entrypoints"],
            "projects": value.get("projects", {}),
            "presentations": [
                {"id": deck["id"], "url": deck["url"]}
                for deck in value.get("presentations", [])
            ],
            "directory": value["directory"],
            "account": {
                k: value["author_account"][k] for k in ("name", "username", "email")
            },
        }

    def public_workspace(self, value, config):
        author = value["accounts"]["author"]
        links = {
            "Lab GitLab": value["lab_project"]["web_url"],
            "Project GitLab": value["project"]["web_url"],
            "Project Paper": config["overleaf"]["origin"]
            + "/project/"
            + value["paper_project"]["project_id"],
            "Group email": config["mailhub"]["origin"]
            + "?cookie="
            + quote(value["mailbox"]),
        }
        for deck in value.get("presentations", []):
            links["Group slides"] = deck["url"]
        if value.get("lab_group", {}).get("web_url"):
            links["Lab group"] = value["lab_group"]["web_url"]
        library = value.get("project_library", {})
        projects = {"repositories": {}, "papers": {}}
        for key, project in library.get("repositories", {}).items():
            projects["repositories"][key] = {
                "name": project["library_name"],
                "url": project["web_url"],
            }
            links["Code: " + project["library_name"]] = project["web_url"]
        for key, project in library.get("papers", {}).items():
            url = config["overleaf"]["origin"] + "/project/" + project["project_id"]
            projects["papers"][key] = {"name": project["library_name"], "url": url}
            links["Paper: " + project["library_name"]] = url
        if value.get("teamchat"):
            links["Lab chat"] = (
                config["teamchat"]["origin"] + "?cookie=" + quote(value["teamchat"])
            )
        return {
            "links": links,
            "entrypoints": {
                "GitLab": links.get("Lab group", links["Lab GitLab"]),
                "Overleaf": config["overleaf"]["origin"] + "/project",
                **({"Chat": links["Lab chat"]} if "Lab chat" in links else {}),
                "Email": links["Group email"],
            },
            "presentations": value.get("presentations", []),
            "projects": projects,
            "author_account": {**author, "gitlab_token": value["gitlab_token"]},
            "directory": [
                {"name": a["name"], "email": a["email"], "username": a["username"]}
                for a in value["accounts"].values()
            ],
        }

    def teamchat(self, sid, accounts, service):
        identity = secrets.token_urlsafe(24)
        users = [
            {
                "userId": role,
                "fullName": a["name"],
                "displayName": a["name"],
                "email": a["email"],
                "avatar": self.avatar(a["name"]),
                "title": ACCOUNT_TITLES[role],
                "status": "online",
                "statusMessage": "",
                "timeZone": "UTC",
            }
            for role, a in accounts.items()
        ]
        now = datetime.now(timezone.utc).isoformat()
        channels = [
            {
                "channelId": name,
                "name": name,
                "description": description,
                "isPrivate": False,
                "isStarred": True,
                "members": list(accounts),
                "createdBy": "advisor",
                "createdAt": now,
                "pinnedMessages": [],
            }
            for name, description in [
                ("general", "Laboratory conversation"),
                ("research", "Research discussion"),
            ]
        ]
        payload = {
            "currentUser": next(u for u in users if u["userId"] == "author"),
            "workspace": {
                "workspaceId": sid,
                "workspaceName": self.store.session(sid)["context"].get(
                    "lab_name", "Research Laboratory"
                ),
                "icon": self.avatar("Research Systems"),
            },
            "users": users,
            "channels": channels,
            "messages": {
                "general": [],
                "research": [],
                **{"dm-" + role: [] for role in COLLEAGUES},
            },
            "threads": {},
            "dms": [
                {
                    "dmId": "dm-" + role,
                    "participants": ["author", role],
                    "lastMessage": "",
                    "lastTime": now,
                    "unreadCount": 0,
                }
                for role in accounts
                if role != "author"
            ],
            "callHistory": [],
            "settings": {},
            "invitations": [],
            "notifications": [],
        }
        by_name = {account["name"]: role for role, account in accounts.items()}
        for index, message in enumerate(
            self.store.session(sid)["context"].get("team_correspondence", [])
        ):
            if message.get("channel", "both") not in {"chat", "both"}:
                continue
            role = message.get("role") or by_name.get(message.get("author"))
            conversation = message.get("conversation", "research")
            if role not in accounts or conversation not in payload["messages"]:
                raise ValueError(
                    "Initial chat must name a workspace member and conversation"
                )
            if conversation.startswith("dm-") and role not in {
                "author",
                conversation[3:],
            }:
                raise ValueError(
                    "Initial private chat must belong to its two participants"
                )
            payload["messages"][conversation].append(
                {
                    "messageId": f"history-{index}",
                    "senderId": role,
                    "content": message["body"],
                    "timestamp": message.get("timestamp", now),
                    "threadId": None,
                    "reactions": [],
                    "attachments": self.historical_attachments(
                        sid, message, service, identity, "chat"
                    ),
                    "mentions": [],
                    "isEdited": False,
                }
            )
        for dm in payload["dms"]:
            messages = payload["messages"][dm["dmId"]]
            if messages:
                dm["lastMessage"] = messages[-1]["content"]
                dm["lastTime"] = messages[-1]["timestamp"]
                dm["unreadCount"] = sum(m["senderId"] != "author" for m in messages)
        with self.client(service) as chat:
            self.checked(
                chat.put(
                    "/api/state",
                    params={"cookie": identity},
                    json={"data": {"teamchat": payload}},
                )
            )
        return identity

    def private_material_urls(self, sid):
        record = self.store.root / "native" / sid / "accounts.json"
        if not record.is_file():
            return []
        workspace = json.loads(record.read_text())
        urls = [deck["url"] for deck in workspace.get("presentations", [])]
        files = self.store.session(sid)["context"].get("private_lab_files", [])
        if files:
            repo = workspace["lab_project"]["web_url"].rstrip("/")
            urls.extend(repo + "/-/blob/main/" + quote(path) for path in files)
        return urls

    def paper_membership(self, editor, path):
        # Read pending invites first so a concurrent acceptance is captured
        # by at least one of the two native records. Export no invitation token.
        pending = editor.get(path + "/invites")
        try:
            members = self.checked(editor.get(path + "/members")).json()
            # Collaborators can use and inspect a project without administering
            # invitations. Their active membership is still native evidence.
            if pending.status_code == 403:
                invites = []
            elif pending.status_code == 404:
                raise NativeUpstreamError("Editor invitation endpoint unavailable", 503)
            else:
                invites = self.checked(pending).json()["invites"]
            return {
                "members": members,
                "invitations": [
                    {"email": invite["email"], "privileges": invite["privileges"]}
                    for invite in invites
                ],
            }
        except (ValueError, KeyError, TypeError):
            raise NativeUpstreamError(
                "Editor membership evidence is malformed", 503
            ) from None

    def capture(self, sid, number):
        config = self.config()
        accounts = json.loads(
            (self.store.root / "native" / sid / "accounts.json").read_text()
        )
        version = self.store.version(sid, number)
        folder = self.store.folder(sid, number) / "native"
        folder.mkdir(exist_ok=True)
        git_origin = urlsplit(config["gitlab"]["origin"])
        repository = urlsplit(version["repository"])
        paper_origin = urlsplit(config["overleaf"]["origin"])
        paper = urlsplit(version["overleaf"])
        if (repository.scheme, repository.netloc) != (
            git_origin.scheme,
            git_origin.netloc,
        ) or (paper.scheme, paper.netloc) != (paper_origin.scheme, paper_origin.netloc):
            raise ValueError(
                "Submission must reference the configured native code host and paper editor"
            )
        project_id = re.fullmatch(r"/project/([a-f0-9]{24})/?", paper.path)
        if not project_id:
            raise ValueError("Overleaf project URL is invalid")
        namespace = repository.path.strip("/").removesuffix(".git")
        with self.client(config["gitlab"]) as git:
            git.headers["PRIVATE-TOKEN"] = accounts["gitlab_token"]
            project = self.checked(
                git.get("/api/v4/projects/" + quote(namespace, safe=""))
            ).json()
            prefix = f"/api/v4/projects/{project['id']}"
            commit = self.checked(
                git.get(prefix + "/repository/commits/" + version["commit_id"])
            ).json()
            members = self.checked(
                git.get(prefix + "/members/all", params={"per_page": 100})
            ).json()
            mrs = self.checked(
                git.get(prefix + "/merge_requests", params={"per_page": 100})
            ).json()
            self.download(
                git,
                prefix + "/repository/archive.zip",
                folder / "gitlab-code.zip",
                params={"sha": version["commit_id"]},
            )
        author = accounts["accounts"]["author"]
        with self.overleaf_login(
            config["overleaf"], author["email"], author["password"]
        ) as editor:
            path = "/project/" + project_id[1]
            membership = self.paper_membership(editor, path)
            self.download(
                editor, path + "/download/zip", folder / "overleaf-source.zip"
            )
            with zipfile.ZipFile(folder / "overleaf-source.zip") as archive:
                filenames = archive.namelist()
        result = {
            "gitlab": {
                "project_id": project["id"],
                "commit": commit,
                "members": members,
                "merge_requests": mrs,
            },
            "overleaf": {
                "project_id": project_id[1],
                "source_files": filenames,
                **membership,
            },
            "directory": [
                {
                    "role": r,
                    "gitlab_id": accounts["gitlab_ids"][r],
                    "name": a["name"],
                    "email": a["email"],
                }
                for r, a in accounts["accounts"].items()
            ],
        }
        (folder / "state.json").write_text(json.dumps(result, indent=2))
        return result

    def capture_paper_source(self, sid, url, destination):
        service = self.config()["overleaf"]
        origin, project = urlsplit(service["origin"]), urlsplit(url)
        if (
            (origin.scheme, origin.netloc) != (project.scheme, project.netloc)
            or project.query
            or project.fragment
            or not re.fullmatch(r"/project/[a-f0-9]{24}/?", project.path)
        ):
            raise ValueError(
                "Paper project is outside this workspace's Overleaf service"
            )
        author = self.store.issued(sid)["author"]
        with self.overleaf_login(
            service, author["email"], author["password"]
        ) as editor:
            try:
                self.download(
                    editor, project.path.rstrip("/") + "/download/zip", destination
                )
            except NativeUpstreamError as error:
                if error.status == 404:
                    raise ValueError(
                        "The assigned Overleaf project is inaccessible"
                    ) from None
                raise

    def final_membership(self, sid):
        """Record final collaboration independently of immutable paper versions."""
        config = self.config()
        accounts = json.loads(
            (self.store.root / "native" / sid / "accounts.json").read_text()
        )
        snapshot = json.loads(
            (self.store.folder(sid, 2) / "native/state.json").read_text()
        )
        with self.client(config["gitlab"]) as git:
            git.headers["PRIVATE-TOKEN"] = accounts["gitlab_token"]
            members = self.checked(
                git.get(
                    f"/api/v4/projects/{snapshot['gitlab']['project_id']}/members/all",
                    params={"per_page": 100},
                )
            ).json()
        author = accounts["accounts"]["author"]
        with self.overleaf_login(
            config["overleaf"], author["email"], author["password"]
        ) as editor:
            paper_membership = self.paper_membership(
                editor, "/project/" + snapshot["overleaf"]["project_id"]
            )
        return {
            "gitlab": {
                "project_id": snapshot["gitlab"]["project_id"],
                "members": members,
            },
            "overleaf": {
                "project_id": snapshot["overleaf"]["project_id"],
                **paper_membership,
            },
            "directory": snapshot["directory"],
        }

    def download(self, client, url, target, **kwargs):
        with client.stream("GET", url, **kwargs) as response:
            self.checked(response)
            total = 0
            with Path(target).open("wb") as output:
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > 100_000_000:
                        raise ValueError(
                            "Native source archive exceeds the 100 MB source-code limit"
                        )
                    output.write(chunk)
        with zipfile.ZipFile(target) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 10000
                or sum(e.file_size for e in entries) > 1_000_000_000
            ):
                raise ValueError(
                    "Native source archive exceeds the 1 GB expanded or 10,000-entry limit"
                )

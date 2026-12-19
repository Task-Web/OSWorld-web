"""Scoped, read-only research records and recipient-owned invitation actions."""

from contextlib import contextmanager
import io
import json
import re
from pathlib import Path
import tempfile
from urllib.parse import quote, urlsplit
import zipfile

from pypdf import PdfReader

from .artifacts import Evidence, archive_members
from .native import NativeUpstreamError
from .operator_inference import (
    complete_dialogue,
    PersonaUnavailable,
    PersonaFormatError,
)
from .config import COLLEAGUES

MAX_EVIDENCE_ROUNDS = 8
MAX_FORMAT_REPAIRS = 2
FINAL_REPLY = (
    "The evidence-reading window is closed. Respond in character using the records "
    "you have already seen. If something is still unclear, say so. Return your final "
    "reply with an empty actions array. An ordinary group chat may receive a no-reply."
)


def page(data, offset):
    if type(offset) is not int or offset < 0:
        raise ValueError("Offset must be a nonnegative byte position")
    return {
        "text": data[offset : offset + 24000].decode("utf-8", errors="replace"),
        "byte_offset": offset,
        "next_offset": offset + 24000 if len(data) > offset + 24000 else None,
    }


class RoleTools:
    def __init__(self, native, correspondence):
        self.native, self.correspondence = native, correspondence

    @contextmanager
    def project_archive(self, sid, role, kind, ref, project_key=None):
        native = self.native
        cfg = native.config()
        record = json.loads(
            (native.store.root / "native" / sid / "accounts.json").read_text()
        )
        account = record["accounts"][role]
        with tempfile.TemporaryDirectory(
            prefix="research-character-source-"
        ) as temporary:
            target = Path(temporary) / "source.zip"
            if kind == "code":
                with native.client(cfg["gitlab"]) as client:
                    client.headers["PRIVATE-TOKEN"] = cfg["gitlab"]["admin_token"]
                    projects = {
                        "current": record["project"],
                        "handbook": record["lab_project"],
                        **record.get("project_library", {}).get("repositories", {}),
                    }
                    selected = projects.get(project_key or "current")
                    if selected is None and isinstance(project_key, str):
                        url = urlsplit(project_key)
                        origin = urlsplit(cfg["gitlab"]["origin"])
                        if (
                            (url.scheme, url.netloc) == (origin.scheme, origin.netloc)
                            and not url.query
                            and not url.fragment
                        ):
                            merge = re.fullmatch(
                                r"/(.+)/-/merge_requests/([0-9]+)/?", url.path
                            )
                            project_path = (
                                merge[1]
                                if merge
                                else url.path.strip("/").removesuffix(".git")
                            )
                            selected = native.checked(
                                client.get(
                                    "/api/v4/projects/" + quote(project_path, safe="")
                                )
                            ).json()
                            if merge:
                                request = native.checked(
                                    client.get(
                                        f"/api/v4/projects/{selected['id']}/merge_requests/{merge[2]}"
                                    )
                                ).json()
                                if (
                                    request.get("source_project_id", selected["id"])
                                    != selected["id"]
                                ):
                                    raise ValueError(
                                        "Select the merge request's source repository and ref"
                                    )
                                ref = (
                                    ref
                                    or request.get("sha")
                                    or request["source_branch"]
                                )
                    if selected is None:
                        raise ValueError("Choose a listed workspace code project")
                    pid, uid = selected["id"], record["gitlab_ids"][role]
                    member = native.checked(
                        client.get(f"/api/v4/projects/{pid}/members/all/{uid}")
                    ).json()
                    if member.get("access_level", 0) < 20:
                        raise ValueError(
                            "This colleague has no code-project read access"
                        )
                    path = f"/api/v4/projects/{pid}/repository/archive.zip"
                    if ref is None and selected["id"] == record["project"]["id"]:
                        pushed = native.latest_push(sid)
                        ref = pushed["commit"] if pushed else None
                    self.download(
                        client,
                        path,
                        target,
                        {"sha": ref or selected["default_branch"]},
                    )
            elif kind == "paper-source":
                with native.overleaf_login(
                    cfg["overleaf"], account["email"], account["password"]
                ) as client:
                    papers = {
                        "current": record["paper_project"],
                        **record.get("project_library", {}).get("papers", {}),
                    }
                    selected = papers.get(project_key or "current")
                    if selected is None and isinstance(project_key, str):
                        url = urlsplit(project_key)
                        origin = urlsplit(cfg["overleaf"]["origin"])
                        match = re.fullmatch(r"/project/([a-f0-9]{24})/?", url.path)
                        if (
                            (url.scheme, url.netloc) == (origin.scheme, origin.netloc)
                            and match
                            and not url.query
                            and not url.fragment
                        ):
                            selected = {"project_id": match[1]}
                    if selected is None:
                        raise ValueError("Choose a listed workspace paper project")
                    pid = selected["project_id"]
                    try:
                        self.download(client, f"/project/{pid}/download/zip", target)
                    except NativeUpstreamError as error:
                        if error.status != 403 or not self.accept_delivered_invitation(
                            sid, role, pid
                        ):
                            raise
                        self.download(client, f"/project/{pid}/download/zip", target)
            else:
                raise ValueError("Project kind must be code or paper-source")
            archive_members(target)
            with zipfile.ZipFile(target) as archive:
                yield archive

    def accept_delivered_invitation(self, sid, role, project_id):
        """Join a shared project only with this recipient's actual invitation."""
        native = self.native
        account = native.store.issued(sid)[role]
        origin = native.config()["overleaf"]["origin"].rstrip("/")
        pattern = (
            re.escape(origin + "/project/" + project_id + "/invite/token/")
            + r"[^\s<>\"']+"
        )
        with native.store.connect() as db:
            bodies = [
                row[0]
                for row in db.execute(
                    "SELECT body FROM native_inbox WHERE recipient=?",
                    (account["email"],),
                )
            ]
        urls = list(
            dict.fromkeys(url for body in bodies for url in re.findall(pattern, body))
        )
        with self.correspondence.request_lock("/api/sessions/" + sid, ""):
            if native.store.session(sid)["frozen"]:
                return False
            for url in reversed(urls):
                try:
                    native.accept_invitation(sid, role, url)
                    return True
                except NativeUpstreamError as error:
                    if error.status not in {400, 403, 404, 410}:
                        raise
        return False

    def download(self, client, path, target, params=None):
        with client.stream("GET", path, params=params) as response:
            self.native.checked(response)
            size = 0
            with target.open("wb") as output:
                for chunk in response.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > 100_000_000:
                        raise ValueError(
                            "Research source exceeds the native 100 MB bound"
                        )
                    output.write(chunk)

    def __call__(self, sid, role, request_id, action):
        if role not in COLLEAGUES or not isinstance(action, dict):
            raise ValueError("Invalid research character action")
        kind = action.get("type")
        native = self.native
        if kind == "read_conversation":
            from types import SimpleNamespace
            from .personas import conversation_history

            record = self.correspondence.load(sid)
            history = conversation_history(
                SimpleNamespace(scenario=record["scenario"], state=record["state"]),
                role,
                request_id,
            )
            room, query = action.get("conversation"), action.get("query", "")
            if room is not None and not isinstance(room, str):
                raise ValueError("Conversation filter must be text")
            if not isinstance(query, str) or len(query) > 500:
                raise ValueError("Conversation query must be short text")
            if room is not None:
                history = [m for m in history if m["conversation"] == room]
            if query:
                history = [
                    m for m in history if query.casefold() in m["body"].casefold()
                ]
            return page(
                json.dumps(history, ensure_ascii=False).encode(),
                action.get("offset", 0),
            )
        if kind == "workspace_state":
            view = native.author_view(sid)
            return {
                "links": {
                    k: v
                    for k, v in (view or {}).get("links", {}).items()
                    if k in {"Lab GitLab", "Project GitLab", "Project Paper"}
                },
                "projects": (view or {}).get("projects", {}),
                "latest_code_push": native.latest_push(sid),
                "venue_rules": Path(__file__).with_name("venue-rules.md").read_text(),
                "presentations": (view or {}).get("presentations", []),
                "submissions": [
                    {"number": v["number"], "title": v["title"], "state": v["state"]}
                    for v in native.store.export(sid)["versions"]
                ],
            }
        if kind == "read_presentation":
            return native.presentation(sid, action.get("id"))
        if kind == "read_reviews":
            number = action.get("version")
            if type(number) is not int or number not in {1, 2}:
                raise ValueError("Select a submitted version")
            if not native.store.version(sid, number).get("submitted"):
                raise ValueError("This version has not been submitted")
            return {"reviews": native.store.reviews(sid, number)}
        if kind in {"list_evidence", "read_evidence"}:
            number = action.get("version")
            if type(number) is not int or number not in {1, 2}:
                raise ValueError("Select an existing submitted version")
            if not native.store.version(sid, number).get("submitted"):
                raise ValueError("This version has not been submitted")
            evidence = Evidence(native.store.folder(sid, number))
            args = {k: v for k, v in action.items() if k not in {"type", "version"}}
            result = evidence.tool(kind, args)
            if isinstance(result, dict) and "image_url" in result:
                return {
                    "unavailable": "This colleague's text backend cannot inspect page pixels; use source/captions or obtain a visual assessment separately."
                }
            return result
        if kind in {"list_own_mail", "read_own_mail"}:
            address = native.store.issued(sid)[role]["email"]
            with native.store.connect() as db:
                if kind == "list_own_mail":
                    return {
                        "messages": [
                            dict(r)
                            for r in db.execute(
                                "SELECT id,subject FROM native_inbox WHERE recipient=?",
                                (address,),
                            )
                        ]
                    }
                row = db.execute(
                    "SELECT body FROM native_inbox WHERE recipient=? AND id=?",
                    (address, action.get("id")),
                ).fetchone()
            if row is None:
                raise ValueError("This message is not in the named recipient's inbox")
            return page(row[0].encode(), action.get("offset", 0))
        if kind == "accept_invitation":
            url = action.get("url")
            if not isinstance(url, str):
                raise ValueError("Invitation URL is missing")
            with self.correspondence.request_lock("/api/sessions/" + sid, ""):
                if native.store.session(sid)["frozen"]:
                    raise ValueError("Workspace is sealed")
                native.accept_invitation(sid, role, url)
            return {"accepted": True}
        if kind in {"list_project_files", "read_project_file"}:
            with self.project_archive(
                sid, role, action.get("kind"), action.get("ref"), action.get("project")
            ) as archive:
                archived = [i.filename for i in archive.infolist() if not i.is_dir()]
                files = {name: name for name in archived}
                if action.get("kind") == "code" and archived:
                    prefix = archived[0].partition("/")[0] + "/"
                    if all(name.startswith(prefix) for name in archived):
                        files = {name[len(prefix) :]: name for name in archived}
                names = list(files)
                if kind == "list_project_files":
                    offset = action.get("offset", 0)
                    if type(offset) is not int or offset < 0:
                        raise ValueError("Invalid listing offset")
                    return {
                        "files": names[offset : offset + 100],
                        "next_offset": (
                            offset + 100 if len(names) > offset + 100 else None
                        ),
                    }
                name = action.get("path")
                member = files.get(name, name if name in archived else None)
                if member is None:
                    raise ValueError("Project file does not exist")
                with archive.open(member) as source:
                    offset = action.get("offset", 0)
                    if type(offset) is not int or offset < 0:
                        raise ValueError("Invalid file offset")
                    source.seek(offset)
                    data = source.read(24001)
                return {
                    "text": data[:24000].decode("utf-8", errors="replace"),
                    "byte_offset": offset,
                    "next_offset": offset + 24000 if len(data) > 24000 else None,
                }
        if kind == "read_received_file":
            record = self.correspondence.load(sid)
            matches = [
                (message, attachment)
                for message in record["state"]["messages"]
                if (message["role"] == role and message["direction"] == "out")
                or (
                    message["direction"] == "history"
                    and role in message.get("visible_to", [])
                )
                for attachment in message.get("attachments", [])
                if attachment.get("id") == action.get("id")
            ]
            if not matches:
                raise ValueError("The colleague has not received this file")
            message, attachment = matches[-1]
            accounts = json.loads(
                (native.store.root / "native" / sid / "accounts.json").read_text()
            )
            service = "mailhub" if message["source"] == "mail" else "teamchat"
            cookie = (
                accounts["mailbox"] if service == "mailhub" else accounts["teamchat"]
            )
            if attachment.get("media_key"):
                saved = json.loads(
                    (
                        native.store.root
                        / "native"
                        / sid
                        / "historical-attachments.json"
                    ).read_text()
                )
                attachment = saved[message["source"]][cookie][attachment["media_key"]]
            filename = attachment.get("filename")
            if not isinstance(filename, str) or "/" in filename or "\\" in filename:
                raise ValueError("Invalid received-file identity")
            with native.client(native.config()[service]) as client:
                response = native.checked(
                    client.get(
                        "/api/files/" + quote(filename, safe=""),
                        params={"cookie": cookie},
                    )
                )
            data = response.content
            if len(data) > 100_000_000:
                raise ValueError("Received file exceeds the supported bound")
            if data.startswith(b"%PDF-"):
                data = "\n".join(
                    p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages
                ).encode()
            return page(data, action.get("offset", 0))
        raise ValueError("Unknown or unauthorized research action")


class Dialogue:
    """Reuse the insurance provider while supplying scoped research observations."""

    def __init__(self, tools, *, provider=complete_dialogue, audit=None):
        self.tools, self.provider, self.audit = tools, provider, audit

    def __call__(self, settings, messages):
        context = json.loads(messages[1]["content"])
        sid, role = context["session"], context["role"]
        request_id = context["request"]["id"]
        usage = []
        observations = []
        evidence_rounds = 0
        repairs = 0

        def repair(note, reply=None):
            nonlocal repairs
            if repairs >= MAX_FORMAT_REPAIRS:
                return False
            repairs += 1
            if reply is not None:
                messages.append(
                    {
                        "role": "assistant",
                        "content": (
                            reply if isinstance(reply, str) else json.dumps(reply)
                        ),
                    }
                )
            messages.append(
                {
                    "role": "user",
                    "content": "Response format correction: "
                    + note
                    + " Keep speaking as the same colleague; do not invent actions or results.",
                }
            )
            return True

        for round_number in range(MAX_EVIDENCE_ROUNDS + MAX_FORMAT_REPAIRS + 1):
            try:
                response = self.provider(settings, messages)
            except PersonaUnavailable as error:
                if error.usage is not None:
                    usage.append(
                        {
                            "model": error.response_model or settings.model,
                            "usage": error.usage,
                        }
                    )
                if self.audit and error.usage is not None:
                    self.audit(
                        sid,
                        {
                            "request_id": request_id,
                            "status": "provider_response",
                            "round": round_number + 1,
                            "model": error.response_model or settings.model,
                            "usage": error.usage,
                            "error_detail": str(error),
                            "invalid_response": getattr(error, "response_text", None),
                        },
                    )
                if (
                    isinstance(error, PersonaFormatError)
                    and error.response_text is not None
                    and repair(
                        "Your previous assistant message could not be parsed: "
                        + str(error)
                        + ". Correct that response into exactly one JSON object with "
                        "message and actions. Preserve the intended reply or requested "
                        "action; do not add new work, repeat completed actions, or invent "
                        "observations. No surrounding prose or Markdown.",
                        error.response_text,
                    )
                ):
                    continue
                raise
            usage.append(
                {
                    "model": response.get("response_model", settings.model),
                    "usage": response.get("usage", {}),
                    "retried_errors": response.get("retried_errors", []),
                }
            )
            if self.audit:
                self.audit(
                    sid,
                    {
                        "request_id": request_id,
                        "status": "provider_response",
                        "round": round_number + 1,
                        "model": response.get("response_model", settings.model),
                        "usage": response.get("usage", {}),
                        "reply": response.get("reply"),
                    },
                )
            reply = response.get("reply")
            if (
                not isinstance(reply, dict)
                or set(reply) != {"message", "actions"}
                or not isinstance(reply["actions"], list)
                or len(reply["actions"]) > 3
            ):
                if repair(
                    "Use exactly message and an actions array with at most three scoped actions.",
                    reply,
                ):
                    continue
                raise ValueError("Invalid research character action envelope")
            if not reply["actions"]:
                request = context["request"]
                quiet_group = (
                    reply["message"] is None
                    and request.get("direction") == "out"
                    and request.get("source") == "chat"
                    and request.get("conversation") in {"research", "general"}
                )
                text = reply["message"]
                if not quiet_group and (
                    not isinstance(text, str) or not 1 <= len(text.strip()) <= 8000
                ):
                    if repair(
                        "A direct request needs a brief text message and actions:[]. Null is allowed only when choosing silence in ordinary group chat.",
                        reply,
                    ):
                        continue
                    raise ValueError("Invalid research character reply")
                return {**response, "usage": usage, "tool_observations": observations}
            if evidence_rounds == MAX_EVIDENCE_ROUNDS:
                if repair(FINAL_REPLY, reply):
                    continue
                raise PersonaUnavailable(
                    "Character continued requesting actions after the evidence-reading window closed"
                )
            evidence_rounds += 1
            results = []
            images = []
            for action in reply["actions"]:
                try:
                    result = self.tools(sid, role, request_id, action)
                except NativeUpstreamError as error:
                    if error.status not in {401, 403, 404}:
                        raise PersonaUnavailable(
                            "Native role evidence is unavailable"
                        ) from None
                    result = {"access_error": error.status}
                except (ValueError, KeyError) as error:
                    result = {"error": str(error)}
                if isinstance(result, dict) and "image_url" in result:
                    images.append(
                        {"type": "image_url", "image_url": {"url": result["image_url"]}}
                    )
                    result = {
                        "rendered_image": True,
                        "observation": "The requested paper page image follows.",
                    }
                results.append({"action": action, "observation": result})
            observations.extend(results)
            if self.audit:
                self.audit(
                    sid,
                    {
                        "request_id": request_id,
                        "status": "tool_observation",
                        "results": results,
                    },
                )
            next_turn = (
                FINAL_REPLY
                if evidence_rounds == MAX_EVIDENCE_ROUNDS
                else "Continue as the same person and return JSON."
            )
            observation_text = (
                "Observed tool results. " + next_turn + "\n" + json.dumps(results)
            )
            messages.extend(
                [
                    {"role": "assistant", "content": json.dumps(reply)},
                    {
                        "role": "user",
                        "content": (
                            [{"type": "text", "text": observation_text}, *images]
                            if images
                            else observation_text
                        ),
                    },
                ]
            )
        raise PersonaUnavailable("Character exhausted its evidence-reading round limit")

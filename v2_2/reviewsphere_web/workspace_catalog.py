"""Native workspace libraries supplied as scenario business content."""

import base64
import hashlib
import io
import json
import re
from urllib.parse import quote, urlsplit
import zipfile

import httpx

SOURCE_HOSTS = {"codeload.github.com", "raw.githubusercontent.com", "media.icml.cc"}


def safe_path(value):
    if (
        not isinstance(value, str)
        or not value
        or "\\" in value
        or "\x00" in value
        or value.startswith("/")
        or any(p in {"", ".", ".."} for p in value.split("/"))
        or len(value) > 240
    ):
        raise ValueError("Workspace file path must be a relative ordinary path")
    return value


def validate_source(source):
    if (
        not isinstance(source, dict)
        or not isinstance(source.get("sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", source.get("sha256", ""))
        or type(source.get("bytes")) is not int
        or not 0 < source["bytes"] <= 5_000_000
    ):
        raise ValueError("Project source must be a pinned small public archive")
    if "asset" in source:
        if (
            "url" in source
            or not isinstance(source["asset"], str)
            or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", source["asset"])
        ):
            raise ValueError("A named asset needs an ordinary key")
        return
    if not isinstance(source.get("url"), str):
        raise ValueError("Project source requires a URL or named asset")
    parts = urlsplit(source["url"])
    if (
        parts.scheme != "https"
        or parts.hostname not in SOURCE_HOSTS
        or parts.username
        or parts.password
        or parts.port not in {None, 443}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("Project source must be a pinned small public archive")


def resolve_source(source, sources=None):
    validate_source(source)
    if "asset" not in source:
        return source
    supplied = (sources or {}).get(source["asset"], {})
    if not isinstance(supplied, dict) or not isinstance(supplied.get("url"), str):
        raise ValueError("Supply the matching pinned HF asset through the operator API")
    parts = urlsplit(supplied["url"])
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or not (
            host == "huggingface.co" or host.endswith((".hf.co", ".huggingface.co"))
        )
        or parts.username
        or parts.password
        or parts.port not in {None, 443}
        or parts.fragment
        or supplied.get("sha256") != source["sha256"]
        or supplied.get("bytes") != source["bytes"]
    ):
        raise ValueError("Supply the matching pinned HF asset through the operator API")
    return {**source, "url": supplied["url"]}


def validate_catalog(value):
    if not isinstance(value, dict) or set(value) - {"repositories", "papers"}:
        raise ValueError("Invalid workspace project library")
    for kind in ("repositories", "papers"):
        projects = value.get(kind, [])
        if not isinstance(projects, list) or len(projects) > 12:
            raise ValueError(
                "Workspace project library supports at most twelve of each kind"
            )
        keys = set()
        for project in projects:
            if not isinstance(project, dict):
                raise ValueError("Each workspace project must be an object")
            key = project.get("key")
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", key)
                or key in keys
                or not isinstance(project.get("name"), str)
                or not 1 <= len(project["name"]) <= 100
                or project.get("namespace", "group") not in {"group", "author"}
            ):
                raise ValueError(
                    "Workspace projects need unique keys and ordinary names"
                )
            keys.add(key)
            files = project.get("files", {})
            if not isinstance(files, dict) or len(files) > 200:
                raise ValueError("Invalid initial project files")
            for path, content in files.items():
                safe_path(path)
                if not isinstance(content, str) or len(content.encode()) > 1_000_000:
                    raise ValueError("Initial project files must be small UTF-8 text")
            source = project.get("source")
            if source:
                validate_source(source)
                if (
                    not isinstance(source.get("members"), dict)
                    or not 1 <= len(source["members"]) <= 200
                ):
                    raise ValueError("A source archive needs selected members")
                destinations = list(source["members"].values())
                if len(set(destinations)) != len(destinations):
                    raise ValueError(
                        "Archive selections must have distinct destinations"
                    )
                for src, dst in source["members"].items():
                    safe_path(src)
                    safe_path(dst)
            branches = project.get("branches", [])
            if not isinstance(branches, list) or len(branches) > 6:
                raise ValueError("Invalid initial project branches")
            for branch in branches:
                if not re.fullmatch(
                    r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", branch["name"]
                ):
                    raise ValueError("Invalid initial branch name")
                for path, body in branch["files"].items():
                    safe_path(path)
                    if not isinstance(body, str) or len(body.encode()) > 1_000_000:
                        raise ValueError("Initial branch files must be small text")
            if (
                kind == "papers"
                and "main.tex" not in files
                and "main.tex" not in (source or {}).get("members", {}).values()
            ):
                raise ValueError("Paper library projects need a main.tex document")


def project_files(project, sources=None, *, archive_directory=None):
    """Fetch selected licensed files without running any imported code."""
    files = {}
    source = project.get("source")
    if source:
        if archive_directory is None:
            source = resolve_source(source, sources)
            with httpx.Client(
                timeout=45, follow_redirects=False, trust_env=bool(source.get("asset"))
            ) as client:
                with client.stream("GET", source["url"]) as response:
                    if response.status_code != 200:
                        raise ValueError("Pinned project archive is unavailable")
                    data = bytearray()
                    for chunk in response.iter_bytes(65536):
                        data.extend(chunk)
                        if len(data) > source["bytes"]:
                            raise ValueError(
                                "Public project archive exceeds its pinned size"
                            )
        else:
            validate_source(source)
            if "asset" not in source:
                raise ValueError("Mounted project archives require a named asset")
            with (archive_directory / (source["sha256"] + ".zip")).open("rb") as stream:
                data = stream.read(source["bytes"] + 1)
        if (
            len(data) != source["bytes"]
            or hashlib.sha256(data).hexdigest() != source["sha256"]
        ):
            raise ValueError("Public project archive differs from the pinned source")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if len(set(archive.namelist())) != len(archive.namelist()):
                raise ValueError("Public project archive has duplicate members")
            total = 0
            for name, target in source["members"].items():
                member = archive.getinfo(name)
                total += member.file_size
                if (
                    member.is_dir()
                    or member.file_size > 2_000_000
                    or total > 10_000_000
                    or member.flag_bits & 1
                    or (member.external_attr >> 16) & 0o170000 == 0o120000
                ):
                    raise ValueError(
                        "Public project archive selection is unsafe or too large"
                    )
                files[target] = archive.read(member)
    files.update(
        {name: text.encode() for name, text in project.get("files", {}).items()}
    )
    return files


class WorkspaceCatalog:
    def __init__(self, native):
        self.native = native

    def ensure(self, sid, value, config, sources=None):
        catalog = self.native.store.session(sid)["context"].get(
            "workspace_projects", {}
        )
        validate_catalog(catalog)
        archive_directory = self.native.settings.archive_directory
        if not catalog:
            return
        record = self.native.store.root / "native" / sid / "project-library.json"
        ready = (
            json.loads(record.read_text())
            if record.exists()
            else {"repositories": {}, "papers": {}}
        )

        def save():
            record.write_text(json.dumps(ready))
            record.chmod(0o600)

        with self.native.client(config["gitlab"]) as git:
            git.headers["PRIVATE-TOKEN"] = value["gitlab_token"]
            for project in catalog.get("repositories", []):
                key = project["key"]
                if key in ready["repositories"]:
                    continue
                group = project.get("namespace", "group") == "group"
                namespace = (
                    "lab-" + sid if group else value["accounts"]["author"]["username"]
                )
                old = git.get(
                    "/api/v4/projects/" + quote(namespace + "/" + key, safe="")
                )
                if old.status_code == 404:
                    params = {
                        "name": project["name"],
                        "path": key,
                        "visibility": "private",
                        "initialize_with_readme": True,
                        "description": project.get("description", ""),
                    }
                    if group:
                        params["namespace_id"] = value["lab_group"]["id"]
                    native_project = self.native.checked(
                        git.post("/api/v4/projects", json=params)
                    ).json()
                else:
                    native_project = self.native.checked(old).json()
                files = project_files(
                    project, sources, archive_directory=archive_directory
                )
                self.seed(
                    git,
                    native_project,
                    files,
                    native_project["default_branch"],
                    "Import attributed reference and laboratory notes",
                )
                for branch in project.get("branches", []):
                    path = (
                        f"/api/v4/projects/{native_project['id']}/repository/branches/"
                        + quote(branch["name"], safe="")
                    )
                    exists = git.get(path)
                    if exists.status_code == 404:
                        self.seed(
                            git,
                            native_project,
                            {p: s.encode() for p, s in branch["files"].items()},
                            branch["name"],
                            branch.get("message", "Add working notes"),
                            start_branch=native_project["default_branch"],
                        )
                    else:
                        self.native.checked(exists)
                ready["repositories"][key] = {
                    **native_project,
                    "library_name": project["name"],
                }
                save()
        author = value["accounts"]["author"]
        pending = [
            p
            for p in catalog.get("papers", [])
            if not ready["papers"].get(p["key"], {}).get("configured")
        ]
        if pending:
            with self.native.overleaf_login(
                config["overleaf"], author["email"], author["password"]
            ) as editor:
                for project in pending:
                    # Resolve a successful but interrupted import by its unique native name.
                    csrf = self.native.editor_csrf(editor)
                    listing = self.native.checked(
                        editor.post(
                            "/api/project", headers={"X-CSRF-Token": csrf}, json={}
                        )
                    ).json()
                    existing = [
                        p
                        for p in listing.get("projects", [])
                        if p["name"] == project["name"] and not p.get("trashed")
                    ]
                    if len(existing) > 1:
                        raise ValueError(
                            "Native paper library contains ambiguous duplicate names"
                        )
                    if project["key"] in ready["papers"]:
                        native_project = ready["papers"][project["key"]]
                    elif existing:
                        native_project = {
                            "project_id": existing[0].get("id", existing[0].get("_id"))
                        }
                    else:
                        files = project_files(
                            project, sources, archive_directory=archive_directory
                        )
                        archive = io.BytesIO()
                        with zipfile.ZipFile(
                            archive, "w", zipfile.ZIP_DEFLATED
                        ) as target:
                            for path, data in files.items():
                                target.writestr(path, data)
                        native_project = self.native.checked(
                            editor.post(
                                "/project/new/upload",
                                headers={"X-CSRF-Token": csrf},
                                data={"name": project["name"]},
                                files={
                                    "qqfile": (
                                        project["key"] + ".zip",
                                        archive.getvalue(),
                                        "application/zip",
                                    )
                                },
                            )
                        ).json()
                        if native_project.get(
                            "success"
                        ) is False or not native_project.get("project_id"):
                            raise RuntimeError("Native paper project import failed")
                        ready["papers"][project["key"]] = {
                            **native_project,
                            "library_name": project["name"],
                        }
                        save()
                    self.native.checked(
                        editor.post(
                            "/project/" + native_project["project_id"] + "/rename",
                            headers={"X-CSRF-Token": csrf},
                            json={"newProjectName": project["name"]},
                        )
                    )
                    ready["papers"][project["key"]] = {
                        **native_project,
                        "library_name": project["name"],
                        "configured": True,
                    }
                    save()
        value["project_library"] = ready

    def seed(self, git, project, files, branch, message, **extra):
        actions = []
        for name, content in files.items():
            previous = git.get(
                f"/api/v4/projects/{project['id']}/repository/files/"
                + quote(name, safe=""),
                params={"ref": extra.get("start_branch", branch)},
            )
            exists = previous.status_code == 200
            if exists and base64.b64decode(previous.json()["content"]) == content:
                continue
            if not exists and previous.status_code != 404:
                self.native.checked(previous)
            actions.append(
                {
                    "action": "update" if exists else "create",
                    "file_path": name,
                    "encoding": "base64",
                    "content": base64.b64encode(content).decode(),
                }
            )
        if actions:
            self.native.checked(
                git.post(
                    f"/api/v4/projects/{project['id']}/repository/commits",
                    json={
                        "branch": branch,
                        "commit_message": message,
                        "actions": actions,
                        **extra,
                    },
                )
            )

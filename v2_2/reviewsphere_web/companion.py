"""Anonymous, immutable reviewer inputs and validated operator-supplied review cards."""

from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import time
from typing import Literal
from urllib.parse import urlsplit
import zipfile

from pydantic import AliasChoices, BaseModel, Field, field_validator

from .artifacts import Evidence
from .config import ROLES
from .review_methodology import METHOD, RevisionEvidence, method_record
from .reviews import DIMENSION_GUIDE, RECOMMENDATION_GUIDE, validate_card


class PublicSource(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    title: str = Field(min_length=1, max_length=500)
    section: str = Field(min_length=1, max_length=500)
    passage: str = Field(
        min_length=1,
        max_length=4000,
        validation_alias=AliasChoices("passage", "inspected_passage"),
    )


class CompanionCard(BaseModel):
    card: dict
    queries: list[str] = Field(min_length=2, max_length=100)
    sources: list[PublicSource] = Field(min_length=1, max_length=40)


class CompanionInspection(BaseModel):
    contribution: str
    findings: list[dict]
    queries: list[str] = Field(default_factory=list, max_length=100)
    sources: list[PublicSource] = Field(default_factory=list, max_length=40)

    @field_validator("queries", mode="before")
    @classmethod
    def query_strings(cls, value):
        if isinstance(value, list):
            return [
                query.get("query") if isinstance(query, dict) else query
                for query in value
            ]
        return value


class Unavailable(BaseModel):
    reason: str = Field(min_length=1, max_length=800)


class ReplayReceipt(BaseModel):
    status: Literal["completed", "failed", "unavailable"]
    stage: Literal["environment", "replay"]
    error: str | None = Field(default=None, max_length=2000)
    output: str | None = Field(default=None, max_length=200)
    returncode: int | None = None
    timed_out: bool | None = None
    wall_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    stdout_tail: str | None = Field(default=None, max_length=2048)
    stderr_tail: str | None = Field(default=None, max_length=2048)


def register_replay(store, sid, number, role, value):
    if value.status == "unavailable":
        valid = bool(value.error) and value.returncode is None
    else:
        valid = (
            value.stage == "replay"
            and value.returncode is not None
            and value.wall_seconds is not None
            and value.timed_out is not None
            and (value.status == "completed")
            == (value.returncode == 0 and not value.timed_out)
        )
    if not valid:
        raise ValueError(
            "Replay receipt must distinguish process results from unavailability"
        )
    folder = store.folder(sid, number) / "companion-replay"
    folder.mkdir(exist_ok=True)
    path = folder / (role + ".json")
    payload = value.model_dump_json(exclude_none=True).encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
        temporary = Path(file.name)
        file.write(payload)
    try:
        os.link(temporary, path)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError(
                "The registered review replay receipt is immutable"
            ) from None
    finally:
        temporary.unlink()
    return {"target": f"current/companion-replay/{path.name}"}


def artifact_path(store, sid, number, role, name):
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or name != str(path)
        or str(path) == "."
        or ":" in path.parts[0]
    ):
        raise ValueError("Use a canonical relative reviewer artifact path")
    target = store.folder(sid, number) / "companion-artifacts" / role / name
    if (
        any(len(os.fsencode(part)) > 255 for part in path.parts)
        or len(os.fsencode(target)) >= 4096
    ):
        raise ValueError("Reviewer artifact path exceeds filesystem limits")
    return target


def reviewer_evidence(store, sid, number):
    submission = store.version(sid, number)
    context = store.session(sid)["context"]
    prior = [
        issue
        for row in (store.reviews(sid, 1) if number == 2 else [])
        if row.get("card")
        for issue in row["card"]["issues"]
    ]
    return (
        Evidence(
            store.folder(sid, number),
            store.folder(sid, 1) if number == 2 else None,
            {
                "prior_work": context.get("prior_work", {}),
                "research_scope": context.get("research_scope", {}),
                "submission": {
                    key: submission[key]
                    for key in ("number", "title", "abstract", "submitted")
                },
                "prior_issues": prior,
                "role_emphases": ROLES,
                "review_method": method_record(),
            },
        ),
        prior,
    )


def pack(store, sid, number):
    evidence, _ = reviewer_evidence(store, sid, number)
    path = evidence.current / "companion-input.zip"
    if path.is_file():
        return path
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        with zipfile.ZipFile(temporary, "w") as archive:
            archive.writestr("context", json.dumps(evidence.context, indent=2))
            archive.writestr("SKILL.md", METHOD)
            archive.writestr(
                "venue-anchors.txt", DIMENSION_GUIDE + "\n" + RECOMMENDATION_GUIDE
            )
            archive.writestr(
                "review-schema.json",
                json.dumps(CompanionCard.model_json_schema(), indent=2),
            )
            if number == 2:
                archive.writestr(
                    "inspection-schema.json",
                    json.dumps(CompanionInspection.model_json_schema(), indent=2),
                )
            for target, source in evidence.index.items():
                if isinstance(source, Path) and (
                    target.startswith("previous/")
                    or not any(
                        part in target
                        for part in ("/companion-replay/", "/companion-artifacts/")
                    )
                ):
                    archive.write(source, target)
            for label, folder in (
                ("current", evidence.current),
                ("previous", evidence.previous),
            ):
                if folder is None:
                    continue
                for name, source in (
                    ("paper.pdf", folder / "paper.pdf"),
                    ("supplement.zip", folder / "supplement.zip"),
                    ("code.zip", folder / "native/gitlab-code.zip"),
                    ("paper-source.zip", folder / "native/overleaf-source.zip"),
                ):
                    if source.is_file():
                        archive.write(source, label + "/" + name)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def targets(evidence, role):
    return {
        target
        for target in evidence.listing()
        if target.startswith("previous/")
        or (
            ("/companion-replay/" not in target or target.endswith(f"/{role}.json"))
            and (
                "/companion-artifacts/" not in target
                or f"/companion-artifacts/{role}/" in target
            )
        )
    } | {
        label + "/paper.pdf"
        for label, folder in (
            ("current", evidence.current),
            ("previous", evidence.previous),
        )
        if folder is not None and (folder / "paper.pdf").is_file()
    }


def open_response(store, sid, role, value):
    evidence, prior = reviewer_evidence(store, sid, 2)
    evidence.context["submission"]["response"] = store.version(sid, 2)["response"]
    revision = RevisionEvidence(evidence, prior)
    records = public_sources(value) if value.sources else {}
    # The independent workspace records its reads in its trace. Sources found
    # there can be cited before the author response becomes visible.
    revision.observed.update(targets(evidence, role) | records.keys())
    inspection = value.model_dump(include={"contribution", "findings"})
    result = revision.tool("open_author_response", inspection)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = [
            json.loads(row[0])
            for row in db.execute(
                "SELECT payload FROM events WHERE session=? AND kind='companion_revision_inspection'",
                (sid,),
            )
            if json.loads(row[0]).get("role") == role
        ]
        if previous:
            if previous[0]["inspection"] != inspection:
                raise ValueError("The committed independent inspection is immutable")
            return result
        if (
            store.session(sid)["frozen"]
            or store.version(sid, 2)["state"] != "submitted"
        ):
            raise ValueError("The companion inspection round is closed")
        save_public_sources(
            evidence.current, role, records, value.queries, "inspection-"
        )
        db.execute(
            "INSERT INTO events(session,kind,payload,created) VALUES(?,?,?,?)",
            (
                sid,
                "companion_revision_inspection",
                json.dumps({"role": role, "inspection": inspection}),
                time.time(),
            ),
        )
    return result


def public_sources(value):
    queries = {
        query.strip().casefold()
        for query in value.queries
        if 1 <= len(query.strip()) <= 500
    }
    if len(queries) < 2:
        raise ValueError("Record two distinct topical literature searches")
    records = {}
    for source in value.sources:
        parsed = urlsplit(source.url)
        host = (parsed.hostname or "").lower()
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if (
            parsed.scheme != "https"
            or "." not in host
            or host.endswith((".local", ".internal", ".test", ".example"))
            or (address is not None and not address.is_global)
            or parsed.username
            or parsed.password
            or not all(
                x.strip() for x in (source.title, source.section, source.passage)
            )
        ):
            raise ValueError(
                "Public literature needs an HTTPS source and its inspected passage"
            )
        records[source.url] = {
            **source.model_dump(),
            "target": source.url,
            "text": source.passage,
        }
    return records


def save_public_sources(folder, role, records, queries, prefix=""):
    if not records:
        return
    folder = folder / "literature" / role
    folder.mkdir(parents=True, exist_ok=True)
    for target, record in records.items():
        name = prefix + sha256(target.encode()).hexdigest() + ".json"
        (folder / name).write_text(json.dumps({**record, "queries": queries}, indent=2))


def publish(store, sid, number, role, value):
    evidence, prior = reviewer_evidence(store, sid, number)
    records = public_sources(value)
    card = validate_card(
        value.card, role, targets(evidence, role) | records.keys(), prior
    )
    if not any(
        c["target"] in records for c in card["dimensions"]["originality"]["evidence"]
    ):
        raise ValueError(
            "Originality needs a primary-source citation from your independent literature record"
        )
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT state,card FROM reviews WHERE session=? AND version=? AND reviewer=?",
            (sid, number, role),
        ).fetchone()
        if previous and previous["state"] == "completed":
            if json.loads(previous["card"]) != card:
                raise ValueError("The accepted review card is immutable")
            return {"saved": True}
        if number == 2 and not any(
            json.loads(row[0]).get("role") == role
            for row in db.execute(
                "SELECT payload FROM events WHERE session=? AND kind='companion_revision_inspection'",
                (sid,),
            )
        ):
            raise ValueError(
                "Commit the independent V2 inspection before submitting the re-review"
            )
        changed = store.save_companion_review(
            db, sid, number, role, "completed", card=card
        )
        if not changed:
            return {"saved": False}
        save_public_sources(evidence.current, role, records, value.queries)
    return {"saved": True}

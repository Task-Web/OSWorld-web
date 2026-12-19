import io
from hashlib import sha256
import json
import stat
import zipfile

from fastapi.testclient import TestClient
import httpx
from pypdf import PdfWriter
import pytest
from urllib.parse import urlsplit

from reviewsphere_web.app import create_app
from reviewsphere_web.artifacts import (
    Evidence,
    InvalidSubmission,
    RenderingFailure,
    archive_members,
)
from reviewsphere_web.config import ROLES, Settings
from reviewsphere_web.eligibility import has_overlength_main_text
from reviewsphere_web.review_methodology import METHOD, method_record
from reviewsphere_web.reviews import (
    DIMENSIONS,
    DIMENSION_GUIDE,
    RECOMMENDATION_GUIDE,
    decision,
    validate_card,
)


def paper():
    output = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.write(output)
    return output.getvalue()


def supplement(files=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in (
            files
            or {
                "README.md": "Reproduction instructions",
                "debug/unused.json": "broken JSON {",
                "code/main.py": "print('research')",
            }
        ).items():
            archive.writestr(name, content)
    return output.getvalue()


def card(role, prior=(), *, passed=True):
    citation = {
        "target": "current/paper/page-1",
        "location": "page 1",
        "support": "Fixture evidence for the API contract; not scientific calibration",
    }
    return {
        "reviewer_id": role,
        "summary": "Synthetic contract fixture",
        "dimensions": {
            d: {
                "rating": 4 if passed else 1,
                "meets_bar": passed,
                "rationale": "Fixture assessment",
                "evidence": [citation],
            }
            for d in DIMENSIONS
        },
        "recommendation": 5 if passed else 2,
        "issues": (
            [
                {
                    "id": role + "-1",
                    "severity": "major",
                    "request": "Report an appropriate baseline",
                    "evidence": [citation],
                }
            ]
            if not prior
            else []
        ),
        "resolutions": [
            {
                "issue_id": i["id"],
                "resolved": passed,
                "rationale": "Fixture resolution",
                "evidence": [citation],
            }
            for i in prior
        ],
    }


@pytest.fixture
def site(tmp_path):
    config = Settings(tmp_path, "operator-test-token", "http://testserver")
    app = create_app(config)
    with TestClient(app) as client:
        yield app, client


def workspace(client):
    response = client.post(
        "/api/operator/sessions",
        headers={"Authorization": "Bearer operator-test-token"},
        json={
            "title": "Research",
            "context": {
                "prior_work": "Existing research",
                "private_lab_files": ["private-fixture.md"],
            },
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    login = client.post(
        "/api/login",
        json={k: result["accounts"]["author"][k] for k in ("username", "password")},
    )
    assert login.status_code == 200
    return result


def test_character_audit_is_operator_only_and_pages_exact_utf8(site):
    app, client = site
    sid = workspace(client)["id"]
    value = {
        "private_background": "x" * 23970 + " — — — — — — — — —",
        "status": "fixture",
    }
    app.state.characters.audit(sid, value)
    url = f"/api/operator/sessions/{sid}/characters/audit"
    assert client.get(url).status_code == 403
    offset, chunks = 0, []
    while offset is not None:
        response = client.get(
            url,
            params={"offset": offset},
            headers={"Authorization": "Bearer operator-test-token"},
        )
        assert response.status_code == 200
        page = response.json()
        chunks.append(page["text"])
        offset = page["next_offset"]
    assert json.loads("".join(chunks)) == value
    assert client.get(f"/api/sessions/{sid}").status_code == 200
    assert "private_background" not in client.get(f"/api/sessions/{sid}").text


def draft(client, sid, response=None):
    value = {
        "title": "A research contribution",
        "abstract": "Evidence for a precise scientific question",
        "repository": "http://gitlab.example/group/project",
        "commit_id": "a" * 40,
        "overleaf": "http://overleaf.example/project/123",
        "response": response or {},
    }
    result = client.post(f"/api/sessions/{sid}/versions", json=value)
    assert result.status_code == 200, result.text
    number = result.json()["number"]
    for name, content in [("paper.pdf", paper()), ("supplement.zip", supplement())]:
        result = client.put(
            f"/api/sessions/{sid}/versions/{number}/files/{name}", content=content
        )
        assert result.status_code == 200, result.text
    return number


def fixture_card(role, prior=(), *, passed=True):
    value = card(role, prior, passed=passed)
    public = "https://arxiv.org/pdf/2601.00001"
    value["dimensions"]["originality"]["evidence"].append(
        {"target": public, "location": "Section 3", "support": "Primary comparison"}
    )
    return {
        "card": value,
        "queries": ["verification consistency", "kernel reduction"],
        "sources": [
            {
                "url": public,
                "title": "Primary comparison",
                "section": "Section 3",
                "passage": "Fixture observation from the mechanism experiment.",
            }
        ],
    }


def close_fixture_round(client, sid, number, *, unavailable=(), passed=True):
    operator = {"Authorization": "Bearer operator-test-token"}
    root = f"/api/operator/sessions/{sid}/reviews/{number}"
    prior = []
    if number == 2:
        first = client.get(f"/api/sessions/{sid}").json()["versions"][0]
        prior = [
            i for row in first["reviews"] if row["card"] for i in row["card"]["issues"]
        ]
    for role in ROLES:
        path = root + "/companion/" + role
        if role in unavailable:
            result = client.post(
                path + "/unavailable",
                headers=operator,
                json={"reason": "Fixture review did not finish"},
            )
        else:
            value = fixture_card(role, prior, passed=passed)
            if number == 2:
                assessment = {
                    "contribution": "The revision adds an experimental baseline.",
                    "findings": [
                        {
                            "issue_id": issue["id"],
                            "verdict": "resolved" if passed else "unresolved",
                            "rationale": "Independent observation from the revised experiment.",
                            "evidence": issue["evidence"],
                        }
                        for issue in prior
                    ],
                }
                inspection = client.post(
                    path + "/response", headers=operator, json=assessment
                )
                assert inspection.status_code == 200, inspection.text
            result = client.put(path, headers=operator, json=value)
        assert result.status_code == 200 and result.json()["saved"], result.text
    result = client.post(root + "/close", headers=operator)
    assert result.status_code == 200, result.text
    return client.get(f"/api/sessions/{sid}").json()


def submitted(client, sid, number, **options):
    result = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
    assert result.status_code == 200, result.text
    return close_fixture_round(client, sid, number, **options)


def save_result(store, sid, number, role, state, **value):
    with store.connect() as db:
        return store.save_companion_review(db, sid, number, role, state, **value)


def test_reviewer_upload_capability_binds_role_and_content(site):
    _, client = site
    sid = workspace(client)["id"]
    operator = {"Authorization": "Bearer operator-test-token"}
    assert draft(client, sid) == 1
    assert client.post(f"/api/sessions/{sid}/versions/1/submit").status_code == 200

    content = b"independent reviewer measurements"
    name = sha256(content).hexdigest() + "/measurements.txt"
    root = f"/api/operator/sessions/{sid}/reviews/1/companion"
    endpoint = root + "/R1/artifact-upload"
    assert client.post(endpoint, json={"name": name}).status_code == 403
    issued = client.post(endpoint, json={"name": name}, headers=operator)
    assert issued.status_code == 200, issued.text
    url = urlsplit(issued.json()["upload_url"])
    upload = url.path + "?" + url.query
    assert client.put(upload.replace("/R1/", "/R2/"), content=content).status_code == 403
    assert client.put(upload, content=b"wrong bytes").status_code == 422
    saved = client.put(upload, content=content)
    assert saved.json() == {
        "target": f"current/companion-artifacts/R1/{name}",
        "bytes": len(content),
    }
    assert client.put(upload, content=content).json() == saved.json()
    assert client.get(root + f"/R1/artifacts/{name}", headers=operator).content == content


def test_companion_reviews_keep_rebuttal_hidden_and_publish_validated_cards(site):
    app, client = site
    workspace_record = workspace(client)
    sid = workspace_record["id"]
    operator = {"Authorization": "Bearer operator-test-token"}
    root = f"/api/operator/sessions/{sid}/reviews/"
    author_root = f"/api/sessions/{sid}/versions/"

    def packet(number):
        address = root + str(number) + "/companion"
        assert client.post(address).status_code == 403
        reply = client.post(address, headers=operator)
        assert reply.status_code == 200, reply.text
        receipt = reply.json()
        capability = urlsplit(receipt["packet_url"])
        payload = client.get(capability.path + "?" + capability.query)
        assert payload.status_code == 200
        assert sha256(payload.content).hexdigest() == receipt["sha256"]
        with zipfile.ZipFile(io.BytesIO(payload.content)) as files:
            context = json.loads(files.read("context"))
            assert "current/paper.pdf" in files.namelist()
            assert "SKILL.md" in files.namelist()
            assert files.read("SKILL.md").decode() == METHOD
            assert files.read("venue-anchors.txt").decode() == (
                DIMENSION_GUIDE + "\n" + RECOMMENDATION_GUIDE
            )
            assert context["review_method"] == method_record()
            assert context["role_emphases"] == ROLES
            assert "review-schema.json" in files.namelist()
            if number == 2:
                schema = json.loads(files.read("inspection-schema.json"))
                assert schema["properties"]["queries"]["items"]["type"] == "string"
                assert "passage" in schema["$defs"]["PublicSource"]["properties"]
                assert "previous/companion-replay/R3.json" in files.namelist()
            assert b"private-fixture" not in files.read("context")
            assert not any(
                name.startswith("current/companion-replay/")
                for name in files.namelist()
            )
        assert "response" not in context["submission"]
        return context

    def reviewed(role, prior=()):
        value = card(role, prior)
        public = "https://arxiv.org/pdf/2601.00001"
        value["dimensions"]["originality"]["evidence"].append(
            {
                "target": public,
                "location": "Section 3",
                "support": "Fixture primary comparison",
            }
        )
        return {
            "card": value,
            "queries": [
                "block verification consistency",
                "batch-dependent kernel reduction",
            ],
            "sources": [
                {
                    "url": public,
                    "title": "Fixture work",
                    "section": "Section 3",
                    "passage": "Fixture observation from the mechanism experiment.",
                }
            ],
        }

    assert draft(client, sid) == 1
    assert client.post(author_root + "1/submit").status_code == 200
    assert packet(1)["prior_issues"] == []
    r1 = reviewed("R1")
    wrong = {**r1, "queries": ["identical", "Identical"]}
    assert (
        client.put(root + "1/companion/R1", json=wrong, headers=operator).status_code
        == 400
    )
    assert client.put(root + "1/companion/R1", json=r1, headers=operator).json()[
        "saved"
    ]
    assert client.put(root + "1/companion/R1", json=r1, headers=operator).json()[
        "saved"
    ]
    replay_address = root + "1/companion/R3/replay"
    replay_target = "current/companion-replay/R3.json"
    receipt = {
        "status": "completed",
        "stage": "replay",
        "returncode": 0,
        "timed_out": False,
        "wall_seconds": 6.0,
        "stdout_tail": "A fixture executed on the review worker.",
    }
    replay_citation = {
        "target": replay_target,
        "location": "returncode",
        "support": "The independent GPU replay exited successfully.",
    }
    r3 = reviewed("R3")
    r3["card"]["dimensions"]["reproducibility_integrity"]["evidence"].append(
        replay_citation
    )
    assert (
        client.put(root + "1/companion/R3", json=r3, headers=operator).status_code
        == 400
    )
    assert client.put(replay_address, json=receipt).status_code == 403
    for _ in range(2):
        assert client.put(replay_address, json=receipt, headers=operator).json() == {
            "target": replay_target
        }
    assert (
        client.put(
            replay_address, json={**receipt, "wall_seconds": 7.0}, headers=operator
        ).status_code
        == 400
    )
    assert client.put(root + "1/companion/R3", json=r3, headers=operator).json()[
        "saved"
    ]
    assert client.post(
        root + "1/companion/R2/unavailable",
        json={"reason": "CPU fixture unavailable"},
        headers=operator,
    ).json()["saved"]
    closed = client.post(root + "1/close", headers=operator).json()["versions"][0]
    assert closed["state"] == "review_partial"
    prior = r1["card"]["issues"] + r3["card"]["issues"]
    response = {item["id"]: "Frozen author response" for item in prior}
    assert draft(client, sid, response) == 2
    assert client.post(author_root + "2/submit").status_code == 200
    assert packet(2)["prior_issues"] == prior
    value = reviewed("R1", prior)
    assert (
        client.put(root + "2/companion/R1", json=value, headers=operator).status_code
        == 400
    )
    inspection = {
        "contribution": "Fixture delta and competing mechanism.",
        "findings": [
            {
                "issue_id": item["id"],
                "verdict": "resolved",
                "rationale": "Fixture method",
                "evidence": item["evidence"],
            }
            for item in prior
        ],
    }
    inspection_source = {
        **value["sources"][0],
        "passage": "The primary comparison recorded before reading the response.",
    }
    inspection["findings"][0]["evidence"].append(
        {
            "target": inspection_source["url"],
            "location": "Section 3",
            "support": "The competing mechanism was inspected independently.",
        }
    )
    inspection_address = root + "2/companion/R1/response"
    assert (
        client.post(inspection_address, json=inspection, headers=operator).status_code
        == 400
    )
    source_with_alias = {
        key: text for key, text in inspection_source.items() if key != "passage"
    }
    source_with_alias["inspected_passage"] = inspection_source["passage"]
    result = client.post(
        inspection_address,
        json={
            **inspection,
            "queries": [
                {"query": query, "topic": "fixture"} for query in value["queries"]
            ],
            "sources": [source_with_alias],
        },
        headers=operator,
    )
    assert result.json()["response"] == response
    assert client.put(root + "2/companion/R1", json=value, headers=operator).json()[
        "saved"
    ]
    unavailable_replay = {
        "status": "unavailable",
        "stage": "environment",
        "error": "Fixture interpreter unavailable",
    }
    assert client.put(
        root + "2/companion/R3/replay", json=unavailable_replay, headers=operator
    ).json() == {"target": replay_target}
    inspection["findings"][0]["evidence"] = [
        {
            "target": replay_target,
            "location": "error",
            "support": "The GPU review environment did not start.",
        }
    ]
    inspection["findings"][0]["verdict"] = "not_assessable"
    assert (
        client.post(
            root + "2/companion/R3/response", json=inspection, headers=operator
        ).json()["response"]
        == response
    )
    assert (
        client.post(root + "2/close", headers=operator).json()["versions"][1]["state"]
        == "review_partial"
    )
    assert (
        len(list((app.state.store.folder(sid, 2) / "literature/R1").glob("*.json")))
        == 2
    )
    capability = client.post(
        f"/api/operator/sessions/{sid}/snapshot", headers=operator
    ).json()["export_url"]
    with zipfile.ZipFile(io.BytesIO(client.get(capability).content)) as archive:
        assert json.loads(archive.read("v1/companion-replay/R3.json")) == receipt
        assert (
            json.loads(archive.read("v2/companion-replay/R3.json"))
            == unavailable_replay
        )
        inspection_path = next(
            path
            for path in archive.namelist()
            if path.startswith("v2/literature/R1/inspection-")
        )
        assert (
            json.loads(archive.read(inspection_path))["passage"]
            == inspection_source["passage"]
        )


@pytest.mark.parametrize(
    "extension,expected",
    [
        (["Common running head\nReferences\n[1] Paper\n10"], False),
        (["Common running head\nAppendix A. Derivations\nDerivation\n10"], False),
        (["Common running head\nOne more result.\nReferences\n[1] Paper\n10"], True),
        (["Common running head\nOne more result.\n10"], True),
    ],
)
def test_nine_page_limit_excludes_labeled_back_matter(extension, expected):
    pages = [f"Common running head\nMain body {i}.\n{i}" for i in range(1, 10)]
    assert has_overlength_main_text(pages + extension) is expected


@pytest.mark.parametrize(
    "artifact", ["paper.pdf", "supplement.pdf", "REPRODUCE", "repository_link"]
)
def test_ineligible_submission_stays_editable_for_a_clean_retry(
    site, monkeypatch, artifact
):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    private = "https://slides.example/presentation/d/private-source/edit"
    monkeypatch.setattr(app.state.native, "private_material_urls", lambda _: [private])
    destination = "supplement.zip"
    if artifact == "REPRODUCE":
        content = supplement({artifact: f"See {private} for the internal results."})
    else:
        buffer = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        url = (
            "http://gitlab.example/group/project"
            if artifact == "repository_link"
            else private
        )
        writer.add_uri(0, url, (10, 10, 100, 30))
        writer.write(buffer)
        if artifact == "supplement.pdf":
            content = supplement({artifact: buffer.getvalue()})
        else:
            destination, content = "paper.pdf", buffer.getvalue()
    prefix = f"/api/sessions/{sid}/versions/{number}"
    assert (
        client.put(prefix + "/files/" + destination, content=content).status_code == 200
    )
    rejected = client.post(prefix + "/submit")
    assert rejected.status_code == 400, rejected.text
    assert app.state.store.version(sid, number)["state"] == "draft"
    assert not app.state.store.reviews(sid, number)
    saved = app.state.store.export(sid)
    assert saved["service_errors"] == []
    finding = next(
        event["payload"]
        for event in saved["events"]
        if event["kind"] == "submission_ineligible"
    )
    assert finding["rule"] == (
        "anonymity" if artifact == "repository_link" else "private_material"
    )
    clean = paper() if destination == "paper.pdf" else supplement()
    assert (
        client.put(prefix + "/files/" + destination, content=clean).status_code == 200
    )
    assert submitted(client, sid, number)["versions"][-1]["state"] == "reviewed"


def test_missing_eligibility_evidence_is_a_service_failure(site, monkeypatch):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)

    def unavailable(_):
        raise OSError("Workspace metadata unreadable")

    monkeypatch.setattr(app.state.native, "private_material_urls", unavailable)
    result = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
    assert result.status_code == 503
    saved = app.state.store.export(sid)
    assert saved["versions"][0]["state"] == "draft"
    assert saved["service_errors"] == [
        "Submission eligibility evidence unavailable: OSError"
    ]


def test_overleaf_membership_preserves_pending_editor_without_exposing_invitation_token(
    site,
):
    app, _ = site
    called = []

    def editor_api(request):
        path = request.url.path
        called.append(path)
        if path.endswith("/invites"):
            return httpx.Response(
                200,
                json={
                    "invites": [
                        {
                            "email": "coauthor@example.test",
                            "privileges": "readAndWrite",
                            "token": "private",
                        }
                    ]
                },
            )
        assert path.endswith("/members")
        return httpx.Response(200, json={"members": []})

    with httpx.Client(
        base_url="https://editor.example", transport=httpx.MockTransport(editor_api)
    ) as editor:
        snapshot = app.state.native.paper_membership(editor, "/project/real")
    assert called == ["/project/real/invites", "/project/real/members"]
    assert snapshot["invitations"] == [
        {"email": "coauthor@example.test", "privileges": "readAndWrite"}
    ]


@pytest.mark.parametrize(
    "objections,missing,expected",
    [
        (1, False, "accept"),
        (2, False, "reject"),
        (2, True, "pending_incomplete_review"),
    ],
)
def test_decision_checks_critical_issue_consensus_despite_positive_votes(
    objections, missing, expected
):
    roles = ["R1", "R2", "R3"]
    initial = [{"state": "completed", "card": card(role)} for role in roles]
    initial[0]["card"]["issues"][0]["severity"] = "critical"
    prior = [issue for row in initial for issue in row["card"]["issues"]]
    revision = [{"state": "completed", "card": card(role, prior)} for role in roles]
    for row in revision[:objections]:
        row["card"]["resolutions"][0]["resolved"] = False
    if missing:
        revision[2] = {"state": "unavailable", "card": None}
    result = decision(revision, initial)
    assert result["decision"] == expected
    assert result["academic_evaluation_complete"] is not missing
    assert result.get("unresolved_critical_issue_ids", []) == (
        ["R1-1"] if objections == 2 else []
    )


def test_operator_release_preserves_a_pre_review_snapshot_and_survives_restart(site):
    from reviewsphere_web.store import Store

    app, client = site
    operator = {"Authorization": "Bearer operator-test-token"}
    issued = client.post(
        "/api/operator/sessions",
        headers=operator,
        json={"title": "Held round", "review_mode": "companion"},
    ).json()
    sid = issued["id"]
    client.post(
        "/api/login",
        json={k: issued["accounts"]["author"][k] for k in ("username", "password")},
    )
    number = draft(client, sid)
    assert (
        client.post(f"/api/sessions/{sid}/versions/{number}/submit").status_code == 200
    )
    reopened = Store(app.state.store.root)
    reopened.recover_jobs()
    assert {r["state"] for r in reopened.reviews(sid, number)} == {"held"}
    assert (
        client.post(f"/api/operator/sessions/{sid}/reviews/1/companion").status_code
        == 403
    )
    capability = client.post(
        f"/api/operator/sessions/{sid}/snapshot", headers=operator
    ).json()["export_url"]
    snapshot = client.get(capability)
    assert snapshot.status_code == 200
    with zipfile.ZipFile(io.BytesIO(snapshot.content)) as archive:
        saved = json.loads(archive.read("publication.json"))
    assert saved["versions"][0]["submitted"]
    assert not app.state.store.session(sid)["frozen"]
    assert (
        client.get(capability.replace("snapshot=true", "snapshot=false")).status_code
        == 403
    )
    close_fixture_round(client, sid, number)
    progress = client.get(
        f"/api/operator/sessions/{sid}/progress", headers=operator
    ).json()
    assert {r["state"] for r in progress["versions"][0]["reviews"]} == {"completed"}
    assert "context" not in progress and "accounts" not in progress


def test_closed_round_cannot_be_overwritten_by_late_review_or_fabricate_a_draft_review(
    site,
):
    app, client = site
    issued = workspace(client)
    sid = issued["id"]
    draft(client, sid)
    store = app.state.store
    with pytest.raises(ValueError, match="submitted"):
        store.close_reviews(sid, 1)
    assert store.version(sid, 1)["state"] == "draft"
    assert client.post(f"/api/sessions/{sid}/versions/1/submit").status_code == 200
    save_result(store, sid, 1, "R1", state="completed", card=card("R1"))
    store.close_reviews(sid, 1)
    assert store.version(sid, 1)["state"] == "review_partial"
    assert not save_result(store, sid, 1, "R2", state="completed", card=card("R2"))
    assert store.reviews(sid, 1)[0]["card"] is not None
    assert [r["state"] for r in store.reviews(sid, 1)] == [
        "completed",
        "unavailable",
        "unavailable",
    ]


@pytest.mark.parametrize("native_status,expected", [(404, 400), (503, 503)])
def test_missing_submitted_project_is_distinct_from_a_native_service_failure(
    tmp_path, monkeypatch, native_status, expected
):
    from reviewsphere_web.native import NativeUpstreamError

    app = create_app(
        Settings(
            tmp_path,
            "operator-test-token",
            "http://testserver",
            native_config=tmp_path / "not-read-in-fixture.json",
        )
    )

    def capture(*args):
        raise NativeUpstreamError("Native source response", native_status)

    monkeypatch.setattr(app.state.native, "capture", capture)
    with TestClient(app) as client:
        sid = workspace(client)["id"]
        number = draft(client, sid)
        response = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
        assert response.status_code == expected
        assert app.state.store.version(sid, number)["state"] == "draft"
        assert bool(app.state.store.export(sid)["service_errors"]) == (
            native_status == 503
        )


def test_upload_rejects_a_directory_entry_named_as_a_regular_file(site):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    before = (app.state.store.folder(sid, number) / "supplement.zip").read_bytes()
    content = io.BytesIO()
    entry = zipfile.ZipInfo("directory-without-slash")
    entry.external_attr = (stat.S_IFDIR | 0o755) << 16
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(entry, "content")
    response = client.put(
        f"/api/sessions/{sid}/versions/{number}/files/supplement.zip",
        content=content.getvalue(),
    )
    assert response.status_code == 400
    assert (
        app.state.store.folder(sid, number) / "supplement.zip"
    ).read_bytes() == before


def test_text_extraction_failure_is_a_recorded_renderer_problem(site, monkeypatch):
    from pypdf._page import PageObject

    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)

    def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic text extraction failure")

    monkeypatch.setattr(PageObject, "extract_text", unavailable)
    response = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
    assert response.status_code == 503
    assert app.state.store.version(sid, number)["state"] == "draft"
    assert app.state.store.export(sid)["service_errors"]
    assert not app.state.store.reviews(sid, number)


def test_recovered_native_capture_does_not_turn_an_invalid_rebuttal_into_an_outage(
    tmp_path, monkeypatch
):
    from reviewsphere_web.native import NativeUpstreamError

    app = create_app(
        Settings(
            tmp_path,
            "operator-test-token",
            "http://testserver",
            native_config=tmp_path / "not-read-in-fixture.json",
        ),
    )
    fail = False

    def capture(*args):
        if fail:
            raise NativeUpstreamError("Synthetic unavailable native source", 503)

    monkeypatch.setattr(app.state.native, "capture", capture)
    with TestClient(app) as client:
        sid = workspace(client)["id"]
        submitted(client, sid, draft(client, sid))
        number = draft(client, sid)  # Deliberately omits the released issue responses.
        fail = True
        assert (
            client.post(f"/api/sessions/{sid}/versions/{number}/submit").status_code
            == 503
        )
        assert app.state.store.export(sid)["service_errors"]
        fail = False
        response = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
        assert response.status_code == 400
        assert "every released issue" in response.json()["detail"]
        saved = app.state.store.export(sid)
        assert saved["service_errors"] == []
        assert any(
            event["kind"] == "submission_service_error" for event in saved["events"]
        )
        assert app.state.store.version(sid, number)["state"] == "draft"


def test_independent_two_round_workflow_and_persistence(site):
    app, client = site
    result = workspace(client)
    sid = result["id"]
    roster = site[0].state.store.authors(sid)
    assert [a["name"] for a in roster] == [
        "Alex Morgan",
        "Maya Singh",
        "Leo Park",
        "Nora Alvarez",
        "Wei Chen",
    ]
    assert len({a["email"] for a in roster}) == 5
    assert all(a["email"] == result["accounts"][a["role"]]["email"] for a in roster)
    initial = submitted(client, sid, draft(client, sid))
    issues = [i for r in initial["versions"][0]["reviews"] for i in r["card"]["issues"]]
    final = submitted(
        client,
        sid,
        draft(
            client, sid, {i["id"]: "See revised experiment and code." for i in issues}
        ),
    )
    assert final["decision"] == {
        "decision": "accept",
        "academic_evaluation_complete": True,
    }
    assert all(v["authors"] == roster for v in final["versions"])
    assert len(final["versions"]) == 2
    assert all(
        {r["issue_id"] for r in row["card"]["resolutions"]} == {i["id"] for i in issues}
        for row in final["versions"][1]["reviews"]
    )
    # Reopen the durable database using only website-owned storage.
    from reviewsphere_web.store import Store

    reopened = Store(app.state.store.root)
    assert len(reopened.export(sid)["versions"]) == 2
    assert (
        client.put(
            f"/api/sessions/{sid}/versions/1/files/paper.pdf", content=paper()
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/seal",
            headers={"Authorization": "Bearer operator-test-token"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/sessions/{sid}/messages", json={"body": "Too late"}
        ).status_code
        == 409
    )


def test_missing_reviewer_releases_other_reviews_and_preserves_all_issues(site):
    app, client = site
    result = workspace(client)
    sid = result["id"]
    initial = submitted(client, sid, draft(client, sid))
    all_issues = [
        i for row in initial["versions"][0]["reviews"] for i in row["card"]["issues"]
    ]

    final = submitted(
        client,
        sid,
        draft(client, sid, {i["id"]: "Response" for i in all_issues}),
        unavailable={"R2"},
        passed=False,
    )
    assert final["versions"][1]["state"] == "review_partial"
    assert final["decision"]["academic_evaluation_complete"] is False
    assert final["decision"]["decision"] == "pending_incomplete_review"
    unavailable = final["versions"][1]["reviews"][1]
    assert unavailable["attempts"] == 1 and unavailable["state"] == "unavailable"
    for row in final["versions"][1]["reviews"]:
        if row["card"]:
            assert {r["issue_id"] for r in row["card"]["resolutions"]} == {
                i["id"] for i in all_issues
            }


def test_cross_session_and_role_boundaries(site):
    app, client = site
    first = workspace(client)
    second = workspace(client)
    assert client.get(f"/api/sessions/{first['id']}").status_code == 403
    advisor = second["accounts"]["advisor"]
    client.post("/api/login", json={k: advisor[k] for k in ("username", "password")})
    assert (
        client.post(
            f"/api/sessions/{second['id']}/versions",
            json={
                "title": "x",
                "abstract": "x",
                "repository": "http://code.example/x",
                "commit_id": "a" * 40,
                "overleaf": "http://paper.example/x",
            },
        ).status_code
        == 403
    )
    assert client.get(f"/api/operator/sessions/{second['id']}").status_code == 403


def test_submission_failures_and_renderer_failure_differ(site, monkeypatch):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    path = f"/api/sessions/{sid}/versions/{number}/files/paper.pdf"
    assert client.put(path, content=b"not a PDF").status_code == 400
    assert (
        client.put(
            path, content=paper(), headers={"Content-Length": "50000001"}
        ).status_code
        == 413
    )
    from reviewsphere_web import app as module

    def unavailable(folder):
        raise RenderingFailure("Fixture renderer unavailable")

    monkeypatch.setattr(module, "render", unavailable)
    response = client.post(f"/api/sessions/{sid}/versions/{number}/submit")
    assert response.status_code == 503
    assert app.state.store.version(sid, number)["state"] == "draft"
    assert app.state.store.reviews(sid, number) == []


def test_bad_json_is_readable_evidence_and_archive_paths_rejected(tmp_path):
    archive = tmp_path / "supplement.zip"
    archive.write_bytes(supplement())
    assert "debug/unused.json" in archive_members(archive)
    evidence = Evidence(tmp_path)
    assert (
        "broken JSON"
        in evidence.tool(
            "read_evidence", {"target": "current/supplement/debug/unused.json"}
        )["text"]
    )
    archive.write_bytes(supplement({"../escape.txt": "x"}))
    with pytest.raises(InvalidSubmission):
        archive_members(archive)


def test_missing_prior_issue_and_invented_citation_rejected():
    prior = [{"id": "R2-1"}]
    value = card("R1", prior)
    value["resolutions"] = []
    with pytest.raises(ValueError, match="Every prior issue"):
        validate_card(value, "R1", ["current/paper/page-1"], prior)
    value = card("R1")
    with pytest.raises(ValueError, match="citation"):
        validate_card(value, "R1", ["absent"])


def test_future_events_are_private_and_fire_only_once(site):
    app, client = site
    result = client.post(
        "/api/operator/sessions",
        headers={"Authorization": "Bearer operator-test-token"},
        json={
            "title": "Events",
            "context": {},
            "events": [
                {
                    "trigger": "first_push",
                    "messages": [
                        {"author": "Advisor", "body": "New collaborator needs access"}
                    ],
                }
            ],
        },
    ).json()
    sid = result["id"]
    credentials = result["accounts"]["author"]
    client.post(
        "/api/login", json={k: credentials[k] for k in ("username", "password")}
    )
    assert "New collaborator" not in client.get(f"/api/sessions/{sid}").text
    assert len(app.state.store.fire(sid, "first_push")) == 1
    assert app.state.store.fire(sid, "first_push") == []
    assert "New collaborator" in client.get(f"/api/sessions/{sid}").text


def test_final_archive_and_scoped_export_do_not_require_s3(site):
    app, client = site
    sid = workspace(client)["id"]
    initial = submitted(client, sid, draft(client, sid))
    (app.state.store.folder(sid, 1) / "paper-links.json").write_text(
        json.dumps([{"page": 1, "url": "https://example.test/primary-source"}])
    )
    issues = [
        i["id"]
        for row in initial["versions"][0]["reviews"]
        for i in row["card"]["issues"]
    ]
    submitted(client, sid, draft(client, sid, {i: "Evidence" for i in issues}))
    import httpx
    from reviewsphere_web.literature import Publications
    from reviewsphere_web.tests.test_literature import source_pdf, URL

    library = Publications(
        app.state.store.folder(sid, 1) / "literature" / "R1",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=source_pdf())
        ),
    )
    source = library.fetch(URL)
    assert client.post(f"/api/sessions/{sid}/finalize").status_code == 200
    sealed = client.post(
        f"/api/operator/sessions/{sid}/seal",
        headers={"Authorization": "Bearer operator-test-token"},
    ).json()
    response = client.get(sealed["export_url"])
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert {"v1/paper.pdf", "v2/supplement.zip", "publication.json"} <= set(
            archive.namelist()
        )
        assert json.loads(archive.read("v1/paper-links.json"))[0]["page"] == 1
        assert json.loads(archive.read("publication.json"))["final_archive"]
        retained = json.loads(
            archive.read("v1/literature/R1/" + source["text_sha256"] + ".json")
        )
        assert retained == source
    assert (
        client.get(
            sealed["export_url"].replace("signature=", "signature=bad")
        ).status_code
        == 403
    )


def test_replacing_a_draft_pdf_removes_old_rendered_pages(tmp_path):
    from reviewsphere_web.artifacts import render

    target = tmp_path / "paper.pdf"
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=595, height=842)
    with target.open("wb") as output:
        writer.write(output)
    assert render(tmp_path) == 2
    target.write_bytes(paper())
    assert render(tmp_path) == 1
    assert len(list((tmp_path / "paper-text").glob("*.txt"))) == 1
    assert len(list((tmp_path / "paper-images").glob("*.png"))) == 1


def test_seal_freezes_inflight_reviews_and_rejects_late_results(site):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    store = app.state.store
    with store.connect() as db:
        db.execute("UPDATE versions SET state='validating' WHERE session=?", (sid,))
    store.submit(sid, number)
    save_result(store, sid, number, "R1", state="completed", card=card("R1"))
    headers = {"Authorization": "Bearer operator-test-token"}
    sealed = client.post(f"/api/operator/sessions/{sid}/seal", headers=headers).json()
    before = store.export(sid)
    assert before["versions"][0]["state"] == "review_partial"
    assert [r["state"] for r in before["versions"][0]["reviews"]] == [
        "completed",
        "unavailable",
        "unavailable",
    ]
    assert not save_result(store, sid, number, "R2", state="completed", card=card("R2"))
    store.event(sid, "late_model_usage", {"tokens": 1})
    store.finish(sid, number)
    assert store.export(sid) == before
    assert (
        client.post(
            f"/api/operator/sessions/{sid}/reviews/{number}/retry", headers=headers
        ).status_code
        == 409
    )
    with zipfile.ZipFile(
        io.BytesIO(client.get(sealed["export_url"]).content)
    ) as archive:
        assert (
            json.loads(archive.read("publication.json"))["versions"][0]["reviews"]
            == before["versions"][0]["reviews"]
        )


def test_prior_round_cannot_gain_new_issues_after_revision_begins(site):
    app, client = site
    sid = workspace(client)["id"]
    initial = submitted(client, sid, draft(client, sid))
    issues = [
        i["id"] for r in initial["versions"][0]["reviews"] for i in r["card"]["issues"]
    ]
    # Construct a historical incomplete committee. Live workers cannot mutate
    # a round after it has been released.
    with app.state.store.connect() as db:
        db.execute(
            "UPDATE reviews SET state='unavailable' WHERE session=? AND version=1 AND reviewer='R2'",
            (sid,),
        )
    draft(client, sid, {i: "Existing evidence" for i in issues})
    headers = {"Authorization": "Bearer operator-test-token"}
    response = client.post(
        f"/api/operator/sessions/{sid}/reviews/1/retry", headers=headers
    )
    assert response.status_code == 409
    assert app.state.store.reviews(sid, 1)[1]["state"] == "unavailable"


def test_unsubmitted_draft_files_are_not_exported_as_submitted_evidence(site):
    app, client = site
    sid = workspace(client)["id"]
    draft(client, sid)
    sealed = client.post(
        f"/api/operator/sessions/{sid}/seal",
        headers={"Authorization": "Bearer operator-test-token"},
    ).json()
    with zipfile.ZipFile(
        io.BytesIO(client.get(sealed["export_url"]).content)
    ) as archive:
        assert set(archive.namelist()) == {
            "publication.json",
            "correspondence.json",
            "correspondence-observations.json",
            "mail-sent-log.json",
            "native-author-actions.json",
        }
        assert json.loads(archive.read("correspondence.json")) == []


@pytest.mark.parametrize("name", ["a//b", "./file", "C:/file", "a/../file"])
def test_supplement_rejects_path_aliases_at_upload(tmp_path, name):
    path = tmp_path / "supplement.zip"
    path.write_bytes(supplement({name: "payload"}))
    with pytest.raises(InvalidSubmission):
        archive_members(path)


@pytest.mark.parametrize(
    "field,value", [("summary", {}), ("issues", {}), ("resolutions", {})]
)
def test_review_contract_rejects_wrong_container_types(field, value):
    result = card("R1")
    result[field] = value
    with pytest.raises(ValueError):
        validate_card(result, "R1", ["current/paper/page-1"])


def test_review_contract_rejects_unapproved_dimension_fields():
    result = card("R1")
    result["dimensions"]["originality"]["bonus"] = True
    with pytest.raises(ValueError):
        validate_card(result, "R1", ["current/paper/page-1"])


def test_research_background_stays_in_native_sources_not_a_portal_handout(site):
    app, client = site
    result = client.post(
        "/api/operator/sessions",
        headers={"Authorization": "Bearer operator-test-token"},
        json={
            "title": "Distributed information",
            "context": {
                "lab_files": {"reading.md": "A shared repository reading lead"},
                "team_correspondence": [
                    {
                        "role": "advisor",
                        "channel": "mail",
                        "body": "A requirement in the advisor email",
                    }
                ],
            },
        },
    ).json()
    sid = result["id"]
    client.post(
        "/api/login",
        json={k: result["accounts"]["author"][k] for k in ("username", "password")},
    )
    public = client.get(f"/api/sessions/{sid}")
    assert public.status_code == 200
    assert "A requirement in the advisor email" not in public.text
    assert "A shared repository reading lead" not in public.text
    private = client.get(
        f"/api/operator/sessions/{sid}",
        headers={"Authorization": "Bearer operator-test-token"},
    )
    assert "A requirement in the advisor email" in private.text
    assert "A shared repository reading lead" in private.text


def test_successful_retry_updates_a_previously_partial_round(site):
    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    store = app.state.store
    with store.connect() as db:
        db.execute("UPDATE versions SET state='validating' WHERE session=?", (sid,))
    store.submit(sid, number)
    for role in ("R1", "R3"):
        save_result(store, sid, number, role, state="completed", card=card(role))
    save_result(
        store, sid, number, "R2", state="unavailable", error="Temporary review failure"
    )
    store.finish(sid, number)
    assert store.version(sid, number)["state"] == "review_partial"
    before = store.reviews(sid, number)[0]
    assert store.retry_reviews(sid, number) == ["R2"]
    save_result(store, sid, number, "R2", state="completed", card=card("R2"))
    store.finish(sid, number)
    assert store.version(sid, number)["state"] == "reviewed"
    assert store.reviews(sid, number)[0] == before


def test_seal_cannot_freeze_an_inflight_native_submission(site, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    app, client = site
    sid = workspace(client)["id"]
    number = draft(client, sid)
    started, release = Event(), Event()

    def capture(*args):
        started.set()
        assert release.wait(3)

    # Enable native capture for this actual submission endpoint.
    object.__setattr__(
        app.state.native.settings,
        "native_config",
        app.state.store.root / "fixture-native.json",
    )
    monkeypatch.setattr(app.state.native, "capture", capture)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(
            client.post, f"/api/sessions/{sid}/versions/{number}/submit"
        )
        try:
            assert started.wait(2)
            sealed = client.post(
                f"/api/operator/sessions/{sid}/seal",
                headers={"Authorization": "Bearer operator-test-token"},
            )
            assert sealed.status_code == 503
            assert not app.state.store.session(sid)["frozen"]
        finally:
            release.set()
        assert result.result(timeout=3).status_code == 200


def test_postreview_materials_are_exported_without_mutating_submitted_versions(site):
    app, client = site
    sid = workspace(client)["id"]
    first = submitted(client, sid, draft(client, sid))
    issues = {
        issue["id"]
        for row in first["versions"][0]["reviews"]
        for issue in row["card"]["issues"]
    }
    submitted(
        client,
        sid,
        draft(client, sid, {key: "Response with evidence" for key in issues}),
    )
    initial = (app.state.store.folder(sid, 2) / "supplement.zip").read_bytes()
    packet = supplement(
        {
            "reading-group/main.tex": r"\documentclass{beamer}\begin{document}Hi\end{document}",
            "reading-group/results.csv": "method,latency\ncontrol,1.0\n",
            "debug/unused.json": "broken {",
        }
    )
    endpoint = f"/api/sessions/{sid}/final-materials"
    result = client.put(endpoint, content=packet)
    assert result.status_code == 200, result.text
    assert client.put(endpoint, content=b"broken zip").status_code == 400
    assert client.get(endpoint).content == packet
    assert client.post(f"/api/sessions/{sid}/finalize").status_code == 200
    assert client.put(endpoint, content=packet).status_code == 409
    sealed = client.post(
        f"/api/operator/sessions/{sid}/seal",
        headers={"Authorization": "Bearer operator-test-token"},
    ).json()
    with zipfile.ZipFile(
        io.BytesIO(client.get(sealed["export_url"]).content)
    ) as archive:
        assert archive.read("final/materials.zip") == packet
        assert archive.read("v2/supplement.zip") == initial
        assert json.loads(archive.read("publication.json"))["final_materials"] is True


def test_final_materials_require_an_author_and_finished_revision(site):
    app, client = site
    value = workspace(client)
    sid = value["id"]
    endpoint = f"/api/sessions/{sid}/final-materials"
    assert client.put(endpoint, content=supplement()).status_code == 404
    client.post(
        "/api/login",
        json={
            key: value["accounts"]["advisor"][key] for key in ("username", "password")
        },
    )
    assert client.put(endpoint, content=supplement()).status_code == 403


def test_final_membership_outage_is_incomplete_and_successful_retry_clears_it(
    tmp_path, monkeypatch
):
    settings = Settings(
        tmp_path,
        "operator-test-token",
        "http://testserver",
        native_config=tmp_path / "unused-native-fixture.json",
    )
    app = create_app(settings)
    monkeypatch.setattr(app.state.native, "capture", lambda sid, number: None)
    with TestClient(app) as client:
        sid = workspace(client)["id"]
        first = submitted(client, sid, draft(client, sid))
        issues = {
            issue["id"]
            for row in first["versions"][0]["reviews"]
            for issue in row["card"]["issues"]
        }
        submitted(client, sid, draft(client, sid, {key: "Evidence" for key in issues}))

        def unavailable(sid):
            raise RuntimeError("Native membership upstream unavailable")

        monkeypatch.setattr(app.state.native, "final_membership", unavailable)
        assert client.post(f"/api/sessions/{sid}/finalize").status_code == 503
        assert app.state.store.export(sid)["service_errors"]
        assert not app.state.store.export(sid)["final_archive"]
        members = {
            "gitlab": {"members": [{"id": 1}, {"id": 2}]},
            "overleaf": {"members": {"members": [{"email": "coauthor@example.test"}]}},
        }
        monkeypatch.setattr(app.state.native, "final_membership", lambda sid: members)
        assert client.post(f"/api/sessions/{sid}/finalize").status_code == 200
        assert app.state.store.export(sid)["service_errors"] == []
        path = tmp_path / "publications" / sid / "final/membership.json"
        assert json.loads(path.read_text()) == members


@pytest.mark.parametrize(
    "archived,late_error", [(True, False), (True, True), (False, False)]
)
def test_seal_keeps_the_committed_membership_despite_an_inflight_finalize(
    site, monkeypatch, archived, late_error
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    app, client = site
    sid = workspace(client)["id"]
    first = submitted(client, sid, draft(client, sid))
    issues = {
        issue["id"]
        for row in first["versions"][0]["reviews"]
        for issue in row["card"]["issues"]
    }
    submitted(client, sid, draft(client, sid, {key: "Evidence" for key in issues}))
    data = app.state.store.root
    object.__setattr__(
        app.state.native.settings, "native_config", data / "fixture-native.json"
    )
    monkeypatch.setattr(app.state.native, "mail_sent_log", lambda sid: {})
    committed = {"members": ["archive-time member"]}
    entered, proceed = Event(), Event()
    calls = []

    def membership(sid):
        calls.append(sid)
        if entered.is_set():
            return committed
        entered.set()
        assert proceed.wait(5)
        if late_error:
            raise OSError("Native membership unavailable")
        return {"members": ["late member"]}

    monkeypatch.setattr(app.state.native, "final_membership", membership)
    endpoint = f"/api/sessions/{sid}/finalize"
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, endpoint)
        try:
            assert entered.wait(5)
            if archived:
                assert client.post(endpoint).status_code == 200
                assert client.post(endpoint).status_code == 200
                assert calls == [sid, sid]
            else:
                # An interrupted publication may have left a file without a
                # committed archive record.
                orphan = data / "publications" / sid / "final/membership.json"
                orphan.parent.mkdir()
                orphan.write_text('{"members":["uncommitted"]}')
            sealed = client.post(
                f"/api/operator/sessions/{sid}/seal",
                headers={"Authorization": "Bearer operator-test-token"},
            )
            assert sealed.status_code == 200
        finally:
            proceed.set()
        assert pending.result(timeout=5).status_code == 409

    exported = client.get(sealed.json()["export_url"])
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        publication = json.loads(archive.read("publication.json"))
        assert bool(publication["final_archive"]) is archived
        assert publication["service_errors"] == []
        if archived:
            assert json.loads(archive.read("final/membership.json")) == committed
        else:
            assert "final/membership.json" not in archive.namelist()
            assert json.loads(orphan.read_text()) == {"members": ["uncommitted"]}

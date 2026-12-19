from concurrent.futures import ThreadPoolExecutor
import io
import json
from threading import Event
from urllib.parse import urlsplit
import zipfile

from fastapi.testclient import TestClient
import pytest

from reviewsphere_web.app import create_app
from reviewsphere_web.config import Settings

from test_publication import paper, supplement


OPERATOR = {"Authorization": "Bearer operator"}
REVIEW = {
    "summary": "The submission switches batching modes based on queue depth.",
    "strengths": "The paired workload in Section 4 controls for input differences.",
    "weaknesses": "Table 2 excludes dropped offers from the latency distribution.",
    "questions": "How many offered requests meet the deadline in each regime?",
    "recommendation": 3,
    "confidence": 4,
    "justification": "The reported completed-only p95 is insufficient for the SLO.",
}


def role_headers(client, workspace, role="author"):
    credentials = workspace["accounts"][role]
    response = client.post(
        "/api/login",
        json={"username": credentials["username"], "password": credentials["password"]},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def seed(client, sid, kind, phase, delay, window):
    value = {
        "phase": phase,
        "delay_seconds": delay,
        "window_seconds": window,
        "paper_number": "RS-184" if kind == "camera-ready" else "RS-327",
        "title": "Timed venue work",
        "instructions": "Make the changes described in the decision or submit your review.",
        "mail": "The venue has a new assignment for you.",
        "chat": "Could you take a look at the venue task?",
        "overleaf": "https://editor.example/project/abcdef012345abcdef012345",
        "gitlab": "https://git.example/lab/earlier-work",
        "source": {
            "asset": "fixture",
            "members": (
                {"input.pdf": "paper.pdf", "requests.csv": "requests.csv"}
                if kind == "camera-ready"
                else {"input.pdf": "paper.pdf", "data.zip": "supplement.zip"}
            ),
        },
        "signed_source": {},
    }
    response = client.put(
        f"/api/operator/sessions/{sid}/assignments/{kind}", headers=OPERATOR, json=value
    )
    assert response.status_code == 200, response.text


@pytest.fixture
def venue(tmp_path, monkeypatch):
    def imported(project, sources, *, archive_directory):
        values = {
            "paper.pdf": paper(),
            "requests.csv": b"workload,run_id,request_index,latency_ms\n",
            "supplement.zip": supplement(),
        }
        return {name: values[name] for name in project["source"]["members"].values()}

    monkeypatch.setattr("reviewsphere_web.assignments.project_files", imported)
    settings = Settings(tmp_path, "operator", public_origin="https://venue.example")
    app = create_app(settings)
    clock = [1000.0]
    app.state.assignments.now = lambda: clock[0]
    delivered = []

    def notify(sid, message, channel, conversation):
        delivered.append((sid, message, channel, conversation))
        return {channel}

    monkeypatch.setattr(app.state.native, "deliver", notify)
    with TestClient(app) as client:
        workspace = client.post(
            "/api/operator/sessions", headers=OPERATOR, json={"title": "Research venue"}
        ).json()
        sid = workspace["id"]
        author = role_headers(client, workspace)
        advisor = role_headers(client, workspace, "advisor")
        seed(client, sid, "camera-ready", "research", 1800, 4500)
        seed(client, sid, "external-review", "revision", 900, 3600)
        yield client, app, sid, author, advisor, clock, delivered


def phase(client, sid, name, action):
    response = client.post(
        f"/api/operator/sessions/{sid}/assignment-phases/{name}/{action}",
        headers=OPERATOR,
    )
    assert response.status_code == 200, response.text
    return response.json()["assignments"][0]


def tick(app):
    assignments = app.state.assignments
    assignments.tick()
    for future in list(assignments.pending.values()):
        future.result(timeout=5)


def published(client, sid, author):
    return client.get(f"/api/sessions/{sid}", headers=author).json()["assignments"]


def test_assignments_open_on_distinct_clocks_and_are_private(venue):
    client, app, sid, author, advisor, clock, delivered = venue
    root = f"/api/sessions/{sid}/assignments"
    assert published(client, sid, author) == []
    assert (
        client.get(
            root + "/external-review/input/paper.pdf", headers=author
        ).status_code
        == 404
    )
    assert phase(client, sid, "research", "open")["scheduled_at"] == 2800
    clock[0] = 2799
    tick(app)
    assert published(client, sid, author) == []
    assert phase(client, sid, "research", "open")["scheduled_at"] == 2800
    clock[0] = 2800
    tick(app)
    camera = published(client, sid, author)[0]
    assert camera["released_at"] == 2800 and camera["due_at"] == 7300
    assert camera["notifications"] == ["mail", "chat"]
    assert (
        client.get(root + "/camera-ready/input/paper.pdf", headers=author).status_code
        == 200
    )
    assert (
        client.get(root + "/camera-ready/input/paper.pdf", headers=advisor).status_code
        == 403
    )
    assert (
        client.get(
            root + "/camera-ready/input/requests.csv", headers=author
        ).status_code
        == 404
    )
    assert len(delivered) == 2
    assert phase(client, sid, "research", "close")["status"] == "missing"
    assert phase(client, sid, "revision", "open")["scheduled_at"] == 3700
    clock[0] = 3699
    tick(app)
    assert len(published(client, sid, author)) == 1
    clock[0] = 3700
    tick(app)
    review = published(client, sid, author)[1]
    assert review["released_at"] == 3700 and review["due_at"] == 7300
    assert len(delivered) == 4
    assert any(
        job[3] == "dm-advisor" and "assignment-external-review" in job[1]["body"]
        for job in delivered
    )
    assert (
        client.get(
            root + "/external-review/input/supplement.zip", headers=advisor
        ).status_code
        == 403
    )
    assert (
        client.get(
            root + "/external-review/input/supplement.zip", headers=author
        ).status_code
        == 200
    )


def test_on_time_camera_and_review_are_exported_without_main_submissions(
    venue, monkeypatch
):
    client, app, sid, author, advisor, clock, _ = venue
    source = supplement({"main.tex": r"\documentclass{article}"})
    monkeypatch.setattr(
        app.state.native,
        "capture_paper_source",
        lambda sid, url, target: target.write_bytes(source),
    )
    root = f"/api/sessions/{sid}/assignments"
    camera = root + "/camera-ready"
    review = root + "/external-review"
    phase(client, sid, "research", "open")
    clock[0] = 2800
    tick(app)
    assert client.post(camera + "/submit", headers=author).status_code == 400
    assert (
        client.put(
            camera + "/files/paper.pdf", headers=author, content=b"broken"
        ).status_code
        == 400
    )
    assert (
        client.put(
            camera + "/files/paper.pdf", headers=author, content=paper()
        ).status_code
        == 200
    )
    assert (
        client.put(
            camera + "/files/supplement.zip", headers=author, content=supplement()
        ).status_code
        == 200
    )
    assert client.post(camera + "/submit", headers=author).json()["received_at"] == 2800
    assert phase(client, sid, "research", "close")["status"] == "submitted"
    phase(client, sid, "revision", "open")
    clock[0] = 3700
    tick(app)
    assert (
        client.post(review + "/submit", headers=advisor, json=REVIEW).status_code == 403
    )
    assert (
        client.post(
            review + "/submit", headers=author, json={**REVIEW, "summary": " "}
        ).status_code
        == 422
    )
    assert (
        client.post(review + "/submit", headers=author, json=REVIEW).status_code == 200
    )
    assert (
        client.post(review + "/submit", headers=author, json=REVIEW).status_code == 409
    )
    assert phase(client, sid, "revision", "close")["status"] == "submitted"
    url = client.post(f"/api/operator/sessions/{sid}/seal", headers=OPERATOR).json()[
        "export_url"
    ]
    address = urlsplit(url)
    data = client.get(address.path + "?" + address.query)
    assert data.status_code == 200
    with zipfile.ZipFile(io.BytesIO(data.content)) as bundle:
        exported = json.loads(bundle.read("publication.json"))
        assert exported["versions"] == []
        assert [row["status"] for row in exported["assignments"]] == [
            "submitted",
            "submitted",
        ]
        assert (
            json.loads(bundle.read("assignments/external-review/official-review.json"))
            == REVIEW
        )
        assert bundle.read("assignments/camera-ready/overleaf-source.zip") == source
        assert bundle.read("assignments/camera-ready/paper.pdf").startswith(b"%PDF-")


def test_notification_retries_keep_one_channel_and_deadline_immutable(
    venue, monkeypatch
):
    client, app, sid, author, _, clock, delivered = venue

    def one_channel(sid, message, channel, conversation):
        delivered.append((sid, message, channel, conversation))
        if channel == "mail":
            raise OSError("fixture mail outage")
        return {channel}

    monkeypatch.setattr(app.state.native, "deliver", one_channel)
    phase(client, sid, "revision", "open")
    clock[0] = 1900
    tick(app)
    clock[0] = 1915
    tick(app)
    assert sorted(job[2] for job in delivered) == ["chat", "mail", "mail"]
    mailed = [job[1] for job in delivered if job[2] == "mail"]
    assert mailed[0] == mailed[1]
    assert published(client, sid, author)[0]["notifications"] == ["chat"]
    clock[0] = 5501
    assert (
        client.post(
            f"/api/sessions/{sid}/assignments/external-review/submit",
            headers=author,
            json=REVIEW,
        ).status_code
        == 409
    )
    assert phase(client, sid, "revision", "close")["status"] == "expired"


@pytest.mark.parametrize(
    "close_at, expected", [(1500, "not_reached"), (3000, "incomplete")]
)
def test_close_before_release_and_lost_notifications_are_distinct(
    venue, monkeypatch, close_at, expected
):
    client, app, sid, author, _, clock, _ = venue
    monkeypatch.setattr(app.state.native, "deliver", lambda *args: set())
    phase(client, sid, "research", "open")
    if close_at > 2800:
        clock[0] = 2800
        tick(app)
    clock[0] = close_at
    assert phase(client, sid, "research", "close")["status"] == expected
    clock[0] = 8000
    tick(app)
    assert [item["status"] for item in published(client, sid, author)] == (
        ["incomplete"] if expected == "incomplete" else []
    )


def test_phase_close_keeps_an_already_received_camera_upload(venue, monkeypatch):
    client, app, sid, author, _, clock, _ = venue
    blocked, finish = Event(), Event()

    def capture(sid, url, target):
        blocked.set()
        assert finish.wait(5)
        target.write_bytes(supplement())

    monkeypatch.setattr(app.state.native, "capture_paper_source", capture)
    phase(client, sid, "research", "open")
    clock[0] = 2800
    tick(app)
    root = f"/api/sessions/{sid}/assignments/camera-ready"
    assert (
        client.put(
            root + "/files/paper.pdf", headers=author, content=paper()
        ).status_code
        == 200
    )
    assert (
        client.put(
            root + "/files/supplement.zip", headers=author, content=supplement()
        ).status_code
        == 200
    )
    with ThreadPoolExecutor() as executor:
        posted = executor.submit(client.post, root + "/submit", headers=author)
        try:
            assert blocked.wait(5)
            clock[0] = 7301
            assert phase(client, sid, "research", "close")["status"] == "validating"
            assert (
                client.post(
                    f"/api/operator/sessions/{sid}/seal", headers=OPERATOR
                ).status_code
                == 503
            )
            assert client.post(root + "/submit", headers=author).status_code == 409
        finally:
            finish.set()
        assert posted.result(timeout=5).json()["received_at"] == 2800
    assert phase(client, sid, "research", "close")["status"] == "submitted"

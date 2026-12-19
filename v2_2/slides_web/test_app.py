import base64
from contextlib import nullcontext
import hashlib
import io
import json
import zipfile

from fastapi.testclient import TestClient
import pytest

from slides_web import assets
from slides_web.app import Settings, create_app

OPERATOR = {"Authorization": "Bearer operator-fixture"}


def bundle(pages=3):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3ioAAAAASUVORK5CYII="
    )
    value = {
        "title": "A laboratory reading",
        "slides": [
            {
                "page": i,
                "title": "Page " + str(i),
                "semantic_text": "A research question, not a measured result.",
                "note": "Private discussion",
                "image_file": f"pages/{i}.png",
            }
            for i in range(1, pages + 1)
        ],
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("document.json", json.dumps(value))
        for slide in value["slides"]:
            archive.writestr(slide["image_file"], png)
    return stream.getvalue()


def pin(data):
    return {
        "url": "https://cdn-lfs.hf.co/fixture?X-Amz-Signature=temporary",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


@pytest.fixture
def site(tmp_path, monkeypatch):
    downloads = []
    data = bundle()

    class Reply(io.BytesIO):
        status = 200

    class Opener:
        def open(self, request, timeout):
            downloads.append(request.full_url)
            return Reply(data)

    monkeypatch.setattr(assets, "build_opener", lambda *args: Opener())
    settings = Settings(tmp_path, "operator-fixture", "https://slides.example")
    with TestClient(create_app(settings), base_url="https://slides.example") as client:
        yield client, settings, downloads, data


def workspace(client, sid="a" * 24):
    people = [
        {
            "username": sid + role,
            "password": "fixture-password-" + role,
            "role": role,
            "name": role.title(),
            "email": role + "@research.example",
        }
        for role in (
            "author",
            "advisor",
            "collaborator",
            "collaborator_2",
            "collaborator_3",
        )
    ]
    result = client.post(
        "/api/operator/workspaces",
        json={"id": sid, "members": people},
        headers=OPERATOR,
    )
    assert result.status_code == 200, result.text
    return result.json(), people


def import_deck(client, data, sid="a" * 24, key="reading"):
    return client.post(
        f"/api/operator/workspaces/{sid}/presentations",
        json={"key": key, "source": pin(data)},
        headers=OPERATOR,
    )


def test_empty_service_imports_arbitrary_deck_and_isolates_workspaces(site):
    client, _, downloads, data = site
    assert client.get("/health").json()["ready"]
    record, people = workspace(client)
    assert record["presentations"] == []
    result = import_deck(client, data)
    assert result.status_code == 200
    deck = result.json()
    assert len(deck["slides"]) == 3
    endpoint = "/api/presentations/" + "a" * 24 + ".reading"
    assert client.get(deck["url"]).status_code == 200
    assert "Private discussion" not in client.get(deck["url"]).text
    assert (
        client.get(endpoint).status_code
        == client.get(endpoint + "/pages/1").status_code
        == 401
    )
    for person in people:
        assert (
            client.post(
                "/api/login", json={k: person[k] for k in ("username", "password")}
            ).status_code
            == 200
        )
        value = client.get(endpoint).json()
        assert len(value["members"]) == 5
        assert all("password" not in member for member in value["members"])
        assert "X-Amz-Signature" not in json.dumps(value)
        for page in range(1, 4):
            image = client.get(endpoint + "/pages/" + str(page))
            assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
        assert client.get(endpoint + "/pages/4").status_code == 404
    # Repeating setup preserves the stored data and does not need a still-valid URL.
    assert import_deck(client, data).json() == deck
    assert len(downloads) == 1
    _, others = workspace(client, "b" * 24)
    client.post("/api/login", json={k: others[0][k] for k in ("username", "password")})
    assert (
        client.get(endpoint).status_code
        == client.get(endpoint + "/pages/1").status_code
        == 403
    )


def test_credentials_and_imported_content_survive_restart_without_download(site):
    client, settings, downloads, data = site
    _, people = workspace(client)
    assert import_deck(client, data).status_code == 200
    with TestClient(
        create_app(settings), base_url="https://slides.example"
    ) as restarted:
        assert (
            restarted.post(
                "/api/login", json={k: people[0][k] for k in ("username", "password")}
            ).status_code
            == 200
        )
        path = "/api/presentations/" + "a" * 24 + ".reading"
        assert restarted.get(path).json()["title"] == "A laboratory reading"
        assert restarted.get(path + "/pages/3").status_code == 200
    assert len(downloads) == 1
    raw = (settings.data / "slides.sqlite").read_bytes()
    assert b"fixture-password" not in raw and b"X-Amz-Signature" not in raw
    assert (
        client.post(
            "/api/operator/workspaces", json={"id": "b" * 24, "members": people}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/login", json={"username": people[0]["username"], "password": "wrong"}
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    "change,status",
    [
        ({"url": "https://127.0.0.1/private"}, 400),
        ({"url": "https://hf.co.evil.example/data"}, 400),
        ({"sha256": "0" * 64}, 502),
        ({"bytes": 1}, 502),
    ],
)
def test_failed_import_does_not_publish_partial_content(site, change, status):
    client, _, _, data = site
    workspace(client)
    result = client.post(
        "/api/operator/workspaces/" + "a" * 24 + "/presentations",
        json={"key": "reading", "source": {**pin(data), **change}},
        headers=OPERATOR,
    )
    assert result.status_code == status
    assert (
        client.get("/api/operator/workspaces/" + "a" * 24, headers=OPERATOR).json()[
            "presentations"
        ]
        == []
    )


@pytest.mark.parametrize(
    "name", ["../escape.png", "/absolute.png", "pages/../escape.png"]
)
def test_archive_paths_cannot_escape_presentation_storage(name):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(name, b"image")
    with pytest.raises(ValueError, match="Unsafe presentation"):
        assets.document(stream.getvalue())


def test_presentation_keys_cannot_overwrite_an_existing_input(site):
    client, _, _, data = site
    workspace(client)
    assert import_deck(client, data).status_code == 200
    other = bundle(2)
    assert import_deck(client, other).status_code == 409


def test_reviewsphere_does_not_host_slides(tmp_path):
    from reviewsphere_web.app import create_app as venue
    from reviewsphere_web.config import Settings as VenueSettings

    with TestClient(venue(VenueSettings(tmp_path, "fixture"))) as client:
        assert (
            client.get("/presentation/d/" + "a" * 24 + ".reading/edit").status_code
            == 404
        )
        assert (
            client.get("/api/presentations/" + "a" * 24 + ".reading").status_code == 404
        )


def test_native_suite_imports_through_the_independent_slides_service(
    site, tmp_path, monkeypatch
):
    from reviewsphere_web.config import Settings as VenueSettings
    from reviewsphere_web.native import NativeServices
    from reviewsphere_web.store import Store

    client, _, downloads, data = site
    supplied = pin(data)
    source = {
        "asset": "reading",
        "bytes": supplied["bytes"],
        "sha256": supplied["sha256"],
    }
    store = Store(tmp_path / "venue")
    case = store.create(
        "Lab", {"presentations": [{"key": "reading", "source": source}]}
    )
    service = {
        "origin": "https://slides.example",
        "internal_url": "http://slides:8000",
        "operator_token": "operator-fixture",
    }
    native = NativeServices(VenueSettings(tmp_path / "venue", "other-token"), store)
    monkeypatch.setattr(native, "client", lambda value: nullcontext(client))
    monkeypatch.setattr(native, "config", lambda: {"slides": service})
    decks = native.provision_slides(
        case["id"], case["accounts"], {"slides": service}, {"reading": supplied}
    )
    assert native.presentation(case["id"], "reading") == decks[0]
    assert (
        native.provision_slides(case["id"], case["accounts"], {"slides": service})
        == decks
    )
    assert len(downloads) == 1
    assert "X-Amz-Signature" not in json.dumps(store.session(case["id"]))
    for person in case["accounts"].values():
        assert (
            client.post(
                "/api/login", json={k: person[k] for k in ("username", "password")}
            ).status_code
            == 200
        )
        assert (
            client.get("/api/presentations/" + case["id"] + ".reading").json()[
                "viewer"
            ]["name"]
            == person["name"]
        )


def test_osworld_healthz(site):
    client, _, _, _ = site
    response = client.get("/_osworld/healthz")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "ready": True, "service": "slides"}


def test_mounted_presentation_import_uses_only_the_digest(tmp_path, monkeypatch):
    data = bundle()
    online_pin = pin(data)
    source = {name: online_pin[name] for name in ("bytes", "sha256")}
    archives = tmp_path / "archives"
    archives.mkdir()
    archive_path = archives / (source["sha256"] + ".zip")
    archive_path.write_bytes(data)
    settings = Settings(
        tmp_path / "site",
        "operator-fixture",
        "https://slides.example",
        archive_directory=archives,
    )

    def fail_network(*args):
        pytest.fail("Mounted presentation import used HTTP")

    monkeypatch.setattr(assets, "build_opener", fail_network)
    with TestClient(create_app(settings)) as client:
        workspace(client)
        url = "/api/operator/workspaces/" + "a" * 24 + "/presentations"
        imported = client.post(
            url, json={"key": "reading", "source": source}, headers=OPERATOR
        )
        assert imported.status_code == 200
        assert imported.json()["archive_sha256"] == source["sha256"]

        assert (
            client.post(
                url, json={"key": "remote", "source": online_pin}, headers=OPERATOR
            ).status_code
            == 400
        )
        archive_path.write_bytes(b"?" * len(data))
        assert (
            client.post(
                url, json={"key": "damaged", "source": source}, headers=OPERATOR
            ).status_code
            == 502
        )


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_documentation_is_disabled(site, path):
    client, _, _, _ = site
    assert client.get(path).status_code == 404

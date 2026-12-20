"""Unit and contract tests for Wayfinder schematic transit diagram, schema and UI."""

from fastapi.testclient import TestClient
from sqlalchemy import insert

import rental_web_core.db as db
from wayfinder_web.launch import create_app


def _make_wayfinder_client(tmp_path, monkeypatch, run_id="wayfinder-unit"):
    url = "sqlite:///" + str(tmp_path / "wayfinder.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RENTAL_RUN", run_id)
    db.configure_engine(url)
    db.migrate()
    with db.engine.begin() as conn:
        conn.execute(
            insert(db.runs).values(
                id=run_id,
                revision=0,
                clock="2026-11-23T08:15:00+11:00",
                frozen=0,
            )
        )
    with db.transaction(run_id, mutable=True) as s:
        s.put(
            "journey_stop",
            {
                "name": "Unit 4, 16 Burwood Road, Burwood NSW",
                "type": "address",
                "lat": -33.8782,
                "lon": 151.1041,
            },
            id="home",
        )
        s.put(
            "journey_stop",
            {"name": "Burwood Station", "type": "stop"},
            id="burwood",
        )
        s.put(
            "journey_stop",
            {"name": "Central Station", "type": "stop"},
            id="central",
        )
        s.put(
            "journey_walk",
            {
                "from": "home",
                "to": "burwood",
                "minutes": 5,
                "metres": 380,
                "directions": "Head north on Burwood Rd",
                "source": "Unit test",
            },
            id="w-1",
        )
        s.put(
            "journey_service",
            {
                "from": "burwood",
                "to": "central",
                "depart": "2026-11-23T08:24:00+11:00",
                "arrive": "2026-11-23T08:38:00+11:00",
                "mode": "train",
                "line": "T2",
                "trip_id": "t2-1",
                "source": "Unit test",
            },
            id="s-1",
        )
        s.put(
            "journey_network",
            {
                "dates": ["2026-11-23"],
                "departure_policy": "just_in_time",
                "precision": "minute",
            },
            id="published",
        )
    return TestClient(create_app())


def test_wayfinder_serves_offline_schematic_assets_and_preserves_selectors(
    tmp_path, monkeypatch
):
    client = _make_wayfinder_client(tmp_path, monkeypatch)
    page = client.get("/trip-planner/plan")
    assert page.status_code == 200
    html = page.text
    for token in (
        'id="map-pane"',
        'id="origin"',
        'id="destination"',
        'id="reverse"',
        'id="time"',
        'id="transit"',
        'id="walk"',
        'id="location-search"',
        'id="suggestions"',
        'id="results"',
        'id="date-time"',
        'id="apply-time"',
        "/static/journey/sydney-map.js",
        "/static/journey/app.js",
        "/static/journey/style.css",
    ):
        assert token in html
    assert "http://" not in html and "https://" not in html
    assert "style=" not in html
    assert "▣" not in html
    assert "<svg class=\"mode-ico\"" in html

    for path in (
        "/static/journey/sydney-map.js",
        "/static/journey/app.js",
        "/static/journey/style.css",
    ):
        asset = client.get(path)
        assert asset.status_code == 200
        # Ensure strict offline & CSP compliance (only XML SVG namespace URI allowed in JS)
        cleaned = asset.text.replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in cleaned and "https://" not in cleaned
        assert "style=" not in cleaned


def test_wayfinder_locations_preserve_baseline_schema_without_exposing_extra_fields(
    tmp_path, monkeypatch
):
    client = _make_wayfinder_client(tmp_path, monkeypatch)
    state = client.get("/api/state").json()
    assert state["site"] == "maps"
    by_id = {loc["id"]: loc for loc in state["journey_locations"]}
    assert set(by_id["home"].keys()) == {"id", "name", "type"}
    assert set(by_id["burwood"].keys()) == {"id", "name", "type"}
    assert by_id["burwood"]["type"] == "stop"

    res = client.post(
        "/api/action/journey",
        headers={"Content-Type": "application/json", "idempotency-key": "wf-test-1"},
        json={
            "origin": "home",
            "destination": "central",
            "at": "2026-11-23T08:15:00+11:00",
            "arrive_by": False,
            "mode": "transit",
        },
    )
    assert res.status_code == 200
    trip = res.json()["result"]
    assert trip["depart"] == "2026-11-23T08:19:00+11:00"
    assert trip["arrive"] == "2026-11-23T08:38:00+11:00"
    assert trip["minutes"] == 19


def test_wayfinder_honest_schematic_corridors_and_no_invented_geography(
    tmp_path, monkeypatch
):
    client = _make_wayfinder_client(tmp_path, monkeypatch)
    css = client.get("/static/journey/style.css").text
    app_js = client.get("/static/journey/app.js").text
    map_js = client.get("/static/journey/sydney-map.js").text

    # Narrow viewport keeps #map-pane visible & interactive (stacked below panel)
    assert ".map{display:none}" not in css
    assert "min-height:460px;height:52vh" in css

    # Client-side guard prevents HTTP 422 when origin === destination
    assert "if(origin===destination)" in app_js
    assert "Choose a different destination to plan a route." in app_js

    # Expanded walk leg should not duplicate 'Walk' next to the Walk badge
    assert "const modeLabel=leg.mode==='walk'?''" in app_js

    # Server clock is preserved without silent wall-clock fallback or auto-mode switching
    assert "function serverClock()" in app_js
    assert "el.disabled=draftMode==='now'" in app_js

    # Honest schematic diagram: no misleading scale bar, no dataset count, no T4/T8, no address geocoding
    assert "Schematic transit diagram (not to scale)" in map_js
    assert "scale-bar-line" not in map_js and "scale-bar-line" not in css
    assert "updateScaleBar" not in map_js
    assert "in network" not in map_js
    assert "SUBURB_COORDS" not in map_js
    assert "hashStr" not in map_js
    assert "route-missing-line" not in map_js and "route-missing-line" not in css
    assert "T4" not in map_js and "T8" not in map_js
    assert "resolveStationLocation" in map_js
    assert "isTransitStationType" in map_js
    assert "function placeTransferLabel(" in map_js
    assert "function boxesOverlap(" in map_js
    # M1 includes Epping -> Gadigal and Board/Alight pins derive strictly from real transit leg endpoints
    assert "'epping','macquarie_park','chatswood'" in map_js
    assert "const transitLegs=hasRoute?res.legs.filter(leg=>leg.mode!=='walk'):[];" in map_js
    assert "resolveRouteStationByName(transitLegs[0].from)" in map_js
    assert "resolveRouteStationByName(transitLegs[transitLegs.length-1].to)" in map_js

"""Isolated synthetic fixture for offline product contract tests."""

import pytest
from sqlalchemy import insert
import rental_web_core.db as db
from rental_web_core.app import make_app


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "rental_products.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RENTAL_RUN", "unit-run")
    monkeypatch.setenv("OPERATOR_KEY", "unit-operator-secret")
    db.configure_engine(url)
    db.migrate()
    with db.engine.begin() as conn:
        conn.execute(
            insert(db.runs).values(
                id="unit-run",
                revision=0,
                clock="2026-11-23T07:30:00+11:00",
                frozen=0,
            )
        )
    with db.transaction("unit-run", mutable=True) as s:
        s.put(
            "person",
            {
                "name": "Jordan Example",
                "email": "jordan@example.test",
                "roles": ["Applicant"],
            },
            id="jordan",
        )
        s.put(
            "person",
            {
                "name": "Harbor Letting",
                "email": "letting@example.test",
                "roles": ["Letting agent"],
            },
            id="letting",
        )
        s.put(
            "ad",
            {
                "site": "rooms",
                "unit": "U-10",
                "title": "Sunny private room near station",
                "address_text": "10 Station Street",
                "body": "Furnished room with desk and wardrobe.",
                "rent_week": 340,
                "available_from": "2026-11-28",
                "posted_at": "2026-11-20T09:00:00+11:00",
                "rental_type": "Share Accommodation",
                "property_type": "House",
                "identity_verified": True,
                "contact": "letting",
                "photos": [],
            },
            id="AD-10",
        )
        for sid, name, kind in [
            ("home", "10 Station Street", "address"),
            ("station", "Station Platform", "stop"),
            ("hub", "Central Hub", "stop"),
            ("work", "200 Civic Plaza", "address"),
        ]:
            s.put("journey_stop", {"name": name, "type": kind}, id=sid)
        for src, dst, mins in [
            ("home", "station", 6),
            ("station", "home", 6),
            ("hub", "work", 5),
            ("work", "hub", 5),
        ]:
            s.put(
                "journey_walk",
                {"from": src, "to": dst, "minutes": mins, "source": "Unit test"},
                id=f"{src}-{dst}",
            )
        s.put(
            "journey_service",
            {
                "from": "station",
                "to": "hub",
                "depart": "2026-11-23T07:45:00+11:00",
                "arrive": "2026-11-23T08:05:00+11:00",
                "mode": "train",
                "line": "T1",
                "trip_id": "trip-1",
                "source": "Unit test timetable",
            },
            id="svc-1",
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
        s.put(
            "quote",
            {
                "owner": "jordan",
                "issuer": "letting",
                "unit": "U-10",
                "unit_label": "10 Station Street",
                "rent_week": 340,
                "term_weeks": 26,
                "deposit_cents": 136000,
                "advance_cents": 68000,
                "status": "offered",
                "start": "2026-11-28",
                "valid_until": "2026-11-30T17:00:00+11:00",
                "released": True,
            },
            id="Q-10",
        )
        s.put("account", {"owner": "jordan", "balance_cents": 500000}, id="everyday")
        s.put(
            "payee",
            {
                "owner": "jordan",
                "name": "Harbor Letting Trust",
                "bsb": "062-000",
                "account": "12345678",
            },
            id="letting",
        )
    return {
        "app": make_app(default_actor="jordan", run_id="unit-run"),
        "operator": make_app(default_actor="jordan", operator=True, run_id="unit-run"),
    }

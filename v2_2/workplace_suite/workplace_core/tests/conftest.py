"""Neutral product records, independent of any benchmark task."""

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool
from workplace_core import db, extensions


@pytest.fixture
def workspace(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    monkeypatch.setattr(db, "engine", engine)
    db.meta.create_all(engine)
    token = extensions.bind(None)
    with engine.begin() as connection:
        for run in ["development", "other"]:
            connection.execute(
                insert(db.runs).values(
                    id=run, revision=0, clock="2027-04-12T09:00:00+00:00", frozen=0
                )
            )
            store = db.Store(connection, run)
            for actor, role, department in [
                ("lee", [], "design"),
                ("noor", [], "studio"),
                ("outsider", [], "design"),
                ("facilities", ["facilities"], "operations"),
                ("finance", ["finance"], "operations"),
                ("manager-a", ["department_approver"], "design"),
                ("manager-b", ["department_approver"], "studio"),
            ]:
                store.put(
                    "user",
                    dict(
                        name=actor.title(),
                        email=actor + "@example.test",
                        department=department,
                        roles=role,
                    ),
                    id=actor,
                )
            for department, approvers in [
                ("design", ["manager-a"]),
                ("studio", ["manager-b"]),
                ("operations", ["facilities"]),
            ]:
                store.put(
                    "department",
                    dict(name=department, approvers=approvers, budget_cents=100000),
                    id=department,
                )
            store.put(
                "cost_center_registry",
                dict(codes={"sales": "design", "engineering": "studio"}),
                id="configured",
            )
            store.put(
                "room",
                dict(
                    name="Green room",
                    capacity=10,
                    building="Office",
                    floor=1,
                    x=10,
                    y=10,
                    approval_required=True,
                    approver="facilities",
                    active=True,
                    features=["Display"],
                    hours="08:00–18:00",
                    description="Meeting space",
                ),
                id="green",
            )
            store.put(
                "room",
                dict(
                    name="Blue room",
                    capacity=12,
                    building="Office",
                    floor=1,
                    x=30,
                    y=10,
                    approval_required=True,
                    approver="facilities",
                    active=True,
                    features=["Display"],
                    hours="08:00–18:00",
                    description="Meeting space",
                ),
                id="blue",
            )
            store.put(
                "project_case",
                dict(
                    phase="initial",
                    date="2027-04-12",
                    editors=["lee", "noor"],
                    principals={
                        "primary": "lee",
                        "secondary": "noor",
                        "primary_approver": "manager-a",
                        "secondary_approver": "manager-b",
                    },
                    acceptance_policy="final-check-v1",
                    information_policy="scoped-v1",
                    booking_change_forms=True,
                    project_name="Studio open day",
                    budget_cents=100000,
                    guest_start="2027-04-12T13:00:00Z",
                    guest_end="2027-04-12T15:00:00Z",
                    schedule_revision=1,
                    requirement_revision=1,
                    closures=[],
                    programme_entry="room-time-v1",
                ),
                id="studio-day",
            )
            store.put(
                "channel",
                dict(name="Studio coordination", members=["lee", "noor"], owner="lee"),
                id="studio",
            )
    yield engine
    extensions.reset(token)
    engine.dispose()

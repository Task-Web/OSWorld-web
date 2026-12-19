"""Standalone HTTP entrypoint for the offboarding portal container."""

from __future__ import annotations

import os
from pathlib import Path
from threading import RLock

from werkzeug.serving import make_server

from offboarding_portal_web.http_ui import create_app


class StandaloneError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class _StandalonePreviewEngine:
    """Minimal synthetic read-only engine used only when running standalone."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.frozen = False
        self.lock = RLock()
        self.events: list[dict] = []
        self.uploads: dict[str, dict] = {
            "exit": {},
            "orgdrive": {},
            "personalvault": {},
            "educredit": {},
        }
        self.sessions: dict[str, bool] = {
            "exit": True,
            "orgdrive": True,
            "personalvault": True,
            "educredit": True,
        }
        self.origins: dict[str, str] = {
            "exit": "/",
            "orgdrive": "/#orgdrive",
            "personalvault": "/#personalvault",
            "educredit": "/#educredit",
            "vaultbank": "/#vaultbank",
            "formcraft": "/#formcraft",
            "mailhub": "/#mailhub",
            "teamchat": "/#teamchat",
        }
        self.realtime_records_notice = {"enabled": False}

    def require_browser_session(self, site: str) -> None:
        if not self.sessions.get(site, True):
            raise StandaloneError("Signed out", 401)

    def elapsed(self) -> float:
        return 0.0

    def education_identity(self, session: str | None) -> str | None:
        return None

    def view(self, site: str, account: str = "org", *, session: str | None = None) -> dict:
        if site == "exit":
            return {
                "keys": "pending",
                "laptop": "loaned",
                "library": "checked_out",
                "booking_date": "2028-11-29",
                "slots": {
                    "keys": ["09:30", "11:00", "14:30"],
                    "library": ["10:30", "14:00"],
                },
                "bookings": [],
                "fees": [{"id": "F01", "amount": 25.0, "status": "paid"}],
                "documents": [],
                "workstation": [],
                "sessions": {
                    "personalvault": False,
                    "personal_mail": False,
                    "org_mail": True,
                },
                "mixed_profile": False,
                "summary": "",
                "records_intake": {"receipts": [], "employee_copy": None},
                "preview": True,
                "seconds_remaining": None,
                "dispute_reference": None,
            }
        if site in {"orgdrive", "personalvault"}:
            return {
                "objects": [],
                "trash": [],
                "object_access": {},
                "directory": [],
                "shortcut": None,
                "preview": True,
            }
        if site == "educredit":
            return {
                "signed_in": False,
                "account_email": "",
                "application": None,
                "preview": True,
            }
        return {"site": site, "preview": True}

    def action(
        self,
        site: str,
        op: str,
        payload: dict,
        account: str = "org",
        *,
        session: str | None = None,
    ) -> dict:
        raise StandaloneError(
            "Standalone preview container is read-only; inject a scenario engine via http_ui.create_app",
            501,
        )


def build_standalone_app():
    site = os.environ.get("OFFBOARDING_SITE", "exit").strip() or "exit"
    asset_root = Path(os.environ.get("OFFBOARDING_ASSET_ROOT", "/app/assets"))
    ui_root = Path(os.environ.get("OFFBOARDING_UI_ROOT", "/app/ui"))
    scenario_epoch = float(os.environ.get("OFFBOARDING_EPOCH", "1857084900"))
    engine = _StandalonePreviewEngine(asset_root)
    profile = {
        "name": "Demo Staff Member",
        "given_name": "Demo",
        "initials": "DS",
        "employee_id": "NB-DEMO-001",
        "work_email": "demo@northbridge.example",
        "employment_end_date": "2028-11-30",
        "employment_end_time": "17:00",
        "loan_id": "NB-LAPTOP-001",
        "library_loan": "Campus Reference Guide",
        "calendar_day": "28",
        "calendar_month": "NOV",
        "calendar_time": "10:00–11:00",
        "calendar_summary": "Department handover review",
        "workstation_id": "NB-WS-DEMO",
        "display_date": "2028-11-28",
        "terms_updated": "2028-11-01",
    }
    return create_app(
        engine,
        site,
        ui_root,
        error_class=StandaloneError,
        asset_root=asset_root,
        scenario_epoch=scenario_epoch,
        profile=profile,
    )


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    app = build_standalone_app()
    server = make_server(host, port, app, threaded=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

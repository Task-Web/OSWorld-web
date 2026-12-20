"""Pure collection Auto Expiry helpers; callers own persistence and scheduling.

Pixieset's optional collection expiry hides a published collection at 23:59
in the account timezone. It does not delete its photographs or archive files.
Canonical input: gallery.auto_expiry_date (ISO calendar date or empty string),
state.gallery_settings.preferences.timezone (IANA name), legacy top-level
timezone as fallback, UTC when both are omitted.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ExpiryError(ValueError):
    status_code = 400


def validate_date(value: object) -> str:
    """Return an ISO date or empty string; never normalize invalid calendar input."""
    if not isinstance(value, str):
        raise ExpiryError("Auto expiry must be an ISO calendar date or an empty string")
    if value == "":
        return ""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ExpiryError("Auto expiry must use YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ExpiryError("Auto expiry date does not exist") from exc


def _now_utc(now: datetime) -> datetime:
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ExpiryError("The scheduler must provide an aware current time")
    return now.astimezone(timezone.utc)


def _deadline(gallery: dict, state: dict) -> datetime | None:
    value = validate_date(gallery.get("auto_expiry_date", ""))
    if not value:
        return None
    settings = state.get("gallery_settings") or {}
    if not isinstance(settings, dict):
        raise ExpiryError("Gallery settings must be an object")
    preferences = settings.get("preferences") or {}
    if not isinstance(preferences, dict):
        raise ExpiryError("Gallery preferences must be an object")
    name = preferences["timezone"] if "timezone" in preferences else settings.get("timezone", "UTC")
    if not isinstance(name, str) or not name.strip():
        raise ExpiryError("Gallery timezone must be an IANA timezone")
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise ExpiryError("Gallery timezone must be an IANA timezone") from exc
    return datetime.combine(date.fromisoformat(value), time(23, 59), zone).astimezone(timezone.utc)


def allows_publish(gallery: dict, state: dict, now: datetime) -> bool:
    """A past expiry must be removed/changed before publishing; bad inputs block."""
    current = _now_utc(now)
    try:
        deadline = _deadline(gallery, state)
    except ExpiryError:
        return False
    return deadline is None or current < deadline


def apply_due(state: dict, now: datetime) -> list[str]:
    """Hide due published collections in this state only; invalid settings do nothing.

    This mutates only status/expired_at on qualifying collection dictionaries.
    A caller must persist the returned changes. Hidden and draft collections,
    media, and other workspaces are not inspected or modified.
    """
    current = _now_utc(now)
    changed = []
    for gallery in state.get("galleries", []):
        if not isinstance(gallery, dict) or gallery.get("status") != "published":
            continue
        try:
            deadline = _deadline(gallery, state)
        except ExpiryError:
            continue
        if deadline is None or current < deadline:
            continue
        gallery["status"] = "hidden"
        gallery["expired_at"] = current.isoformat().replace("+00:00", "Z")
        changed.append(gallery.get("id"))
    return changed

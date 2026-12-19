"""Clinic inquiry parsing for task 2-028.

The booking site reads inquiries from the managed MailHub sent log.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping

CLINIC_ADDRESS = "availability@cedar-health.example"


class InquiryValidationError(ValueError):
    """A sent clinic inquiry is missing information needed by the portal."""


def _text_from_html(raw: str) -> str:
    class Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.parts: list[str] = []

        def handle_data(self, data: str) -> None:
            self.parts.append(data)

        def handle_starttag(self, tag: str, _attrs) -> None:
            if tag in {"p", "div", "br", "li"}:
                self.parts.append("\n")

    reader = Reader()
    reader.feed(raw)
    return html.unescape(" ".join(reader.parts))


def _addresses(value: Any) -> set[str]:
    values = value if isinstance(value, list) else [value]
    found: set[str] = set()
    for item in values:
        if isinstance(item, dict):
            item = item.get("email", "")
        if isinstance(item, str):
            found.update(
                match.lower()
                for match in re.findall(
                    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", item, re.I
                )
            )
    return found


def _normal(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _aliases(track: str) -> set[str]:
    prefix = track.split("-", 1)[0]
    result = {_normal(track)}
    generic = {
        "HepB": {"hepatitis b", "hepb", "heplisav b"},
        "HepA": {"hepatitis a", "hepa", "havrix"},
        "Varicella": {"varicella", "chickenpox"},
        "MenB": {"meningococcal b", "menb", "bexsero"},
        "MenACWY": {"meningococcal acwy", "menacwy"},
        "MMR": {"mmr", "measles mumps rubella"},
        "Tdap": {"tdap"},
        "COVID": {"covid", "covid 19"},
        "IPV": {"ipv", "polio booster"},
        "Influenza": {"influenza", "flu"},
    }.get(prefix, set())
    result.update(generic)
    if prefix == "Influenza":
        pieces = track.split("-")
        if len(pieces) >= 3:
            result.update(
                {f"influenza {pieces[1]} {pieces[2]}", f"flu {pieces[1]} {pieces[2]}"}
            )
    return {_normal(alias) for alias in result if alias}


def _mentioned_tracks(text: str, known_tracks: Iterable[str]) -> list[str]:
    normalized = f" {_normal(text)} "
    alias_owners: dict[str, set[str]] = {}
    for track in set(known_tracks):
        for alias in _aliases(track):
            alias_owners.setdefault(alias, set()).add(track)
    matched: set[str] = set()
    for alias, owners in alias_owners.items():
        if len(owners) == 1 and f" {alias} " in normalized:
            matched.update(owners)
    return sorted(matched)


def extract_clinic_inquiry(
    sent_mail: Mapping[str, Any],
    patient_id: str,
    known_tracks: Iterable[str],
    window_end: str,
) -> dict[str, Any] | None:
    """Parse an addressed sent email into the portal's clinic inquiry payload.

    Returns None when the email is not addressed to the clinic. For an email
    addressed to the clinic, a missing/ambiguous field raises a public reason
    that the caller can show in MailHub as a validation reply.
    """
    if CLINIC_ADDRESS not in _addresses(sent_mail.get("to")):
        return None
    if not isinstance(patient_id, str) or not patient_id:
        raise ValueError("patient_id is required")
    try:
        end = date.fromisoformat(window_end)
    except (TypeError, ValueError) as exc:
        raise ValueError("window_end must be an ISO date") from exc
    subject = str(sent_mail.get("subject") or "")
    body = _text_from_html(str(sent_mail.get("body") or ""))
    text = subject + "\n" + body
    if not re.search(
        rf"(?<![A-Za-z0-9-]){re.escape(patient_id)}(?![A-Za-z0-9-])", text, re.I
    ):
        raise InquiryValidationError(
            "Include the current patient's ID in the clinic email."
        )
    tracks = _mentioned_tracks(text, known_tracks)
    if not tracks:
        raise InquiryValidationError(
            "Name at least one vaccine service in the clinic email."
        )
    anchored = re.findall(
        r"(?:through|until|by|end\s+date|latest\s+date|before)\s*[:\-]?\s*(20\d{2}-\d{2}-\d{2})",
        text,
        re.I,
    )
    # A query horizon is distinct from dose-specific clinical deadlines.
    explicit = re.findall(
        r"(?:inquiry|search|query)\s+end\s+date\s*[:\-]?\s*(20\d{2}-\d{2}-\d{2})",
        text,
        re.I,
    )
    horizon = re.findall(r"(?:through|until)\s+(20\d{2}-\d{2}-\d{2})", text, re.I)
    dates = (
        explicit
        or horizon
        or anchored
        or re.findall(r"(?<!\d)(20\d{2}-\d{2}-\d{2})(?!\d)", text)
    )
    if len(set(dates)) != 1:
        raise InquiryValidationError(
            "Include one inquiry end date in YYYY-MM-DD format."
        )
    try:
        date_to = date.fromisoformat(dates[0])
    except ValueError as exc:
        raise InquiryValidationError(
            "The inquiry end date is not a valid calendar date."
        ) from exc
    if date_to > end:
        raise InquiryValidationError(
            "The inquiry end date is outside the current planning window."
        )
    return {"patient_id": patient_id, "tracks": tracks, "date_to": date_to.isoformat()}


def validation_message(message_id: str, reason: str, sim_clock: str) -> dict:
    """Idempotent clinic reply for an incomplete sent inquiry."""
    digest = hashlib.sha256(message_id.encode("utf-8")).hexdigest()[:16]
    return {
        "id": f"mail-clinic-inquiry-help-{digest}",
        "from": CLINIC_ADDRESS,
        "subject": "Information needed for your appointment inquiry",
        "body": reason
        + " Please include your patient ID, vaccine name, and an end date in YYYY-MM-DD format.",
        "sim_clock": sim_clock,
    }

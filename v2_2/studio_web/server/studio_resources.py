"""Pure, explicit studio resource aliases shared by business UI and grading.

Only declared staff/venue records and explicitly supplied trusted historical
observations build aliases. A new event cannot register a resource alias.
"""

from __future__ import annotations

import re
from collections.abc import Iterable


class ResourceError(ValueError):
    """A declared identifier is unknown, ambiguous or contradicts its location."""


def normalized(value: object) -> str:
    return (
        re.sub(r"\s+", " ", value.strip()).casefold() if isinstance(value, str) else ""
    )


class ResourceRegistry:
    def __init__(self):
        self.people = {}
        self.venues = {}
        self.person_ids = set()
        self.venue_ids = set()

    @staticmethod
    def _add(table, value, canonical):
        key = normalized(value)
        if key:
            table.setdefault(key, set()).add(canonical)

    def person_candidates(self, value: object) -> set[str]:
        return set(self.people.get(normalized(value), ()))

    def resolve_person(self, value: object) -> str | None:
        matches = self.person_candidates(value)
        if len(matches) > 1:
            raise ResourceError(
                "This staff name matches more than one person; use a full name."
            )
        return next(iter(matches)) if matches else None

    def _venue_matches(self, value):
        return set(self.venues.get(normalized(value), ()))

    def resolve_venue(self, venue_id: object, location: object = "") -> str | None:
        if venue_id is not None and not isinstance(venue_id, str):
            raise ResourceError("The selected venue identifier must be text.")
        explicit = normalized(venue_id)
        locations = self._venue_matches(location)
        if explicit:
            declared = self._venue_matches(venue_id)
            if not declared:
                raise ResourceError(
                    "The selected venue is not in the studio directory."
                )
            if len(declared) > 1:
                raise ResourceError("The selected venue name is ambiguous.")
            if locations and locations != declared:
                raise ResourceError(
                    "The selected venue and location name refer to different places."
                )
            return next(iter(declared))
        if len(locations) > 1:
            raise ResourceError(
                "The location name matches more than one venue; select a venue."
            )
        return next(iter(locations)) if locations else None

    def venue_candidates(self, event: dict) -> set[str]:
        # Conservatively detect conflicts even for a contradictory existing
        # record. Validation must still reject that record as a new booking.
        return self._venue_matches(event.get("venue_id")) | self._venue_matches(
            event.get("location")
        )

    def conflicts(self, first: dict, second: dict) -> tuple[bool, bool]:
        a, b = self.person_candidates(first.get("person_id")), self.person_candidates(
            second.get("person_id")
        )
        same_person = bool(a & b)
        if not a and not b:
            # Existing external staff may retain an old literal identifier.
            # Equal literals still conflict, but never become a valid new
            # directory-backed assignment by this fallback.
            raw = normalized(first.get("person_id"))
            same_person = bool(raw and raw == normalized(second.get("person_id")))
        return same_person, bool(
            self.venue_candidates(first) & self.venue_candidates(second)
        )


def build_registry(
    studio: dict,
    team_users: list[dict] | None = None,
    work_orders: Iterable[dict] = (),
    trusted_events: Iterable[dict] = (),
) -> ResourceRegistry:
    """Build an explicit registry without learning aliases from arbitrary events.

    Grading passes the immutable baseline and its trusted historical events.
    The backend uses its seeded staff_members/venues.aliases and leaves
    trusted_events empty; saves do not teach the directory new aliases.
    """
    registry = ResourceRegistry()
    directory = [
        row for row in studio.get("staff_members", []) if not row.get("deleted")
    ]
    users = list(team_users or [])
    orders = list(work_orders)
    expected_names = {}
    for order in orders:
        name = normalized(order.get("person_name"))
        canonical = order.get("person_id")
        if name and canonical:
            expected_names.setdefault(name, set()).add(canonical)
    for row in directory:
        canonical = row.get("id")
        if not canonical:
            continue
        registry.person_ids.add(canonical)
        for value in [
            canonical,
            row.get("user_id"),
            row.get("name"),
            row.get("display_name"),
            row.get("email"),
            *row.get("aliases", []),
        ]:
            registry._add(registry.people, value, canonical)
        if row.get("name"):
            registry._add(registry.people, row["name"].split()[0], canonical)
    for user in users:
        name = normalized(user.get("fullName"))
        bound = [
            row["id"] for row in directory if row.get("user_id") == user.get("userId")
        ]
        matching_users = [
            other for other in users if normalized(other.get("fullName")) == name
        ]
        if len(set(bound)) == 1:
            canonical = bound[0]
        elif len(matching_users) == 1 and len(expected_names.get(name, ())) == 1:
            canonical = next(iter(expected_names[name]))
        else:
            canonical = user.get("userId")
        if not canonical:
            continue
        registry.person_ids.add(canonical)
        for value in [
            canonical,
            user.get("userId"),
            user.get("fullName"),
            user.get("displayName"),
            user.get("email"),
        ]:
            registry._add(registry.people, value, canonical)
        if user.get("fullName"):
            registry._add(registry.people, user["fullName"].split()[0], canonical)
    for order in orders:
        canonical = order.get("person_id")
        if not canonical:
            continue
        registry.person_ids.add(canonical)
        for value in [canonical, order.get("person_name")]:
            registry._add(registry.people, value, canonical)
        if order.get("person_name"):
            registry._add(registry.people, order["person_name"].split()[0], canonical)
    for venue in studio.get("venues", []):
        canonical = venue.get("id")
        if not canonical or venue.get("deleted"):
            continue
        registry.venue_ids.add(canonical)
        for value in [
            canonical,
            venue.get("name"),
            venue.get("address"),
            *venue.get("aliases", []),
        ]:
            registry._add(registry.venues, value, canonical)
    for event in trusted_events:
        declared = registry._venue_matches(event.get("venue_id"))
        if len(declared) == 1:
            registry._add(registry.venues, event.get("location"), next(iter(declared)))
    return registry

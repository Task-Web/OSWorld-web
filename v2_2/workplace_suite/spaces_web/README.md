# Spaces

Room bookings, scoped access and unanimously confirmed reservation changes.

This is the existing campus workplace implementation extracted for its first
consumer, task 2-001. It is not a copy of another application's directory in this
repository. It retains its existing UI and business record contracts.

Routes: /spaces and /coordination. Implementation: information.py, booking_changes.py and coordination.py; frontend files live in `web/`.

The applications compose through `workplace_core` in one deployment. That core
owns the authenticated HTTP gateway, PostgreSQL store, common business primitives,
notifications and shared page shell. This directory owns this application's
features and frontend. There is no requirement for a separate container per app.

See `../workplace_core/README.md` for build, initialization, authorization and tests.
Task-specific people, materials, NPC policies, milestone transitions and scoring
are supplied by the task and are not included here. Existing product-reference
acceptance is retained; this extraction does not claim new UI reference research.

# Visitors

Employee visitor records, named access routes and invitation-capability guest registration.

This is the existing campus workplace implementation extracted for its first
consumer, task 2-001. It is not a copy of another application's directory in this
repository. It retains its existing UI and business record contracts.

Routes: /visitors and the separate /register/{token} guest listener. Implementation: visitors.py, visitor_access.py and guest.py; frontend files live in `web/`.

The applications compose through `workplace_core` in one deployment. That core
owns the authenticated HTTP gateway, PostgreSQL store, common business primitives,
notifications and shared page shell. This directory owns this application's
features and frontend. There is no requirement for a separate container per app.

See `../workplace_core/README.md` for build, initialization, authorization and tests.
Task-specific people, materials, NPC policies, milestone transitions and scoring
are supplied by the task and are not included here. Existing product-reference
acceptance is retained; this extraction does not claim new UI reference research.

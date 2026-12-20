# Wayfinder

Public-transport and walking trip planner (`maps.rental.test`).

This is the existing trip-planning application extracted for its first consumer,
task 2-020. It provides stop/address autocomplete, leave-now / leave-at /
arrive-by date-time selection, transit vs walking mode switching, origin/destination
reversal and expandable leg-by-leg route details over a run's dated timetable
network. Implementation: `planner.py` and `store.py`; frontend files live in `web/`.

The applications compose through `rental_web_core` in one per-attempt deployment.
See `../rental_web_core/README.md` for build, database initialization and offline
tests. Task-specific addresses, timetables and scenario requirements are supplied
by the caller and are not distributed here.

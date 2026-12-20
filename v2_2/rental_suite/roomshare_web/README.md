# Roomshare

Public flatmate and share-accommodation listing directory (`rooms.rental.test`).

This is the existing Roomshare application extracted for its first consumer,
task 2-020. It provides listing search, rent/availability/property-type/ID-verified
filters, sorting, gallery browsing, listing details and the unauthenticated contact
gate. Frontend files live in `web/` (`index.html`, `app.js`, `style.css`); listing
projection lives in `listings.py`.

The applications compose through `rental_web_core` in one per-attempt deployment.
See `../rental_web_core/README.md` for build, database initialization and offline
tests. Task-specific listings, generated property photographs, advertiser personas
and scoring remain in the task and are not distributed here.

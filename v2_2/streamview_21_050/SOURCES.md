# Sources and licensing

Task-Web/streamview_web at 62c879ea14b5d3950c91d232eca4041b3b0cde98,
from Task-Web/OSWorld-web at 60c89fe6a8ed934668619d8d26132848239eb8ee.
React/Vite UI, SVGs and FastAPI service retained from that snapshot.
No separate redistribution grant was found in the site root. Internal
validation only pending clearance. Dependency versions are in the two locks.

Build from this directory on linux/amd64. Serve one worker on port 8000.
The gateway must restrict state and diagnostics to the operator. Initialize
a fresh cookie via GET and PUT /api/state. Media comes from a read-only
/media mount. State remains in process and must be retrieved before shutdown.
Studio uses the same origin. Public embeds, sharing and remote help destinations
are unavailable offline. Channel link labels and copied display text remain.

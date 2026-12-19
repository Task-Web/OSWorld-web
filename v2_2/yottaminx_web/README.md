# Yottaminx Studio desktop

One container hosts one puzzle and renders its existing UI in Chromium. The creator sees a PNG-backed desktop at the player origin, with pointer, keyboard, wheel and touch forwarding. Reloading the viewer attaches to the same live page.

Stage the main task's `runtime/core.py`, `runtime/server.py` and `runtime/public/` under `runtime/` in the Docker build context. Build from this directory. Mount a dedicated writable volume at `/var/lib/yottaminx` for each episode and at least 256 MiB of shared memory for Chromium. The task retains the game engine, rules and independent replay scorer.

Publish **8000** to the task VM. Publish **8001 only to the trusted controller** (loopback on the companion host). Keep the container on an isolated network. The private puzzle origin binds to container loopback on an ephemeral port. The player port serves only the viewer, images and input connection.

The controller uses GET /health, POST /start with JSON fields `episode`, `initial` and `disturbances`, POST /stop and GET /evidence. Stopping atomically writes the native session snapshot, including partial progress, to the episode volume. After a process restart the service restores the current game journal and initial clock, or serves the previously frozen snapshot without reopening the board. A missing live journal prevents startup. The player readiness endpoint at GET /ready returns 200 only for a loaded desktop. Remove the volume after the evidence has been collected. An episode volume cannot be reused to initialize a different puzzle.

Run `python -m pytest tests/test_desktop.py` with playwright 1.55.0, aiohttp 3.12.15 and Chromium installed. Set `YOTTAMINX_RUNTIME` to the main task runtime if testing before staging; `CHROME_EXECUTABLE` can select an installed Chrome. The test uses two browser contexts and both HTTP listeners.

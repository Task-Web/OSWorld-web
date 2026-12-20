# Canvas Studio

A self-hosted, single-operator brush painting workspace with multiple canvases,
reference previews, and explicit submission. Canvas Studio runs independently
using Python 3.10+ and Pillow.

```bash
python server.py --config /session/config.json --inputs /session/inputs \
  --workspace /session/workspace
```

Pass `--listen 0.0.0.0` to serve a private deployment. The operator's JSON config
has a `projects` list. Each project provides `id`, `title`, `width`, `height`,
optional `seed` PNG filename, and optional `references` (objects with `file` and
`label`, in display order). The top-level `references` map associates public
reference names with PNGs in the inputs directory. Each operator session needs an
independent workspace.

The browser sends brush coordinates and colors. The server applies them to its
own canvas and keeps the stroke history in SQLite. Brush updates are queued
in order while the operator continues painting. Selecting undo, submitting,
or switching canvases waits for the current queue. The operator obtains final
PNG evidence from `workspace/published/`, where each canvas is saved atomically
on submission. The public web service serves the editable canvas and reference
images. Its write endpoints accept brush strokes, undo, and current-canvas
submission.

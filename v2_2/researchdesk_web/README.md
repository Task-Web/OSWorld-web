# ResearchDesk

ResearchDesk is a static, offline frontend for staged review and evidence collection. The workspace API supplies the review stages, required files, published evidence, and signed receipts. External and Internal can use the same frontend.

The existing authenticated service mounts the contents of `public/` at `/desk/`. To build a task website bundle, copy the contents of `public/` into its `researchdesk/` directory and leave the companion's other website directories in place. There is no frontend dependency install or build step.

The optional Nginx image serves the same files. A same-origin gateway routes `/desk/api/`, `/api/files/` and TeamChat to the task service. The service owns authorization, checkpoint transitions, and immutable receipts.

Run `npm test` to check workflow state, file matching, receipt recovery, and retry behavior.

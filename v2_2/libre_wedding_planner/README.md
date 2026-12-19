# LibreWeddingPlanner frontend

The Hong Kong edition uses the upstream standalone Next.js application and its existing API. It displays expense amounts and chart labels in Hong Kong dollars and wraps settings cards to fit the available space. The currency change applies to display only. This image is suitable for a planner whose records are denominated in HKD.

The Dockerfile extends the exact private mirror used by the original deployment. Its layout and currency assets are compiled into that release. When updating the upstream digest, recheck the formatter, charts, settings component and the stylesheet before publishing a new image.

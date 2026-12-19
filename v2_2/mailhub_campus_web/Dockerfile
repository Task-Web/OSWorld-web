# Standalone Campus MailHub (teacher frontend + backend + teacher extension).
# Built on locked L0 node-base (frontend build) and moodle-base (runtime).
ARG NODE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f
ARG MOODLE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/moodle-base@sha256:6c94eb9ddd50a1257eb8d485af5b85e82ca55809cc9f0bd5c14efb8e3c77d5b9

FROM ${NODE_BASE_IMAGE} AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
ENV VITE_API_BASE=/api \
    VITE_COMPANION_MODE=1 \
    VITE_TEACHER_MODE=1
RUN npm run build

FROM ${MOODLE_BASE_IMAGE}
WORKDIR /opt/osworld-dev-web

COPY --chown=teacher:1000 __init__.py server.py /opt/osworld-dev-web/mailhub_campus_web/
COPY --chown=teacher:1000 backend /opt/osworld-dev-web/mailhub_campus_web/backend
COPY --chown=teacher:1000 teacher /opt/osworld-dev-web/mailhub_campus_web/teacher
COPY --from=frontend --chown=teacher:1000 /src/dist /opt/frontends/mailhub

ENV TEACHER_MAILHUB_FRONTEND=/opt/frontends/mailhub \
    FILES_DIR=/tmp/mailhub-files \
    PORT=18429

USER teacher
EXPOSE 18429

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
    CMD ["/opt/teacher-venv/bin/python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '18429') + '/_osworld/healthz', timeout=2)"]

CMD ["/opt/teacher-venv/bin/python", "-I", "-B", "/opt/osworld-dev-web/mailhub_campus_web/server.py"]

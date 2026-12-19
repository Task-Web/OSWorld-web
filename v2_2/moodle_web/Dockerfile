# Standalone Moodle 4.5.15 native runtime built on locked L0 moodle-base.
ARG MOODLE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/moodle-base@sha256:6c94eb9ddd50a1257eb8d485af5b85e82ca55809cc9f0bd5c14efb8e3c77d5b9
FROM ${MOODLE_BASE_IMAGE}

WORKDIR /opt/osworld-dev-web
COPY --chown=teacher:1000 . /opt/osworld-dev-web/moodle_web

ENV PORT=18428

USER teacher
EXPOSE 18428

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
    CMD ["/opt/teacher-venv/bin/python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '18428') + '/_osworld/healthz', timeout=2)"]

ENTRYPOINT ["/opt/teacher-venv/bin/python", "-I", "-B", "/opt/osworld-dev-web/moodle_web/__main__.py"]
CMD ["serve"]

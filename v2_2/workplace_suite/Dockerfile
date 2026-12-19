ARG WORKPLACE_PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/workplace-python-base@sha256:0d20c56c2ebe2802e7a832c39781a2f10d7a5500912e9c48542774dd05dd44c5
FROM ${WORKPLACE_PYTHON_BASE_IMAGE}

WORKDIR /app
COPY --chown=app:app workplace_core /app/workplace_core
COPY --chown=app:app outmail_web /app/outmail_web
COPY --chown=app:app teams_workplace_web /app/teams_workplace_web
COPY --chown=app:app onedrive_web /app/onedrive_web
COPY --chown=app:app spaces_web /app/spaces_web
COPY --chown=app:app visitors_web /app/visitors_web
COPY --chown=app:app expense_management_web /app/expense_management_web
COPY --chown=app:app activity_console_web /app/activity_console_web

ENV PYTHONPATH=/app

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/_osworld/healthz', timeout=2)"]

CMD ["uvicorn", "workplace_core.launch:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

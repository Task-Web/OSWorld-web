ARG PLAYWRIGHT_BASE_IMAGE=ghcr.io/task-web/osworld-web/playwright-base@sha256:f884c6b44b07a610b655597edea6aa08725036a0ee8ece6f74fe2d096092fe9e
FROM ${PLAYWRIGHT_BASE_IMAGE}

WORKDIR /app
RUN install -d -o pwuser -g pwuser /app /app/runtime /var/lib/yottaminx
COPY --chown=pwuser:pwuser server.py index.html ./

ENV PYTHONUNBUFFERED=1

USER pwuser
EXPOSE 8000 8001

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/_osworld/healthz', timeout=2)"]

CMD ["python", "server.py"]

ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

WORKDIR /app
COPY server.py presentation.py server_contract.py index.html app.js style.css /site/
COPY fonts/ /site/fonts/

USER 1000:1000
EXPOSE 8000

HEALTHCHECK --interval=2s --timeout=4s --retries=30 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/_osworld/healthz', timeout=3).close()"]

ENTRYPOINT ["python", "-B", "-m", "runtime.board_service"]
CMD ["--site", "/site", "--input", "/inputs", "--state", "/state", "--origin", "https://fixtures.osworld.test:8081"]

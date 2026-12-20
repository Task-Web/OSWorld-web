ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libreoffice-calc \
    && rm -rf /var/lib/apt/lists/*

RUN uv pip install --system --no-cache \
    fastapi==0.115.12 \
    uvicorn==0.34.2 \
    httpx==0.28.1 \
    openpyxl==3.1.5

RUN groupadd --gid 1001 app \
    && useradd --uid 1001 --gid 1001 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /data

WORKDIR /app

COPY --chown=app:app standby_server.py /app/standby_server.py

ENV PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    HOME=/tmp

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["python", "/app/standby_server.py"]

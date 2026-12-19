ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app \
    && uv pip install --system --no-cache Pillow==11.0.0

WORKDIR /app
COPY --chown=app:app server.py index.html app.js app.css ./

ENV PYTHONUNBUFFERED=1 \
    PORT=18888 \
    HOME=/tmp

USER app
EXPOSE 18888

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '18888') + '/_osworld/healthz', timeout=2)"]

ENTRYPOINT ["python", "server.py", "--listen", "0.0.0.0"]

ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

WORKDIR /app
COPY __init__.py engine.py packet.py correspondence.py server.py index.html ./meridian_web/

ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    HOME=/tmp

USER 65534:65534
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["python", "-m", "meridian_web.server"]

ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app

WORKDIR /app

COPY requirements.txt /tmp/requirements.txt
RUN uv pip install --system --no-cache --require-hashes -r /tmp/requirements.txt
COPY sites /opt/sites
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER app
EXPOSE 18888
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:18212/_osworld/healthz',timeout=2)"]

ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /data/reviewsphere

WORKDIR /app

COPY requirements.lock /tmp/requirements.lock
RUN uv pip install --system --no-cache --require-hashes -r /tmp/requirements.lock \
    && rm -f /tmp/requirements.lock

COPY --chown=app:app . /app/reviewsphere_web

ENV PYTHONUNBUFFERED=1 \
    REVIEWSPHERE_DATA=/data/reviewsphere \
    HOME=/tmp

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["uvicorn", "reviewsphere_web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

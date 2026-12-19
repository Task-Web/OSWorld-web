ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE} AS catalogue-media
ARG STORMBARN_MEDIA_BASE_URL
WORKDIR /build
COPY __init__.py media.py ./stormbarn_web/
COPY data ./stormbarn_web/data
RUN mkdir -p ./stormbarn_web/static/products \
    && if [ -n "$STORMBARN_MEDIA_BASE_URL" ]; then python -m stormbarn_web.media; fi

FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /media

WORKDIR /app

COPY --chown=app:app __init__.py __main__.py catalogue.py illustrations.py media.py records.py seasonal.py server.py ./stormbarn_web/
COPY --chown=app:app data ./stormbarn_web/data
COPY --chown=app:app static ./stormbarn_web/static
COPY --chown=app:app --from=catalogue-media /build/stormbarn_web/static/products ./stormbarn_web/static/products

ENV PYTHONUNBUFFERED=1 \
    BIND=0.0.0.0 \
    PORT=8000 \
    HOME=/tmp

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["python", "-m", "stormbarn_web"]

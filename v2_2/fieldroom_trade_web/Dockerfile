ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /app/fieldroom_trade_web

WORKDIR /app
COPY --chown=app:app __init__.py channels.py demo.py domain.py incidents.py market.py personas.py platforms.py product_art.py sessions.py store.py ./fieldroom_trade_web/
COPY --chown=app:app platform_ui ./fieldroom_trade_web/platform_ui

ENV PYTHONUNBUFFERED=1 \
    PORT=8870 \
    HOME=/tmp

USER app
EXPOSE 8870 8871 8872 8873 8874

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8870') + '/_osworld/healthz', timeout=2)"]

CMD ["python", "-m", "fieldroom_trade_web.platforms", "--preview", "--public-bind", "0.0.0.0"]

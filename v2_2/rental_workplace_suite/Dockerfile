ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app

WORKDIR /app

COPY rental_web_core/requirements.txt /app/requirements.txt
RUN uv pip install --system --no-cache -r /app/requirements.txt

COPY --chown=app:app rental_web_core /app/rental_web_core
COPY --chown=app:app roomshare_web /app/roomshare_web
COPY --chown=app:app wayfinder_web /app/wayfinder_web
COPY --chown=app:app resident_portal_web /app/resident_portal_web
COPY --chown=app:app everyday_bank_web /app/everyday_bank_web

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HOME=/tmp

COPY --chown=app:app server /app/server
COPY --chown=app:app web /app/rental_web_core/web
RUN ln -s /app/rental_web_core/web /app/web
USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]

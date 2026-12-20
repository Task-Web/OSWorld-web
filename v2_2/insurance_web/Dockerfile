ARG NODE_BASE_IMAGE=ghcr.io/task-web/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f
ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3

FROM ${NODE_BASE_IMAGE} AS pdfjs
WORKDIR /pdfjs
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --omit=optional --no-audit --no-fund

FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /data

WORKDIR /app

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

COPY --chown=app:app __init__.py consent.py engine.py incoming.py investigation.py language.py mail_exchange.py persona_generation.py persona_provider.py persona_service.py personas.py record_content.py server.py pdfjs-assets.json ./insurance_web/
COPY --chown=app:app static ./insurance_web/static
COPY --from=pdfjs --chown=app:app /pdfjs/node_modules/pdfjs-dist/legacy/build/pdf.min.mjs /pdfjs/node_modules/pdfjs-dist/legacy/build/pdf.worker.min.mjs ./insurance_web/node_modules/pdfjs-dist/legacy/build/
COPY --from=pdfjs --chown=app:app /pdfjs/node_modules/pdfjs-dist/standard_fonts/ ./insurance_web/node_modules/pdfjs-dist/standard_fonts/
COPY --from=pdfjs --chown=app:app /pdfjs/node_modules/pdfjs-dist/LICENSE ./insurance_web/node_modules/pdfjs-dist/LICENSE

ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    BIND=0.0.0.0 \
    HOME=/tmp \
    INSURANCE_PUBLIC_ORIGIN=http://127.0.0.1:8000 \
    INSURANCE_DATA_ROOT=/data \
    OSWORLD_DEV_WEB_COMMIT=v1

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["python", "-m", "insurance_web.server"]

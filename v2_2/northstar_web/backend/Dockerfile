ARG PYTHON_BASE_IMAGE=ghcr.io/task-web/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
FROM ${PYTHON_BASE_IMAGE}

# Match task_2_008 data/northstar dir ownership (1001:1001)
RUN groupadd --gid 1001 app \
    && useradd --uid 1001 --gid 1001 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app /app/state /data

WORKDIR /app

COPY requirements.txt ./
RUN uv pip install --system --no-cache -r requirements.txt

COPY --chown=app:app northstar ./northstar

ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    HOME=/tmp

USER app
EXPOSE 8000

HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]

CMD ["uvicorn", "northstar.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

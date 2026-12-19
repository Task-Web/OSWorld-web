ARG PYTHON_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/python-base@sha256:c8fc6b65eb170c4119fece0357eec4c74883b8f0a7039eb93f1f2e12850733e3
ARG NODE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f

FROM ${NODE_BASE_IMAGE} AS client
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm test -- --run && VITE_API_BASE=/api npm run build

FROM ${PYTHON_BASE_IMAGE}

RUN useradd --uid 1000 --create-home --shell /bin/bash app \
    && install -d -o app -g app /app

WORKDIR /app

COPY requirements.txt /tmp/requirements.txt
RUN uv pip install --system --no-cache -r /tmp/requirements.txt
COPY sites /opt/sites
COPY --from=client /app/dist/ /opt/sites/teamchat/frontend/
# The non-root service must be able to traverse files staged under umask 077.
RUN chmod -R u=rwX,go=rX /opt/sites
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER app
EXPOSE 18896
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:18896/_osworld/healthz',timeout=2)"]

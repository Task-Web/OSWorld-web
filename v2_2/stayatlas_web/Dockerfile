# Two-stage standalone Next.js build from locked node-base L0.
ARG NODE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f

FROM ${NODE_BASE_IMAGE} AS builder

RUN install -d -o node -g node /app /tmp/standalone-out
USER node
WORKDIR /app

COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --no-audit --no-fund --cache /tmp/npm && rm -rf /tmp/npm /home/node/.npm

COPY --chown=node:node . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN set -eux; \
    node_modules/.bin/next build --no-lint; \
    rm -rf /tmp/standalone-out; \
    if [ -f .next/standalone/server.js ]; then \
      mv .next/standalone /tmp/standalone-out; \
    else \
      echo "Standalone server.js not found" >&2; find .next/standalone -maxdepth 4 >&2; exit 1; \
    fi; \
    mkdir -p /tmp/standalone-out/public /tmp/standalone-out/.next /tmp/standalone-out/uploads; \
    if [ -d public ]; then cp -a public/. /tmp/standalone-out/public/; fi; \
    cp -a .next/static /tmp/standalone-out/.next/static; \
    rm -rf .next/cache

FROM ${NODE_BASE_IMAGE} AS runtime

RUN install -d -o node -g node /app /app/uploads /data/market
USER node
WORKDIR /app

COPY --from=builder --chown=node:node /tmp/standalone-out ./

ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_TELEMETRY_DISABLED=1

EXPOSE 3000

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/_osworld/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]

CMD ["node", "server.js"]

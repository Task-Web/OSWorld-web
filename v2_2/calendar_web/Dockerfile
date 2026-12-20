ARG NODE_BASE_IMAGE=ghcr.io/task-web/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f

FROM ${NODE_BASE_IMAGE} AS builder
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM ${NODE_BASE_IMAGE} AS runtime
WORKDIR /app

# Match upstream & task_2_008 data dir ownership (1001:1001)
RUN groupadd --gid 1001 nodejs \
    && useradd --uid 1001 --gid 1001 --create-home --shell /bin/bash nextjs \
    && install -d -o nextjs -g nodejs /app /app/.next /app/uploads /data

COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs

ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_TELEMETRY_DISABLED=1

EXPOSE 3000

HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/_osworld/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]

CMD ["node", "server.js"]

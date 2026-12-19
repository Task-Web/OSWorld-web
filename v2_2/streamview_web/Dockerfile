ARG NODE_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/node-base@sha256:766daa9a7f3d20cf1c0c2d91ee81ed47d4798ca0d33f5c9f6f9c7831a06f531f
ARG NGINX_BASE_IMAGE=ghcr.io/xlang-ai/osworld-web/nginx-base@sha256:abffa868deebaf564902926ffed06a6ab18b66e63a42c681901dc5389dcf63e1

FROM ${NODE_BASE_IMAGE} AS build
WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./

ARG VITE_API_BASE=/api
ENV VITE_API_BASE=$VITE_API_BASE

RUN npm run build

FROM ${NGINX_BASE_IMAGE}
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html/platforms/streamview
COPY product-common/ /usr/share/nginx/html/product-common/

EXPOSE 80
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:80/_osworld/healthz"]

CMD ["nginx", "-g", "daemon off;"]

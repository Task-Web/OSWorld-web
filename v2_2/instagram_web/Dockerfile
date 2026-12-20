ARG NGINX_BASE_IMAGE=ghcr.io/task-web/osworld-web/nginx-base@sha256:abffa868deebaf564902926ffed06a6ab18b66e63a42c681901dc5389dcf63e1

FROM ${NGINX_BASE_IMAGE}
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY frontend/ /usr/share/nginx/html/platforms/instagram/
COPY product-common/ /usr/share/nginx/html/product-common/

EXPOSE 80
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:80/_osworld/healthz"]

CMD ["nginx", "-g", "daemon off;"]

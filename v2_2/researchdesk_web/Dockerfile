FROM ghcr.io/xlang-ai/osworld-web/nginx-base@sha256:abffa868deebaf564902926ffed06a6ab18b66e63a42c681901dc5389dcf63e1

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY public/ /usr/share/nginx/html/desk/

EXPOSE 80
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1/_osworld/healthz"]

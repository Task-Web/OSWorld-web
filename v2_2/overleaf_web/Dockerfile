# Offline Overleaf CE 6.3.2 + full TeX Live 2026 image built on local TeX base.
ARG OVERLEAF_TEX_BASE_IMAGE=osworld-web-local/overleaf-tex-base:dev
FROM ${OVERLEAF_TEX_BASE_IMAGE}

COPY nginx-healthz.conf /etc/nginx/vhost-extras/overleaf/osworld-healthz.conf

COPY mainbasic.tex /overleaf/services/web/app/templates/project_files/mainbasic.tex

EXPOSE 80
HEALTHCHECK --interval=5s --timeout=3s --start-period=30s --retries=12 \
    CMD ["curl", "-fsS", "--noproxy", "*", "--max-time", "2", "-o", "/dev/null", "http://127.0.0.1:80/_osworld/healthz"]

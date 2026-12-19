FROM ghcr.io/xlang-ai/osworld-web/playwright-base@sha256:f884c6b44b07a610b655597edea6aa08725036a0ee8ece6f74fe2d096092fe9e
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openjdk-17-jdk-headless && rm -rf /var/lib/apt/lists/*
RUN uv pip install --system --no-cache --break-system-packages \
    numpy==1.26.4 scipy==1.16.1 shapely==2.1.1 pymupdf==1.26.4 requests==2.31.0 \
    beautifulsoup4==4.13.5 openpyxl==3.1.5 pillow==11.0.0 psutil==5.9.8
RUN install -d -o ubuntu -g ubuntu /app /data
WORKDIR /app
COPY --chown=ubuntu:ubuntu standby_server.py /app/standby_server.py
ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8000 HOME=/tmp PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
USER ubuntu
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=12 \
    CMD ["python3", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/_osworld/healthz', timeout=2)"]
CMD ["python3", "/app/standby_server.py"]

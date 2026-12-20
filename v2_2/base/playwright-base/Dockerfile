# L0 read-only base image for Playwright-backed sites and offline browser probes.
# Pre-bakes Playwright 1.55.0 + Chromium/Firefox/WebKit + aiohttp 3.12.15 + uv
# so sites like yottaminx_web build with <1 MiB delta.
FROM mcr.microsoft.com/playwright/python:v1.55.0-noble@sha256:640d578aae63cfb632461d1b0aecb01414e4e020864ac3dd45a868dc0eff3078
COPY --from=ghcr.io/astral-sh/uv:0.12.1@sha256:cf4eedcaa81655197f625739489effcbe71b61ceb1506f332c3facae5deceded /uv /uvx /usr/local/bin/

ENV PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY requirements.lock /tmp/requirements.lock
RUN uv pip install --system --no-cache -r /tmp/requirements.lock \
    && rm -f /tmp/requirements.lock

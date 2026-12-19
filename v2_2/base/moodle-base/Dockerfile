# L0 read-only heavy base image for Moodle + task_2_086 teacher suite.
# Pre-bakes Ubuntu 24.04 system runtime (PHP 8.3, PostgreSQL 16, LibreOffice,
# OpenJDK 17, Ghostscript, Poppler, FFmpeg, GCC) and /opt/teacher-venv so upper
# task business layers stay tiny (< 50 MiB) and 100% offline.
ARG UBUNTU_IMAGE=docker.io/library/ubuntu:24.04@sha256:78d4744ead1f5b19b04d0df558ab182a5300903900755e515b2ca4d10eb2044d
FROM ${UBUNTU_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive
RUN . /etc/os-release && test "$ID" = ubuntu && test "$VERSION_ID" = 24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates python3.12 python3.12-venv \
    php8.3-cli php8.3-pgsql php8.3-curl php8.3-gd php8.3-intl php8.3-mbstring \
    php8.3-xml php8.3-zip php8.3-soap \
    postgresql-16 postgresql-client-16 ghostscript poppler-utils libreoffice-impress \
    openjdk-17-jdk-headless ffmpeg gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

RUN printf "max_input_vars=5000\n" > /etc/php/8.3/cli/conf.d/99-teacher-moodle.ini

RUN if getent passwd 1000 >/dev/null; then \
      old_name="$(getent passwd 1000 | cut -d: -f1)"; \
      if [ "$old_name" != teacher ]; then usermod -l teacher "$old_name"; fi; \
    else useradd --uid 1000 --create-home --shell /bin/bash teacher; fi

RUN python3.12 -m venv /opt/teacher-venv
ENV PATH=/opt/teacher-venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    PYTHONUNBUFFERED=1

COPY requirements.txt /opt/teacher-venv/requirements.txt
RUN pip install --no-cache-dir -r /opt/teacher-venv/requirements.txt \
    && pip freeze > /opt/teacher-venv/requirements.frozen.txt \
    && chmod -R a+rX /opt/teacher-venv

RUN install -d -o teacher -g 1000 /opt/osworld-dev-web /opt/frontends
WORKDIR /opt/osworld-dev-web
USER teacher

FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /srv

# xvfb: виртуальный дисплей, т.к. парсер запускает браузер с headless=False
# curl: чтобы скачать supercronic
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates xvfb \
    && rm -rf /var/lib/apt/lists/*

# supercronic: лёгкий cron для контейнеров (пишет логи в stdout, не требует root)
# Для ARM (Mac M1, Raspberry Pi) замени amd64 на arm64.
ARG SUPERCRONIC_VERSION=v0.2.33
RUN curl -fsSL -o /usr/local/bin/supercronic \
      "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-amd64" \
    && chmod +x /usr/local/bin/supercronic

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Chromium + системные библиотеки, которые он требует (без этого в Linux-контейнере браузер не стартует)
RUN patchright install --with-deps chromium \
    && chmod -R a+rX /ms-playwright

COPY app ./app

RUN useradd --system --create-home app \
    && mkdir -p /srv/logs \
    && chown -R app /srv
USER app
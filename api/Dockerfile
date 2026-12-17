# syntax=docker/dockerfile:1.7
# The API, and (target "reports") the monthly email report job.
#
#   docker build -t finances-api api/
#   docker build --target reports -t finances-reports api/
#
# Base images are pinned by digest (multi-arch index), so a rebuild gets the
# same bytes on a PC (amd64) and a Pi (arm64). Bump deliberately.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# ---- dependencies: installed from a hash-locked file, nothing else ----
FROM ${PYTHON_IMAGE} AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.lock /tmp/
RUN pip install --require-hashes --prefix=/install -r /tmp/requirements.lock

# The test packages (CI only: the "test" target).
FROM deps AS deps-test
COPY requirements-dev.lock /tmp/
RUN pip install --require-hashes --prefix=/install-test -r /tmp/requirements-dev.lock

FROM ${PYTHON_IMAGE} AS deps-reports
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements-reports.lock /tmp/
RUN pip install --require-hashes --prefix=/install -r /tmp/requirements-reports.lock

# ---- the Postgres 17 client (pg_dump, pg_restore) for backups ----
FROM ${PYTHON_IMAGE} AS base
# Security fixes released after the pinned base image: Debian packages. No
# pip: the packages come from the deps stage, and pip (with the spare copy in
# ensurepip) only brought old bundled libraries that scanners flag.
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y -q pip && rm -rf /usr/local/lib/python3*/ensurepip
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gnupg; \
    . /etc/os-release; \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg; \
    echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends postgresql-client-17; \
    apt-get purge -y curl gnupg; apt-get autoremove -y; \
    rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
RUN groupadd --gid 65532 finances && useradd --uid 65532 --gid 65532 --no-create-home --shell /usr/sbin/nologin finances

# ---- the monthly report: Playwright and headless Chromium ----
FROM base AS reports
COPY --from=deps-reports /install /usr/local
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*
# The charts' only script, the same ECharts version the web app uses.
ADD --chmod=644 --checksum=sha256:bf4a223524e40b77c304bec67e1222cf551f14880cf42c69dc046558e11c07b1 \
    https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js /app/vendor/echarts.min.js
RUN chmod 755 /app/vendor
COPY . .
USER 65532
# Last, so that a new version reuses every layer above.
ARG VERSION=dev
ENV APP_VERSION=${VERSION}
CMD ["python", "report_job.py"]

# ---- the API (default target) ----
FROM base AS api
COPY --from=deps /install /usr/local
COPY . .
# Runs as an unprivileged user with a read-only root filesystem; /tmp, the
# imports folder and the backup folder are volumes in Kubernetes.
USER 65532
EXPOSE 8000
# Last, so that a new version reuses every layer above.
ARG VERSION=dev
ENV APP_VERSION=${VERSION}
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1
# No --proxy-headers: the client address comes from exactly FORWARDED_HOPS
# trusted proxies (security/sessions.py), not whatever a client sends.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]

# ---- CI only: the API with its test packages (the image has no pip) ----
FROM api AS test
COPY --from=deps-test /install-test /usr/local

# Default target: the API.
FROM api

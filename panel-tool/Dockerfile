# Pin the Python patch release and the Debian release so a base-image retag can't
# silently move us; Dependabot bumps the patch, the weekly rebuild re-pulls it for OS fixes.
FROM python:3.11.18-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# psycopg2 needs libpq at runtime; build deps not needed because we use the binary wheel.
# No curl: it was only used by the healthcheck and dragged in libcurl +
# libbrotli1 (CVE-2026-111497). The healthcheck below uses Python instead.
# `upgrade` picks up Debian security fixes newer than the base image tag.
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends tini libpq5 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# uv.lock is the pinned lockfile (generated from pyproject.toml), so a rebuild never pulls new
# library versions (an unpinned rebuild once pulled SQLAlchemy 2.1 and crash-looped).
# --frozen: install exactly the lockfile, nothing resolved at build time; pip check fails the
# build if the installed set is ever inconsistent.
# uv is bind-mounted from its pinned image for this step only, so it never lands in the image.
# Packages go into the system interpreter (/usr/local), where pip put them before;
# --inexact leaves the base image's own packages alone.
# After the check, the base image's pip, setuptools and wheel are removed: nothing uses them at
# runtime, and pip vendors setuptools 70.3.0, which scanners flag and no pip release has
# replaced yet (the old setuptools also vendors wheel and jaraco.context).
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af,source=/uv,target=/bin/uv \
    --mount=type=bind,source=pyproject.toml,target=/app/pyproject.toml \
    --mount=type=bind,source=uv.lock,target=/app/uv.lock \
    UV_PROJECT_ENVIRONMENT=/usr/local UV_PYTHON=/usr/local/bin/python3 UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 \
    uv sync --frozen --no-dev --no-install-project --inexact \
 && pip check \
 && python -m pip uninstall -y pip setuptools wheel

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
COPY static ./static
COPY entrypoint.sh .
RUN chmod +x /app/entrypoint.sh

# Non-root runtime user. /data is the bind-mount target; create it so the app
# can write the SQLite file even if the volume is fresh.
RUN useradd -u 1000 -m -d /home/app app \
 && mkdir -p /data \
 && chown -R app:app /data /app

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).read()"]

ENTRYPOINT ["/usr/bin/tini", "--", "/app/entrypoint.sh"]
CMD ["python", "-m", "app.server"]

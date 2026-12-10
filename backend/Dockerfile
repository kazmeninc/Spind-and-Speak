# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies are declared in pyproject.toml and pinned in requirements.lock.
# They are installed in their own layer, so source edits do not invalidate it.
#   production image : exactly the pinned versions from requirements.lock
#   INSTALL_DEV=true : pyproject dependencies + dev tools, constrained by the lock
# Refresh the lock after changing pyproject.toml:
#   docker compose run --rm --no-deps api pip freeze > requirements.lock
COPY pyproject.toml requirements.lock ./
ARG INSTALL_DEV=false
RUN if [ "$INSTALL_DEV" = "true" ]; then \
        python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; print('\n'.join(p['dependencies'] + p['optional-dependencies']['dev']))" > /tmp/requirements-dev.txt \
        && pip install -r /tmp/requirements-dev.txt -c requirements.lock; \
    else \
        pip install -r requirements.lock; \
    fi

COPY alembic.ini ./
COPY migrations ./migrations
COPY seed ./seed
COPY scripts ./scripts
COPY app ./app

# Run as an unprivileged user.
RUN useradd --system --uid 10001 --no-create-home appuser
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

# Production startup: apply migrations, then serve.
# --proxy-headers makes the app see the real client IP/scheme behind a TLS proxy;
# restrict FORWARDED_ALLOW_IPS to your proxy's address in production.
CMD ["sh", "scripts/start.sh"]

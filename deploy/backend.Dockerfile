# Production backend image. Build context = repo root (needs VERSION + scripts/).
# Multi-stage: the builder carries any build tooling; the final image is slim and has only the venv + app,
# so no compilers or dev headers ship to production. Base image is digest-pinned (R5); the tag is kept so
# Renovate/Dependabot can propose digest bumps. Refresh with:  docker buildx imagetools inspect python:3.13-slim
FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS builder
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# build-essential lets any sdist-only dependency compile here; it never reaches the final image.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
# Upgrade the build toolchain so the venv ships patched pip-vendored libs (urllib3/msgpack) and setuptools.
RUN pip install --no-cache-dir --upgrade pip setuptools wheel
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
WORKDIR /app
# No compilers or dev packages in the production image; the healthcheck uses Python stdlib (urllib).
COPY --from=builder /opt/venv /opt/venv
COPY backend/ ./
COPY VERSION /VERSION
COPY scripts/ /scripts/
ARG SOURCE_COMMIT=""
ENV SOURCE_COMMIT=${SOURCE_COMMIT}
RUN QASSA_ENV=development python manage.py collectstatic --noinput -v0 \
 && useradd -m app && chown -R app /app \
 && mkdir -p /data/media && chown app /data/media   # private uploads (KYC); a named volume keeps them across deploys
USER app
EXPOSE 8000
# SIGTERM-aware graceful shutdown so in-flight requests finish on redeploy; bounded timeouts.
STOPSIGNAL SIGTERM
CMD ["gunicorn", "qassa.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--timeout", "60", "--graceful-timeout", "30", "--max-requests", "1000", "--max-requests-jitter", "100", \
     "--access-logfile", "-"]

# syntax=docker/dockerfile:1
# CCO image: FastAPI serves the API and the built dashboard on port 8000 (design 11.4, 15).

# Stage 1: build the dashboard.
FROM node:24-slim AS dashboard
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: the Python runtime with the API, migrations, samples, and the built dashboard.
FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CCO_DATABASE_URL=sqlite:////data/cco.db
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/alembic.ini ./
COPY backend/alembic/ ./alembic/
COPY backend/app/ ./app/
COPY samples/ /app/samples/
COPY --from=dashboard /app/frontend/dist /app/frontend/dist

# Run as a non-root user. /data holds the SQLite file when no PostgreSQL URL is set.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin cco \
    && mkdir /data && chown cco /data
USER cco

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
# One worker: scans and analyses run as in-process background tasks.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

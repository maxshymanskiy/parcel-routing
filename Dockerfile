FROM node:22-bookworm-slim AS docs-build
WORKDIR /docs
COPY docs/package.json docs/package-lock.json ./
RUN npm ci
COPY docs/ ./
RUN npm run build

FROM python:3.14-slim AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ ./src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PARCEL_ROUTING_DEMO_CONTAINER=1 \
    CARRIER_SIMULATOR__DATABASE_PATH=/data/carriers.sqlite3
COPY --from=python-build /app/.venv/ /app/.venv/
COPY --from=docs-build /docs/.vitepress/dist/ ./docs/.vitepress/dist/
COPY alembic.ini demo.py ./
COPY migrations/ ./migrations/
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000
CMD ["/app/.venv/bin/python", "/app/demo.py"]

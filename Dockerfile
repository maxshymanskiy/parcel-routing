FROM node:22-bookworm-slim AS docs-build
WORKDIR /docs
COPY docs/package.json docs/package-lock.json ./
RUN npm ci
COPY docs/ ./
RUN npm run build

FROM node:22-bookworm-slim AS cabinet-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ ./src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim AS runtime
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY --from=python-build /app/.venv/ /app/.venv/
COPY --from=docs-build /docs/.vitepress/dist/ ./docs/.vitepress/dist/
COPY --from=cabinet-build /frontend/dist/ ./frontend/dist/
COPY alembic.ini ./
COPY migrations/ ./migrations/
USER 1000:1000
CMD ["/app/.venv/bin/python", "-m", "uvicorn", "parcel_routing.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS demonstration
COPY demo.py ./
COPY tools/demo_seed.py ./tools/
CMD ["/app/.venv/bin/python", "/app/demo.py", "api"]

FROM runtime AS product

# Partner documentation (VitePress)
FROM node:22-bookworm-slim AS docs-build
WORKDIR /docs
COPY docs/package.json docs/package-lock.json ./
RUN npm ci
COPY docs/ ./
RUN npm run build

# Manager cabinet (React)
FROM node:22-bookworm-slim AS cabinet-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Backend dependencies and package
FROM python:3.14-slim AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
WORKDIR /app/backend
ENV UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src/ ./src/
RUN uv sync --locked --no-dev --no-editable

# The image mirrors the repository layout, so the backend finds
# ../docs and ../frontend the same way as in a local checkout.
FROM python:3.14-slim AS runtime
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1
COPY --from=python-build /app/backend/.venv/ ./.venv/
COPY --from=docs-build /docs/.vitepress/dist/ /app/docs/.vitepress/dist/
COPY --from=cabinet-build /frontend/dist/ /app/frontend/dist/
COPY backend/alembic.ini ./
COPY backend/migrations/ ./migrations/
USER 1000:1000
CMD ["/app/backend/.venv/bin/python", "-m", "uvicorn", "parcel_routing.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Demo: adds the setup script that seeds the synthetic shop
FROM runtime AS demonstration
COPY demo/setup/ /app/demo/setup/
CMD ["/app/backend/.venv/bin/python", "/app/demo/setup/demo.py", "api"]

# Product: the plain runtime image
FROM runtime AS product

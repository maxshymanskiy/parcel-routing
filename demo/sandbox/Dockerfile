FROM python:3.14-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
WORKDIR /demo
ENV UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ ./src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
WORKDIR /demo
ENV PYTHONUNBUFFERED=1
COPY --from=build /demo/.venv/ /demo/.venv/
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000

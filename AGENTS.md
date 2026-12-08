# Repository Guidelines

## Structure and coursework requirements

The modular FastAPI application lives in `backend/src/parcel_routing/`, with `main.py` as the ASGI entry point. Tests live in `backend/tests/`, migrations in `backend/migrations/`. The React cabinet is in `frontend/` and the VitePress documentation in `docs/`. The app uses async SQLAlchemy with psycopg for PostgreSQL/PostGIS. See [README.md](README.md) for WSL and Compose commands.

As features are added, group code by business capability. Keep routes focused on HTTP input and output, keep parcel planning in a separate Python module, and put carrier registration behind adapters that call the simulator over HTTP.

Use `SessionDep` for FastAPI handlers that need PostgreSQL. Define transaction boundaries in the business operation.

The coursework documents live in `coursework/requirements/` in the surrounding workspace. Start with its `README.md` and `MVP-functions.md`, and consult `database-design.md` for the proposed schema. When a coursework change is approved, update `README.md`, `MVP-functions.md`, and `1.3-functional-requirements.md` in that directory with the business rule, acceptance criterion, and target iteration. Record the status of proposals and keep deferred functions in the plan for later releases.

## Coding style and tests

Write repository documentation, code comments, and docstrings in English. The partner documentation served at `/docs/` (the pages built by VitePress from `docs/`) is written in Ukrainian. Write user-facing frontend text in Ukrainian, including navigation, button labels, and interface messages.

Use four spaces, `snake_case` for Python modules and functions, and `PascalCase` for classes. Follow the Ruff configuration in `backend/pyproject.toml`. Write pytest tests in descriptive `test_*.py` files and reference feature IDs where useful. Use `coursework/requirements/three-parcels.json` in the surrounding workspace as a planning example. When changing the corresponding flows, test store isolation (F32) and verify that registration retries preserve issued tracking numbers (F37).

Each PR author writes and runs tests for the change. From `backend/`, run `uv run ruff check .`, `uv run ruff format --check .`, and `uv run pytest` before submitting. GitHub Actions (`.github/workflows/ci.yml`) repeats these checks with a PostGIS service, runs `alembic check`, tests `demo/sandbox`, builds the cabinet and docs, and builds the Docker images on every pull request.

## Database migrations

Serialize migration changes so the repository keeps one head. Coordinate who writes the next revision before creating it. After the preceding schema PR lands, base the next revision on the merged head. Verify migrations against a fresh PostgreSQL/PostGIS database and a database at the previous revision, with representative existing data when the change affects it. Check that `alembic heads` reports one head.

## Commits and pull requests

Use short Conventional Commits in the imperative mood with a lowercase prefix such as `feat`, `fix`, `test`, `docs`, `chore`, or `ci`. Keep each PR focused on one behavior or independently reviewable infrastructure change. Describe the scope, relevant feature IDs, exact verification commands and results, and reproducible manual steps where useful. Include migration notes for schema changes and screenshots for visible interface changes. Merge after the user's review and decision.

Write PR titles, descriptions, review comments, and replies in English. Use local worktree branches for independent tasks and integrate their commits into the branch that is reviewed against `main`. Push review fixes to the same PR branch so the discussion stays in one place.

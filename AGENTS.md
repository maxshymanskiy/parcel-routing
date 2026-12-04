# Repository Guidelines

## Project Structure and Module Organization

`app/` is the implementation workspace. It currently contains a local `.venv/` and is awaiting the application scaffold. Start with [the coursework plan](../requirements/README.md) and [MVP acceptance examples](../requirements/MVP-functions.md). Consult [the draft database design](../requirements/database-design.md) for proposed schema and migration decisions.

The MVP plan calls for a modular FastAPI application backed by PostgreSQL with PostGIS. Keep parcel planning in a separate Python module and carrier registration behind adapters that call the test HTTP service. Record approved changes to business rules, acceptance criteria, and target iterations in `../requirements/README.md`, `MVP-functions.md`, and `1.3-functional-requirements.md` in that directory.

## Local Development

- `uv venv --python 3.12` creates a Python 3.12 virtual environment for a fresh workspace.
- `uv pip list --python .venv/bin/python` lists installed packages. Use the documented MVP plan when selecting application dependencies.
- `.venv/bin/python -m json.tool ../requirements/three-parcels.json >/dev/null` validates the syntax of the synthetic planning example.

Document the install, run, migration, and test commands when introducing the application scaffold.

## Coding Style and Testing

Use four spaces for Python indentation, `snake_case` for modules and functions, and `PascalCase` for classes. When introducing automated tests, use descriptive `test_*.py` filenames and tie behavior to feature IDs where useful. Use `../requirements/three-parcels.json` for planning cases. Cover store isolation (F32) and verify that registration retries preserve issued tracking numbers (F37) when changing those flows.

## Commits and Pull Requests

Until Git history establishes a convention, use short imperative subjects such as `Validate parcel dimensions`. In pull requests, summarize the behavior change, reference relevant feature IDs or issues, and report verification. Include migration notes for schema changes and screenshots for visible interface changes.

# Demo

Supporting code for the local demonstration. Nothing here is part of the
Parcel Routing product image (`product` target) or its test suite.

| Path | Contents | Runs with |
| --- | --- | --- |
| `sandbox/` | Demo bookstore and carrier simulator, two standalone FastAPI apps | its own `pyproject.toml`, `Dockerfile` |
| `setup/` | Migrates the database, seeds the synthetic shop and manager, starts the API | the backend environment (`demonstration` image target) |

Start the whole stack from the repository root:

```bash
docker compose --profile demo up -d --build
```

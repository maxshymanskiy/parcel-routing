# DelEngine catalog import

The catalog importer loads an offline snapshot for one settlement (F04 and F11). The coursework demonstration uses Rivne (`UA56060470010041018`). The upstream directory contains pickup-point identifiers, types, addresses, coordinates, availability, and weight limits. Tariffs and transit times belong to the application. [DelEngine API documentation](https://delengine.com/api/documentation)

## Prepare a snapshot

Resolve the settlement UUID from `GET /settlements` using the settlement's KATOTTG code. Look up company and department type UUIDs with `GET /companies` and `GET /department_types`, respectively. Capture every response from `GET /departments` for each selected company, using the same `settlement_uuid` and the respective `company_uuid` filter for each page. Preserve the JSON response bodies, including `status`, `paginate`, and `data`. Store the bundle in a private directory outside the Git checkout. Only the offline bundle is required by the import command.

The application defines the following bundle fields:

| Field | Value |
| --- | --- |
| `schema_version` | `1` |
| `captured_at` | ISO 8601 timestamp with an offset, for example `2026-12-03T21:01:11Z` |
| `city_katottg` | The validated settlement code from `GET /settlements` |
| `settlement_uuid` | The DelEngine UUID for that settlement |
| `carriers[].adapter_code` | A stable application carrier code made of lowercase letters and digits, optionally separated by hyphens or underscores. Reuse the same code on subsequent imports. |
| `carriers[].company_id` | The DelEngine UUID for that company |
| `carriers[].department_types` | Map each DelEngine department type UUID used by the carrier to `branch` or `locker` |
| `carriers[].pages` | The raw department response bodies, with all pages from page 1 through the last page |

The importer verifies the page counts and row identities before connecting to PostgreSQL. A row with upstream status `1` is active. When a coordinate is unavailable, the pickup point is retained with a null location. Weight limits in kilograms are converted to whole grams. Missing or zero limits are stored as null, as are dimensions for new points. The catalog search is responsible for interpreting unknown limits.

## Import and verify

Set `APP_CONFIG__DB__URL` in `.env` to the target database (see `.env.example`). Apply migrations, then run the command from the `backend/` directory:

```bash
uv run --locked alembic upgrade head
uv run --locked python -m parcel_routing.delengine /path/to/snapshot.json
```

The command applies all carriers in one transaction and prints the number of point rows inserted or updated. Repeating the same snapshot reports zero changes. Each newer row updates the matching point in place, preserving its internal ID and any existing dimensions. A point missing from the bundle keeps its catalog row and availability. A carrier code and company UUID must keep their original pairing.

For a smoke test on a disposable database, replace the snapshot path with [`backend/tests/fixtures/delengine-snapshot.json`](../backend/tests/fixtures/delengine-snapshot.json). The first run should report two changed points, and the second should report zero. The fixture uses synthetic identifiers and availability.


Catalog carriers can exist before their first DelEngine import. The import
binds an unassigned carrier by its adapter code and rejects conflicting
company IDs. The Alembic upgrade preserves existing point IDs and clears
only the known placeholder IDs from older synthetic demo seeds. The
older schema requires a DelEngine company ID for every carrier. Downgrading
to it requires addressing carriers without a mapping first.

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from parcel_routing.shipment_registration.wire import CarrierCode

SCHEMA = """
CREATE TABLE IF NOT EXISTS sandbox_registration (
    shop_id TEXT NOT NULL,
    carrier_code TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    tracking_number TEXT NOT NULL UNIQUE,
    PRIMARY KEY (shop_id, carrier_code, operation_id)
)
"""

TRACKING_PREFIXES = {"novaposhta": "NP", "ukrposhta": "UP", "meest": "ME"}


class OperationConflict(Exception):
    """The same operation was used for a different request."""


@dataclass(frozen=True)
class Registration:
    shop_id: UUID
    carrier_code: CarrierCode
    operation_id: UUID

    @property
    def lookup_key(self) -> tuple[str, str, str]:
        return str(self.shop_id), self.carrier_code, str(self.operation_id)


class SimulatorRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(SCHEMA)

    def read_number(self, registration: Registration) -> str | None:
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute(
                """
                SELECT tracking_number
                FROM sandbox_registration
                WHERE shop_id = ? AND carrier_code = ? AND operation_id = ?
                """,
                registration.lookup_key,
            ).fetchone()
        return row[0] if row else None

    def issue_number(self, registration: Registration, request_json: str) -> str:
        fingerprint = sha256(request_json.encode()).hexdigest()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT request_hash, tracking_number
                FROM sandbox_registration
                WHERE shop_id = ? AND carrier_code = ? AND operation_id = ?
                """,
                registration.lookup_key,
            ).fetchone()
            if row:
                if row[0] != fingerprint:
                    raise OperationConflict
                return row[1]

            prefix = TRACKING_PREFIXES[registration.carrier_code]
            number = f"TEST-{prefix}-{uuid4().hex.upper()}"
            connection.execute(
                """
                INSERT INTO sandbox_registration
                    (shop_id, carrier_code, operation_id, request_hash, tracking_number)
                VALUES (?, ?, ?, ?, ?)
                """,
                (*registration.lookup_key, fingerprint, number),
            )
            return number

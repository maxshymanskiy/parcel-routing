"""Encryption of the buyer's contact and the fingerprint of a submission.

Both keys are derived from one configured secret, each with its own label, so
the contact cipher and the fingerprint key never share key material. The
fingerprint lets a repeated submission be recognised without storing it.
"""

import json
from base64 import b64decode, urlsafe_b64encode
from binascii import Error
from hmac import digest
from uuid import UUID

from cryptography.fernet import Fernet

from .schemas import OrderContact, OrderSubmission


class OrderDataProtection:
    """Keys derived from ``secret``, which must be a URL-safe base64 key of 32 bytes."""

    def __init__(self, secret: str) -> None:
        try:
            key = b64decode(secret, altchars=b"-_", validate=True)
        except Error, ValueError:
            key = b""
        if len(key) != 32 or urlsafe_b64encode(key).decode("ascii") != secret:
            raise ValueError(
                "APP_CONFIG__ORDER_SECRET_KEY must be a URL-safe base64 key of 32 bytes"
            )

        self._contacts = Fernet(
            urlsafe_b64encode(digest(key, b"parcel-routing/order-contact/v1", "sha256"))
        )
        self._submission_key = digest(
            key, b"parcel-routing/order-submission/v1", "sha256"
        )

    def encrypt_contact(self, contact: OrderContact) -> bytes:
        return self._contacts.encrypt(contact.model_dump_json().encode())

    def decrypt_contact(self, ciphertext: bytes) -> OrderContact:
        return OrderContact.model_validate_json(self._contacts.decrypt(ciphertext))

    def fingerprint(self, shop_id: UUID, order: OrderSubmission) -> bytes:
        """A keyed digest of everything the shop submitted for ``order``."""
        original = json.dumps(
            [
                str(shop_id),
                order.external_order_id,
                order.delivery_id,
                order.delivery_payer.value,
                order.contact.name,
                order.contact.phone,
                order.allow_alternatives,
                [
                    [line.name, line.quantity, line.unit_price_kop]
                    for line in order.items
                ],
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return digest(self._submission_key, original.encode(), "sha256")

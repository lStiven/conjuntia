"""The QR token and the keys behind it (M10.1). Pure: `hmac` and `hashlib` only.

A token is `base64url(id || HMAC-SHA256(key, community_id || id)[:16])`, so nothing secret is
stored and a resident can show the same QR again. A bad signature and an unknown id look the
same to the caller (`None`). Each key derives from one secret with its own label, so one never
unlocks another's purpose.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

SIGNATURE_BYTES: Final = 16
MIN_SECRET_LENGTH: Final = 32


def _derive(secret: bytes, label: bytes) -> bytes:
    return hmac.new(secret, b"mi-conjunto/gatehouse/" + label, hashlib.sha256).digest()


@dataclass(frozen=True, slots=True)
class GatehouseKeys:
    """What gatehouse signs and hashes with; built once from `GATEHOUSE_SECRET`."""

    # Never in a repr: a traceback with locals must not print the signing key.
    qr: bytes = field(repr=False)
    document: bytes = field(repr=False)
    address: bytes = field(repr=False)
    temporary_pass: bytes = field(repr=False)
    short_code: bytes = field(repr=False)

    @classmethod
    def derive(cls, secret: str) -> GatehouseKeys:
        raw = secret.encode()
        return cls(
            _derive(raw, b"qr"),
            _derive(raw, b"document"),
            _derive(raw, b"address"),
            _derive(raw, b"pass"),
            _derive(raw, b"short-code"),
        )

    def hash_address(self, address: str) -> str:
        """An opaque, stable stand-in for a client address (rate limiting only)."""
        return hmac.new(self.address, address.encode(), hashlib.sha256).hexdigest()[:32]

    def hash_document(self, document: str) -> str:
        """The stand-in of an identity document for the log's index (never reversible)."""
        return hmac.new(self.document, document.encode(), hashlib.sha256).hexdigest()


class _Tokens:
    """A signed id. Visitor codes and passes use different keys, so a token of one kind never
    parses as the other."""

    def __init__(self, key: bytes) -> None:
        self._key = key

    def _signature(self, community_id: UUID, qr_id: UUID) -> bytes:
        message = community_id.bytes + qr_id.bytes
        return hmac.new(self._key, message, hashlib.sha256).digest()[:SIGNATURE_BYTES]

    def issue(self, community_id: UUID, qr_id: UUID) -> str:
        raw = qr_id.bytes + self._signature(community_id, qr_id)
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    def parse(self, community_id: UUID, token: str) -> UUID | None:
        """The QR id the token names, or `None` for anything malformed or forged."""
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        except (binascii.Error, ValueError):
            return None
        if len(raw) != 16 + SIGNATURE_BYTES:
            return None
        qr_id = UUID(bytes=raw[:16])
        if not hmac.compare_digest(raw[16:], self._signature(community_id, qr_id)):
            return None
        return qr_id


class QrTokens(_Tokens):
    def __init__(self, keys: GatehouseKeys) -> None:
        super().__init__(keys.qr)


class PassTokens(_Tokens):
    def __init__(self, keys: GatehouseKeys) -> None:
        super().__init__(keys.temporary_pass)

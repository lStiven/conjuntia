"""Refresh tokens: random, unguessable, and stored only as their SHA-256.

A 256-bit random token needs no slow hash: there is nothing to guess. Storing the digest means a
leaked database does not hand out working sessions.
"""

from __future__ import annotations

import hashlib
import secrets


class RandomRefreshTokenCodec:
    def generate(self) -> str:
        return secrets.token_urlsafe(32)

    def digest(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

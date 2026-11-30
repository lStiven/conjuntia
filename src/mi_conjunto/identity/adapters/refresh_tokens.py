"""Refresh tokens: random secrets for the cookie, and their hashes on PostgreSQL.

A refresh token has 256 random bits, so a plain SHA-256 is enough to store it: there is
nothing to brute-force, unlike a password. The repository never commits.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.tables import RefreshTokenRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.session import RefreshRecord

TOKEN_BYTES: Final = 32


class RandomSecretTokens:
    def new(self) -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    def digest(self, token: str) -> bytes:
        return hashlib.sha256(token.encode()).digest()


class PostgresRefreshTokens:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, record: RefreshRecord, token_hash: bytes) -> None:
        self._session.add(
            RefreshTokenRow(
                id=record.id,
                family_id=record.family_id,
                account_id=record.account_id,
                token_hash=token_hash,
                issued_at=record.issued_at,
                expires_at=record.expires_at,
                family_expires_at=record.family_expires_at,
                rotated_at=record.rotated_at,
                revoked_at=record.revoked_at,
            )
        )
        self._session.flush()

    def lock(self, token_hash: bytes) -> RefreshRecord | None:
        """Locks the family's first token (its id is the family's), then reads the token.

        One lock per session, always taken first and nothing locked before it: a stolen token
        revoking the family and its owner rotating the newest token run one after the other,
        and they cannot deadlock. Locking only the presented token would let the owner's new
        token be inserted after the revocation looked at the family and survive it; locking
        every row of the family is not enough either, because a revocation also needs rows
        inserted after its lock. The token is read after the lock, so it is up to date."""
        family_id = self._session.scalars(
            select(RefreshTokenRow.family_id).where(RefreshTokenRow.token_hash == token_hash)
        ).one_or_none()
        if family_id is None:
            return None
        self._session.execute(
            select(RefreshTokenRow.id).where(RefreshTokenRow.id == family_id).with_for_update()
        )
        row = self._session.scalars(
            select(RefreshTokenRow)
            .where(RefreshTokenRow.token_hash == token_hash)
            .execution_options(populate_existing=True)
        ).one_or_none()
        # None: the clean-up of ended sessions deleted the family while this waited for its
        # lock, so the token is as unknown as one that never existed.
        return None if row is None else _to_record(row)

    def mark_rotated(self, token_id: UUID, at: datetime) -> None:
        self._session.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.id == token_id, RefreshTokenRow.rotated_at.is_(None))
            .values(rotated_at=at)
        )

    def revoke_family(self, family_id: UUID, at: datetime) -> None:
        self._session.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.family_id == family_id, RefreshTokenRow.revoked_at.is_(None))
            .values(revoked_at=at)
        )

    def delete_families_expired_before(self, instant: datetime) -> int:
        """One statement deletes a whole family, so the foreign key to its first token (checked
        when the statement ends) never blocks it. A family past its 30-day limit cannot rotate
        into a new row; `lock` treats a family deleted under it as an unknown token."""
        first = select(RefreshTokenRow.id).where(
            RefreshTokenRow.id == RefreshTokenRow.family_id,
            RefreshTokenRow.family_expires_at < instant,
        )
        result = self._session.execute(
            delete(RefreshTokenRow).where(RefreshTokenRow.family_id.in_(first))
        )
        return result.rowcount  # type: ignore[attr-defined,no-any-return]  # CursorResult of a DML


def _utc(instant: datetime | None) -> datetime | None:
    return None if instant is None else instant.astimezone(UTC)


def _to_record(row: RefreshTokenRow) -> RefreshRecord:
    return RefreshRecord(
        id=row.id,
        family_id=row.family_id,
        account_id=AccountId(row.account_id),
        issued_at=row.issued_at.astimezone(UTC),
        expires_at=row.expires_at.astimezone(UTC),
        family_expires_at=row.family_expires_at.astimezone(UTC),
        rotated_at=_utc(row.rotated_at),
        revoked_at=_utc(row.revoked_at),
    )

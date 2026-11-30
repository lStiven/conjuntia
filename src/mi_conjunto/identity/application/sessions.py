"""Use cases of sessions: open one at login, refresh it with its cookie, close it at logout.

The refresh token itself is an opaque random secret; only its hash is stored, so reading the
table never gives a usable token. Refreshing returns a rejection instead of raising one,
because revoking a family must be committed before answering 401 (like a failed login).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from mi_conjunto.identity.application.ports import AccessTokens, AccountRepository
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.session import (
    RefreshRecord,
    Reject,
    RevokeFamily,
    Rotate,
    first_expiry,
    on_refresh,
)
from mi_conjunto.shared.api import Clock


class RefreshTokenStore(Protocol):
    def add(self, record: RefreshRecord, token_hash: bytes) -> None: ...

    def lock(self, token_hash: bytes) -> RefreshRecord | None:
        """The token with this hash, read after locking its family's first token (`FOR
        UPDATE`, held until the transaction ends): every change of one session takes that one
        lock first, so they run one after the other and never deadlock."""
        ...

    def mark_rotated(self, token_id: UUID, at: datetime) -> None:
        """Keeps the first rotation time: the grace period counts from it."""
        ...

    def revoke_family(self, family_id: UUID, at: datetime) -> None: ...


class SecretTokens(Protocol):
    def new(self) -> str:
        """A fresh random token, safe to put in a cookie."""
        ...

    def digest(self, token: str) -> bytes: ...


@dataclass(frozen=True, slots=True)
class Session:
    account_id: AccountId
    access: AccessToken
    refresh: str = field(repr=False)
    refresh_expires_at: datetime


@dataclass(frozen=True, slots=True)
class SessionRejected:
    """Unknown, expired or revoked token, or an account that can no longer log in."""


class StartSession:
    def __init__(
        self,
        store: RefreshTokenStore,
        secrets: SecretTokens,
        tokens: AccessTokens,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._tokens = tokens
        self._clock = clock
        self._new_id = new_id

    def __call__(self, account_id: AccountId) -> Session:
        now = self._clock.now()
        expires_at, family_expires_at = first_expiry(now)
        # The first token's id is the family's: that row is the lock every change of the
        # session takes first (see `RefreshTokenStore.lock`).
        family_id = self._new_id()
        record = RefreshRecord(family_id, family_id, account_id, now, expires_at, family_expires_at)
        return _hand_out(self._store, self._secrets, self._tokens, record, now)


class RefreshSession:
    def __init__(
        self,
        store: RefreshTokenStore,
        secrets: SecretTokens,
        tokens: AccessTokens,
        accounts: AccountRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._tokens = tokens
        self._accounts = accounts
        self._clock = clock
        self._new_id = new_id

    def __call__(self, refresh_token: str) -> Session | SessionRejected:
        now = self._clock.now()
        record = self._store.lock(self._secrets.digest(refresh_token))
        if record is None:
            return SessionRejected()
        match on_refresh(record, now):
            case Reject():
                return SessionRejected()
            case RevokeFamily():
                self._store.revoke_family(record.family_id, now)
                return SessionRejected()
            case Rotate(expires_at=expires_at):
                pass
        account = self._accounts.get(record.account_id)
        if account is None or not account.is_active:
            self._store.revoke_family(record.family_id, now)
            return SessionRejected()
        self._store.mark_rotated(record.id, now)
        successor = RefreshRecord(
            self._new_id(),
            record.family_id,
            record.account_id,
            now,
            expires_at,
            record.family_expires_at,
        )
        return _hand_out(self._store, self._secrets, self._tokens, successor, now)


class EndSession:
    """Logout: the whole family stops working, whichever of its tokens is presented."""

    def __init__(self, store: RefreshTokenStore, secrets: SecretTokens, clock: Clock) -> None:
        self._store = store
        self._secrets = secrets
        self._clock = clock

    def __call__(self, refresh_token: str) -> None:
        record = self._store.lock(self._secrets.digest(refresh_token))
        if record is not None and record.revoked_at is None:
            self._store.revoke_family(record.family_id, self._clock.now())


def _hand_out(
    store: RefreshTokenStore,
    secrets: SecretTokens,
    tokens: AccessTokens,
    record: RefreshRecord,
    now: datetime,
) -> Session:
    refresh = secrets.new()
    store.add(record, secrets.digest(refresh))
    return Session(
        record.account_id, tokens.issue(record.account_id, now), refresh, record.expires_at
    )

"""Use cases of a browser session: start it, renew it, end it.

The access token lasts 15 minutes; the refresh token (a cookie the browser never reads) renews
it, and is replaced by a new one on every use. `RefreshSession` returns its rejection instead of
raising: revoking a copied token's family must be committed before answering 401.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from mi_conjunto.identity.application.ports import (
    AccessTokens,
    AccountRepository,
    RefreshTokenCodec,
    RefreshTokens,
)
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.refresh_token import SessionId, expiry, is_replay_within_grace
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class IssuedRefreshToken:
    value: str
    expires_at: datetime


class StartSession:
    def __init__(
        self,
        refresh: RefreshTokens,
        codec: RefreshTokenCodec,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._refresh = refresh
        self._codec = codec
        self._clock = clock
        self._new_id = new_id

    def __call__(self, account_id: AccountId) -> IssuedRefreshToken:
        now = self._clock.now()
        return _issue(
            self._refresh,
            self._codec,
            token_id=self._new_id(),
            family_id=SessionId(self._new_id()),
            account_id=account_id,
            family_started_at=now,
            now=now,
        )


def _issue(
    refresh: RefreshTokens,
    codec: RefreshTokenCodec,
    *,
    token_id: UUID,
    family_id: SessionId,
    account_id: AccountId,
    family_started_at: datetime,
    now: datetime,
) -> IssuedRefreshToken:
    token = codec.generate()
    expires_at = expiry(now, family_started_at)
    refresh.add(
        token_id=token_id,
        family_id=family_id,
        account_id=account_id,
        digest=codec.digest(token),
        family_started_at=family_started_at,
        issued_at=now,
        expires_at=expires_at,
    )
    return IssuedRefreshToken(token, expires_at)


class RefreshRejection(StrEnum):
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class RefreshRejected:
    reason: RefreshRejection = RefreshRejection.INVALID


@dataclass(frozen=True, slots=True)
class Renewed:
    access: AccessToken
    refresh: IssuedRefreshToken


class RefreshSession:
    def __init__(
        self,
        accounts: AccountRepository,
        access: AccessTokens,
        refresh: RefreshTokens,
        codec: RefreshTokenCodec,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._accounts = accounts
        self._access = access
        self._refresh = refresh
        self._codec = codec
        self._clock = clock
        self._new_id = new_id

    def __call__(self, token: str) -> Renewed | RefreshRejected:
        now = self._clock.now()
        stored = self._refresh.find(self._codec.digest(token))
        if stored is None or stored.revoked_at is not None:
            return RefreshRejected()
        if stored.used_at is not None:
            # A token that was already replaced: a copy, even if its own 7 days have passed
            # since (the session lives on through its successors). Two tabs refreshing at the
            # same moment are told to retry with the new cookie; anything later kills the
            # session.
            if not is_replay_within_grace(stored, now):
                self._refresh.revoke_family(stored.family_id, now)
            return RefreshRejected()
        if stored.expires_at <= now:
            return RefreshRejected()
        account = self._accounts.get(AccountId(stored.account_id))
        if account is None or not account.is_active:
            self._refresh.revoke_family(stored.family_id, now)
            return RefreshRejected()
        self._refresh.lock_family(stored.family_id)
        if not self._refresh.mark_used(stored.id, now):
            return RefreshRejected()  # a simultaneous request replaced it first
        issued = _issue(
            self._refresh,
            self._codec,
            token_id=self._new_id(),
            family_id=stored.family_id,
            account_id=account.id,
            family_started_at=stored.family_started_at,
            now=now,
        )
        return Renewed(self._access.issue(account.id, now), issued)


class EndSession:
    """Log out: the token's whole family stops working. Unknown tokens are ignored."""

    def __init__(self, refresh: RefreshTokens, codec: RefreshTokenCodec, clock: Clock) -> None:
        self._refresh = refresh
        self._codec = codec
        self._clock = clock

    def __call__(self, token: str) -> None:
        stored = self._refresh.find(self._codec.digest(token))
        if stored is not None:
            self._refresh.revoke_family(stored.family_id, self._clock.now())

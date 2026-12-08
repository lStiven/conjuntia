"""Use case: exchange an email and a password for a session (access and refresh tokens).

It returns a rejection instead of raising one, because a failed attempt must be
saved: the caller commits the transaction and only then answers 401 or 429.
Wrong password, unknown email and disabled account get the same answer, so the
login cannot be used to find out who has an account.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from mi_conjunto.identity.application.ports import (
    AccountRepository,
    LoginAttempts,
    PasswordHasher,
)
from mi_conjunto.identity.application.sessions import Session
from mi_conjunto.identity.domain.account import AccountId, Email
from mi_conjunto.identity.domain.login_policy import WINDOW
from mi_conjunto.shared.api import Clock


class LoginRejection(StrEnum):
    INVALID_CREDENTIALS = "invalid_credentials"
    TOO_MANY_ATTEMPTS = "too_many_attempts"


@dataclass(frozen=True, slots=True)
class LoginRejected:
    reason: LoginRejection
    retry_after: timedelta | None = None


class Login:
    def __init__(
        self,
        accounts: AccountRepository,
        hasher: PasswordHasher,
        start_session: Callable[[AccountId], Session],
        attempts: LoginAttempts,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._hasher = hasher
        self._start_session = start_session
        self._attempts = attempts
        self._clock = clock

    def __call__(self, email: str, password: str, ip: str) -> Session | LoginRejected:
        address = Email.parse(email)

        # A refusal that is already certain never queues: a flood at one address, once it is
        # blocked, costs counts and no waiting for the lock (and no pooled connection held).
        if self._blocked(address, ip):
            return LoginRejected(LoginRejection.TOO_MANY_ATTEMPTS, retry_after=WINDOW)

        # Attempts at one address take turns until the commit, so the count below includes
        # every failure already decided: simultaneous guesses cannot all read "no failures".
        self._accounts.lock_address(address)
        if self._blocked(address, ip):  # read again: the wait may have let others fail first
            return LoginRejected(LoginRejection.TOO_MANY_ATTEMPTS, retry_after=WINDOW)
        now = self._clock.now()  # the instant the lock was won, as activation does

        account = self._accounts.get_by_email(address)
        matches = self._hasher.verify(account.password_hash if account else None, password)
        if account is None or not matches or not account.is_active:
            self._attempts.record_failure(address, ip, at=now)
            return LoginRejected(LoginRejection.INVALID_CREDENTIALS)

        if self._hasher.needs_rehash(account.password_hash):
            self._accounts.update_password_hash(account.id, self._hasher.hash(password))
        return self._start_session(account.id)

    def _blocked(self, address: Email, ip: str) -> bool:
        since = self._clock.now() - WINDOW
        return self._attempts.recent_failures(address, ip, since=since).blocked

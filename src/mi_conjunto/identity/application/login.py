"""Use case: exchange an email and a password for an access token.

It returns a rejection instead of raising one, because a failed attempt must be
saved: the caller commits the transaction and only then answers 401 or 429.
Wrong password, unknown email and disabled account get the same answer, so the
login cannot be used to find out who has an account.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from mi_conjunto.identity.application.ports import (
    AccessTokens,
    AccountRepository,
    LoginAttempts,
    PasswordHasher,
)
from mi_conjunto.identity.domain.access_token import AccessToken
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


@dataclass(frozen=True, slots=True)
class LoggedIn:
    account_id: AccountId
    token: AccessToken


class Login:
    def __init__(
        self,
        accounts: AccountRepository,
        hasher: PasswordHasher,
        tokens: AccessTokens,
        attempts: LoginAttempts,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._hasher = hasher
        self._tokens = tokens
        self._attempts = attempts
        self._clock = clock

    def __call__(self, email: str, password: str, ip: str) -> LoggedIn | LoginRejected:
        now = self._clock.now()
        address = Email.parse(email)

        if self._attempts.recent_failures(address, ip, since=now - WINDOW).blocked:
            return LoginRejected(LoginRejection.TOO_MANY_ATTEMPTS, retry_after=WINDOW)

        account = self._accounts.get_by_email(address)
        matches = self._hasher.verify(account.password_hash if account else None, password)
        if account is None or not matches or not account.is_active:
            self._attempts.record_failure(address, ip, at=now)
            return LoginRejected(LoginRejection.INVALID_CREDENTIALS)

        if self._hasher.needs_rehash(account.password_hash):
            self._accounts.update_password_hash(account.id, self._hasher.hash(password))
        return LoggedIn(account.id, self._tokens.issue(account.id, now))

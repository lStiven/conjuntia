"""Use cases run on every request: who is calling, and whether they administer the platform.

The token alone is not enough: the account is read on each request, so a
disabled account stops working at once even with a token that has not expired.
"""

from __future__ import annotations

from mi_conjunto.identity.application.ports import (
    AccessTokens,
    AccountRepository,
    PlatformAdministrators,
)
from mi_conjunto.identity.domain.access_token import InvalidToken
from mi_conjunto.identity.domain.account import Account, AccountId
from mi_conjunto.shared.api import Clock, DomainError


class NotAuthenticated(DomainError):
    """No valid token, or it names an account that no longer exists or is disabled."""


class AccountNotFound(DomainError):
    """No account has this id."""


class Authenticate:
    def __init__(self, accounts: AccountRepository, tokens: AccessTokens, clock: Clock) -> None:
        self._accounts = accounts
        self._tokens = tokens
        self._clock = clock

    def __call__(self, token: str) -> Account:
        try:
            account_id = self._tokens.read(token, self._clock.now())
        except InvalidToken as error:
            raise NotAuthenticated("Invalid or expired token") from error
        account = self._accounts.get(account_id)
        if account is None or not account.is_active:
            raise NotAuthenticated("The account is not active")
        return account


class GrantPlatformAdministrator:
    def __init__(
        self, accounts: AccountRepository, administrators: PlatformAdministrators, clock: Clock
    ) -> None:
        self._accounts = accounts
        self._administrators = administrators
        self._clock = clock

    def __call__(self, account_id: AccountId) -> None:
        """Idempotent: granting it to a current administrator changes nothing."""
        if self._accounts.get(account_id) is None:
            raise AccountNotFound(f"No account {account_id}")
        self._administrators.grant(account_id, self._clock.now())


class IsPlatformAdministrator:
    def __init__(self, administrators: PlatformAdministrators, clock: Clock) -> None:
        self._administrators = administrators
        self._clock = clock

    def __call__(self, account_id: AccountId) -> bool:
        return self._administrators.is_active(account_id, self._clock.now())

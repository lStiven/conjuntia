"""Use case: open an account with a password.

For now only the bootstrap command uses it. When invitations exist (H2), the
account will be opened by the invitation and activated by the person.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from mi_conjunto.identity.application.ports import AccountRepository, PasswordHasher
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.password import check_password_policy
from mi_conjunto.shared.api import Clock, DomainError


class EmailAlreadyRegistered(DomainError):
    """A person has a single account: this email already has one."""


@dataclass(frozen=True, slots=True)
class OpenAccountCommand:
    email: str
    full_name: str
    password: str = field(repr=False)


class OpenAccount:
    def __init__(
        self,
        accounts: AccountRepository,
        hasher: PasswordHasher,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._accounts = accounts
        self._hasher = hasher
        self._clock = clock
        self._new_id = new_id

    def __call__(self, command: OpenAccountCommand) -> Account:
        check_password_policy(command.password)
        account = Account.open(
            id=AccountId(self._new_id()),
            email=Email.parse(command.email),
            full_name=command.full_name,
            password_hash=self._hasher.hash(command.password),
            now=self._clock.now(),
        )
        if not self._accounts.add(account):
            raise EmailAlreadyRegistered(f"{account.email} already has an account")
        return account

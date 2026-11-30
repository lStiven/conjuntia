"""Use case: activate an invitation by choosing a password; this opens the account.

The invitation is consumed and the account created in one transaction: if the address got an
account some other way meanwhile, nothing is consumed. A used, replaced, expired or unknown
invitation all answer `InvalidInvitation`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from mi_conjunto.identity.application.open_account import EmailAlreadyRegistered
from mi_conjunto.identity.application.ports import AccountRepository, Invitations, PasswordHasher
from mi_conjunto.identity.domain.account import Account, AccountId
from mi_conjunto.identity.domain.invitation import InvalidInvitation, InvitationId
from mi_conjunto.identity.domain.password import check_password_policy
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class ActivateCommand:
    invitation_id: InvitationId
    password: str = field(repr=False)


class ActivateInvitation:
    def __init__(
        self,
        invitations: Invitations,
        accounts: AccountRepository,
        hasher: PasswordHasher,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._invitations = invitations
        self._accounts = accounts
        self._hasher = hasher
        self._clock = clock
        self._new_id = new_id

    def __call__(self, command: ActivateCommand) -> Account:
        check_password_policy(command.password)
        now = self._clock.now()
        invitation = self._invitations.consume(command.invitation_id, now)
        if invitation is None:
            raise InvalidInvitation("This invitation is not valid")
        account = Account.open(
            id=AccountId(self._new_id()),
            email=invitation.email,
            full_name=invitation.full_name,
            password_hash=self._hasher.hash(command.password),
            now=now,
        )
        if not self._accounts.add(account):
            raise EmailAlreadyRegistered(f"{account.email} already has an account")
        return account

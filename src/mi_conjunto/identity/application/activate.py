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
from mi_conjunto.identity.domain.invitation import (
    InvalidInvitation,
    InvitationActivated,
    InvitationId,
)
from mi_conjunto.identity.domain.password import check_password_policy
from mi_conjunto.shared.api import Clock, EventPublisher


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
        events: EventPublisher,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._invitations = invitations
        self._accounts = accounts
        self._hasher = hasher
        self._clock = clock
        self._events = events
        self._new_id = new_id

    def __call__(self, command: ActivateCommand) -> Account:
        check_password_policy(command.password)
        now = self._clock.now()
        # The address lock comes before the invitation row is touched, in the order an
        # invitation to the same address takes them, so the two never wait on each other.
        pending = self._invitations.get_open(command.invitation_id, now)
        if pending is None:
            raise InvalidInvitation("This invitation is not valid")
        self._accounts.lock_address(pending.email)
        # The wait for the lock may have outlasted the invitation: judge it at the instant
        # the lock was won, not before.
        now = self._clock.now()
        invitation = self._invitations.consume(command.invitation_id, now)
        if invitation is None:
            raise InvalidInvitation("This invitation is not valid")
        if self._accounts.get_by_email(invitation.email) is not None:
            # Before the costly hash: this answer is repeatable (nothing is consumed), so it
            # must not be an unauthenticated way to spend argon2's time and memory.
            raise EmailAlreadyRegistered(f"{invitation.email} already has an account")
        account = Account.open(
            id=AccountId(self._new_id()),
            email=invitation.email,
            full_name=invitation.full_name,
            password_hash=self._hasher.hash(command.password),
            now=now,
        )
        if not self._accounts.add(account):
            # Lost a race with another way of opening the account: nothing is consumed.
            raise EmailAlreadyRegistered(f"{account.email} already has an account")
        # In this transaction: whoever waited for the address is linked, or nothing is.
        self._events.publish(InvitationActivated(account_id=account.id, email=account.email))
        return account

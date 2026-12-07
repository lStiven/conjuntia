"""Use case: invite a person to open an account (H2).

Platform administrators call it directly; community administrators through `residents` (M8.3).
The email is queued in the same transaction, so there is no invitation without its email nor
an email without its invitation. A new invitation to the same address replaces the open one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.identity.application.open_account import EmailAlreadyRegistered
from mi_conjunto.identity.application.ports import (
    AccountRepository,
    InvitationEmailQueue,
    Invitations,
)
from mi_conjunto.identity.domain.account import Email
from mi_conjunto.identity.domain.invitation import Invitation, InvitationId
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class InviteCommand:
    email: str
    full_name: str
    origin: UUID | None = None  # the inviting community, `None` for the platform


class Invite:
    def __init__(
        self,
        accounts: AccountRepository,
        invitations: Invitations,
        queue: InvitationEmailQueue,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._accounts = accounts
        self._invitations = invitations
        self._queue = queue
        self._clock = clock
        self._new_id = new_id

    def __call__(self, command: InviteCommand) -> Invitation:
        now = self._clock.now()
        invitation = Invitation.issue(
            id=InvitationId(self._new_id()),
            email=Email.parse(command.email),
            full_name=command.full_name,
            now=now,
            origin=command.origin,
        )
        if self._accounts.get_by_email(invitation.email) is not None:
            raise EmailAlreadyRegistered(f"{invitation.email} already has an account")
        self._invitations.replace_open(invitation, now)
        self._queue.enqueue(invitation.id, now)
        return invitation

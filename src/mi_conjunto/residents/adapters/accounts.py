"""Identity's answers as residents' use cases need them."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.identity.api import (
    Email,
    EmailAlreadyRegistered,
    InvitationRefused,
    account_id_for_email,
    invite_account,
    lock_address,
)
from mi_conjunto.residents.application.ports import NothingToComplete
from mi_conjunto.shared.api import Clock


class IdentityAccounts:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, email: str) -> None:
        lock_address(self._session, email)

    def id_for_email(self, email: str) -> UUID | None:
        return account_id_for_email(self._session, Email.parse(email))


class IdentityInviter:
    def __init__(self, session: Session, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def invite(self, email: str, full_name: str, community_id: CommunityId) -> None:
        try:
            invite_account(
                self._session,
                self._clock,
                email=email,
                full_name=full_name,
                community_id=community_id,
            )
        except InvitationRefused as error:
            raise NothingToComplete(str(error)) from error
        except EmailAlreadyRegistered:
            # A disabled account: `id_for_email` skips it, `Invite` does not. Say nothing more.
            raise NothingToComplete("That address cannot be invited") from None

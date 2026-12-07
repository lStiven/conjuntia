"""Identity's answers as residents' use cases need them."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.identity.api import Email, account_id_for_email, lock_address


class IdentityAccounts:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, email: str) -> None:
        lock_address(self._session, email)

    def id_for_email(self, email: str) -> UUID | None:
        return account_id_for_email(self._session, Email.parse(email))

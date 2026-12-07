"""An invitation to open an account (H2): by email, valid for 72 hours, usable once.

The token that travels in the email is not stored: it is derived from the invitation's id with a
secret key (see `adapters/invitation_tokens.py`), so nothing secret rests in the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.identity.domain.account import Email, check_full_name, normalize_full_name
from mi_conjunto.shared.api import DomainError

InvitationId = NewType("InvitationId", UUID)

VALIDITY: Final = timedelta(hours=72)


class InvalidInvitation(DomainError):
    """The invitation does not exist, was used, was replaced by a newer one or has expired.

    One error for all of them, so a token holder cannot tell which."""


@dataclass(frozen=True, slots=True)
class InvitationActivated:
    """Published in the transaction that opens the account (M8): whoever was waiting for that
    address (a person `residents` registered with it) is linked to the new account."""

    account_id: UUID
    email: Email


@dataclass(frozen=True, slots=True)
class Invitation:
    id: InvitationId
    email: Email
    full_name: str
    created_at: datetime
    expires_at: datetime

    @classmethod
    def issue(cls, *, id: InvitationId, email: Email, full_name: str, now: datetime) -> Invitation:
        name = normalize_full_name(full_name)
        check_full_name(name)  # a name of only whitespace is refused here, not by the database
        return cls(
            id=id,
            email=email,
            full_name=name,
            created_at=now,
            expires_at=now + VALIDITY,
        )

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
# A community may not invite an address again sooner than this while its invitation is open
# (technical default, 2026-12-07): one request cannot become a stream of emails.
COOLDOWN: Final = timedelta(minutes=5)


class InvalidInvitation(DomainError):
    """The invitation does not exist, was used, was replaced by a newer one or has expired.

    One error for all of them, so a token holder cannot tell which."""


class InvitationRefused(DomainError):
    """A community cannot invite this address now: another inviter's invitation is open, or its
    own was sent a moment ago."""


def check_may_replace(open_one: Invitation | None, new: Invitation, now: datetime) -> None:
    """A community's administrator never retires another inviter's open invitation and waits out
    `COOLDOWN` before inviting the same address again; the platform may replace any. An expired
    invitation holds nothing. One message for both refusals, so it tells nothing about who
    holds the address."""
    if new.origin is None or open_one is None or open_one.expires_at <= now:
        return
    if open_one.origin != new.origin or now < open_one.created_at + COOLDOWN:
        raise InvitationRefused("That address cannot be invited right now; try again later")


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
    # The community whose administrator invited; `None` is the platform, who may replace any.
    origin: UUID | None = None

    @classmethod
    def issue(
        cls,
        *,
        id: InvitationId,
        email: Email,
        full_name: str,
        now: datetime,
        origin: UUID | None = None,
    ) -> Invitation:
        name = normalize_full_name(full_name)
        check_full_name(name)  # a name of only whitespace is refused here, not by the database
        return cls(
            id=id,
            email=email,
            full_name=name,
            created_at=now,
            expires_at=now + VALIDITY,
            origin=origin,
        )

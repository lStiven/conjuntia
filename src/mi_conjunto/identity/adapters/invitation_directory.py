"""What another module needs to email an invitation: who to write to and the link to open.

The link carries the token in the URL fragment (`#token=`), which a browser never sends to a
server, so it stays out of access logs and `Referer` headers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.adapters.postgres import PostgresInvitations
from mi_conjunto.identity.domain.invitation import InvitationId


@dataclass(frozen=True, slots=True)
class PendingInvitation:
    email: str
    full_name: str
    activation_url: str
    expires_at: datetime


class InvitationDirectory:
    def __init__(self, tokens: InvitationTokens, web_base_url: str) -> None:
        self._tokens = tokens
        self._base = web_base_url.rstrip("/")

    def pending(
        self, session: Session, invitation_id: UUID, at: datetime
    ) -> PendingInvitation | None:
        """The invitation if it can still be used (not used, replaced or expired)."""
        invitation = PostgresInvitations(session).get_open(InvitationId(invitation_id), at)
        if invitation is None:
            return None
        token = self._tokens.issue(invitation.id)
        return PendingInvitation(
            email=str(invitation.email),
            full_name=invitation.full_name,
            activation_url=f"{self._base}/activate#token={token}",
            expires_at=invitation.expires_at,
        )

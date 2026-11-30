"""The token in an invitation's link: stateless, so nothing secret rests in the database.

`<invitation id>.<HMAC-SHA256 of the id under INVITATION_SECRET>`. Whoever lacks the key cannot
make a token for an invitation they know the id of; whoever has the token learns nothing the
database does not already protect. Rotating the key invalidates the invitations still open.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import dataclass, field
from uuid import UUID

from mi_conjunto.identity.domain.invitation import InvalidInvitation, InvitationId

_CONTEXT = b"mi-conjunto/invitation/v1:"


def _mac(key: bytes, invitation_id: UUID) -> str:
    digest = hmac.new(key, _CONTEXT + invitation_id.bytes, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True, slots=True)
class InvitationTokens:
    key: bytes = field(repr=False)  # the signing key never shows in a repr or a traceback

    @classmethod
    def from_secret(cls, secret: str) -> InvitationTokens:
        return cls(secret.encode())

    def issue(self, invitation_id: InvitationId) -> str:
        return f"{invitation_id.hex}.{_mac(self.key, invitation_id)}"

    def read(self, token: str) -> InvitationId:
        """Raises `InvalidInvitation` for anything that is not a token this key issued."""
        raw_id, dot, mac = token.partition(".")
        try:
            invitation_id = UUID(hex=raw_id)
        except ValueError:
            raise InvalidInvitation("This invitation is not valid") from None
        if not dot or raw_id != invitation_id.hex:
            raise InvalidInvitation("This invitation is not valid")
        expected = _mac(self.key, invitation_id)
        # Compared as text: a lone surrogate cannot be encoded, and is simply not our token.
        if not mac.isascii() or not hmac.compare_digest(mac.encode(), expected.encode()):
            raise InvalidInvitation("This invitation is not valid")
        return InvitationId(invitation_id)

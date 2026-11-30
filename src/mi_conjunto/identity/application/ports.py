"""Ports of identity: what its use cases need from the outside world."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.invitation import Invitation, InvitationId
from mi_conjunto.identity.domain.login_policy import RecentFailures
from mi_conjunto.identity.domain.refresh_token import SessionId, StoredRefreshToken


class AccountRepository(Protocol):
    def add(self, account: Account) -> bool:
        """False when the email is taken; the database decides atomically."""
        ...

    def get(self, account_id: AccountId) -> Account | None: ...

    def get_by_email(self, email: Email) -> Account | None: ...

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str | None, password: str) -> bool:
        """With no hash (unknown email) it still does the work of a real check and says
        False, so the response time does not reveal which emails have an account."""
        ...

    def needs_rehash(self, password_hash: str) -> bool: ...


class AccessTokens(Protocol):
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken: ...

    def read(self, token: str, now: datetime) -> AccountId:
        """Raises InvalidToken."""
        ...


class LoginAttempts(Protocol):
    def recent_failures(self, email: Email, ip: str, since: datetime) -> RecentFailures: ...

    def record_failure(self, email: Email, ip: str, at: datetime) -> None: ...


class PlatformAdministrators(Protocol):
    def grant(self, account_id: AccountId, at: datetime) -> bool:
        """False when a grant is already open."""
        ...

    def is_active(self, account_id: AccountId, at: datetime) -> bool: ...


class LoginAttemptsPurge(Protocol):
    def delete_before(self, instant: datetime) -> int:
        """Delete the failed attempts older than `instant`; returns how many."""
        ...


class Invitations(Protocol):
    def replace_open(self, invitation: Invitation, at: datetime) -> None:
        """Save `invitation` and retire any still-open one for the same email, atomically:
        concurrent invitations to one address leave exactly one open."""
        ...

    def consume(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        """Mark the invitation used if it is open (not used, not replaced, not expired) and
        return it; `None` otherwise. The database decides, so two simultaneous uses of one
        invitation have a single winner."""
        ...

    def get_open(self, invitation_id: InvitationId, at: datetime) -> Invitation | None: ...


class InvitationEmailQueue(Protocol):
    def enqueue(self, invitation_id: InvitationId, now: datetime) -> None:
        """Queue the email in the caller's transaction, so it exists only if the invitation
        does."""
        ...


class RefreshTokens(Protocol):
    def add(
        self,
        *,
        token_id: UUID,
        family_id: SessionId,
        account_id: AccountId,
        digest: str,
        family_started_at: datetime,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None: ...

    def find(self, digest: str) -> StoredRefreshToken | None: ...

    def lock_family(self, family_id: SessionId) -> None:
        """Wait for any other request renewing or revoking this session, and keep others out
        until the transaction ends: a renewal and a revocation of one session take turns, so a
        revocation never misses the token a renewal is issuing."""
        ...

    def mark_used(self, token_id: UUID, at: datetime) -> bool:
        """Replace the token: `True` for the single caller that finds it unused and not
        revoked; `False` for anyone else, however simultaneous."""
        ...

    def revoke_family(self, family_id: SessionId, at: datetime) -> None: ...


class RefreshTokenCodec(Protocol):
    def generate(self) -> str:
        """A new unguessable token."""
        ...

    def digest(self, token: str) -> str:
        """What is stored instead of the token."""
        ...

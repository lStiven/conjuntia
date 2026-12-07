"""Ports of identity: what its use cases need from the outside world."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.invitation import Invitation, InvitationId
from mi_conjunto.identity.domain.login_policy import RecentFailures


class AccountRepository(Protocol):
    def add(self, account: Account) -> bool:
        """False when the email is taken; the database decides atomically."""
        ...

    def get(self, account_id: AccountId) -> Account | None: ...

    def get_by_email(self, email: Email) -> Account | None: ...

    def lock_address(self, email: Email) -> None:
        """Until the transaction ends, work on that address takes turns (see the adapter)."""
        ...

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


class RefreshTokensPurge(Protocol):
    def delete_families_expired_before(self, instant: datetime) -> int:
        """Delete every token of the sessions whose 30-day limit passed before `instant`;
        returns how many tokens."""
        ...


class Invitations(Protocol):
    def replace_open(self, invitation: Invitation, at: datetime) -> None:
        """Save `invitation` and retire any still-open one for the same email, atomically:
        concurrent invitations to one address leave exactly one open. Raises
        `InvitationRefused` when `check_may_replace` says a community may not."""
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

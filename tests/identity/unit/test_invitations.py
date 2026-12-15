"""Invitations (H2): what a request cannot show, with fake ports.

Inviting, replacing, expiring, activating once and the refusals are checked through the
API and PostgreSQL in tests/identity/integration.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.identity.adapters.invitation_tokens import InvitationTokens
from mi_conjunto.identity.application.activate import ActivateCommand, ActivateInvitation
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.identity.application.open_account import EmailAlreadyRegistered
from mi_conjunto.identity.domain.account import Account, AccountId, Email, InvalidAccount
from mi_conjunto.identity.domain.invitation import (
    COOLDOWN,
    InvalidInvitation,
    Invitation,
    InvitationId,
    InvitationRefused,
    check_may_replace,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
PASSWORD = "correct horse battery staple"


class FakeAccounts:
    def __init__(self) -> None:
        self.by_email: dict[Email, Account] = {}

    def add(self, account: Account) -> bool:
        if account.email in self.by_email:
            return False
        self.by_email[account.email] = account
        return True

    def get(self, account_id: AccountId) -> Account | None:
        return next((a for a in self.by_email.values() if a.id == account_id), None)

    def get_by_email(self, email: Email) -> Account | None:
        return self.by_email.get(email)

    def lock_address(self, email: Email) -> None: ...

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None: ...


class FakeInvitations:
    def __init__(self) -> None:
        self.open: dict[InvitationId, Invitation] = {}

    def replace_open(self, invitation: Invitation, at: datetime) -> None:
        for other in list(self.open.values()):
            if other.email == invitation.email:
                del self.open[other.id]
        self.open[invitation.id] = invitation

    def consume(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        invitation = self.open.get(invitation_id)
        if invitation is None or invitation.expires_at <= at:
            return None
        del self.open[invitation_id]
        return invitation

    def get_open(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        invitation = self.open.get(invitation_id)
        return invitation if invitation and invitation.expires_at > at else None


class FakeQueue:
    def enqueue(self, invitation_id: InvitationId, now: datetime) -> None: ...


class FakeEvents:
    def publish(self, event: object) -> None: ...


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"v2:{password}"

    def verify(self, password_hash: str | None, password: str) -> bool:
        return password_hash == f"v2:{password}"

    def needs_rehash(self, password_hash: str) -> bool:
        return False


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(NOW)


@pytest.fixture
def accounts() -> FakeAccounts:
    return FakeAccounts()


@pytest.fixture
def invitations() -> FakeInvitations:
    return FakeInvitations()


@pytest.fixture
def invite(accounts: FakeAccounts, invitations: FakeInvitations, clock: ManualClock) -> Invite:
    return Invite(accounts, invitations, FakeQueue(), clock)


def test_an_invalid_email_is_refused(invite: Invite) -> None:
    with pytest.raises(InvalidAccount):
        invite(InviteCommand("not-an-email", "Bea Ruiz"))


def test_an_address_with_an_account_is_refused_before_the_costly_hash(
    invite: Invite,
    accounts: FakeAccounts,
    invitations: FakeInvitations,
    clock: ManualClock,
) -> None:
    class ForbiddenHasher(FakeHasher):
        def hash(self, password: str) -> str:
            raise AssertionError("argon2 must not run for an address that has an account")

    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))
    accounts.add(
        Account.open(
            id=AccountId(uuid4()),
            email=invitation.email,
            full_name="Bea Ruiz",
            password_hash="x",
            now=NOW,
        )
    )

    with pytest.raises(EmailAlreadyRegistered):
        ActivateInvitation(invitations, accounts, ForbiddenHasher(), clock, FakeEvents())(
            ActivateCommand(invitation.id, PASSWORD)
        )


# --- The token in the link ---

KEY = "unit-test-key-for-the-invitation-token"


def test_a_token_does_not_hold_the_secret_or_the_email() -> None:
    token = InvitationTokens.from_secret(KEY).issue(InvitationId(uuid4()))
    assert KEY not in token
    assert "@" not in token


@pytest.mark.parametrize(
    "mangle",
    [
        lambda token: token[:-1] + ("A" if token[-1] != "A" else "B"),  # one character off
        lambda token: token.split(".")[0],  # no signature
        lambda token: "." + token.split(".")[1],  # no id
        lambda token: token.upper(),
        lambda token: "",
        lambda token: "not-a-token",
    ],
    ids=["tampered", "unsigned", "no-id", "upper", "empty", "garbage"],
)
def test_anything_but_an_issued_token_is_invalid(mangle: object) -> None:
    tokens = InvitationTokens.from_secret(KEY)
    token = tokens.issue(InvitationId(uuid4()))
    with pytest.raises(InvalidInvitation):
        tokens.read(mangle(token))  # type: ignore[operator]  # a parametrized str -> str


def test_the_signing_key_never_shows_in_a_repr() -> None:
    assert KEY not in repr(InvitationTokens.from_secret(KEY))


def _invitation(origin: UUID | None, at: datetime) -> Invitation:
    return Invitation.issue(
        id=InvitationId(uuid4()),
        email=Email("bea@example.com"),
        full_name="Bea Ruiz",
        now=at,
        origin=origin,
    )


COMMUNITY = uuid4()


def test_a_community_waits_out_the_cooldown_before_inviting_again() -> None:
    first = _invitation(COMMUNITY, NOW)
    with pytest.raises(InvitationRefused):
        check_may_replace(first, _invitation(COMMUNITY, NOW), NOW + COOLDOWN - timedelta(seconds=1))
    check_may_replace(first, _invitation(COMMUNITY, NOW), NOW + COOLDOWN)  # boundary: allowed

"""Invitations (H2): invite, activate and the stateless token, with fake ports."""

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
    VALIDITY,
    InvalidInvitation,
    Invitation,
    InvitationActivated,
    InvitationId,
    InvitationRefused,
    check_may_replace,
)
from mi_conjunto.identity.domain.password import WeakPassword
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
PASSWORD = "correct horse battery staple"


class FakeAccounts:
    def __init__(self) -> None:
        self.by_email: dict[Email, Account] = {}
        self.locked: list[Email] = []

    def add(self, account: Account) -> bool:
        if account.email in self.by_email:
            return False
        self.by_email[account.email] = account
        return True

    def get(self, account_id: AccountId) -> Account | None:
        return next((a for a in self.by_email.values() if a.id == account_id), None)

    def get_by_email(self, email: Email) -> Account | None:
        return self.by_email.get(email)

    def lock_address(self, email: Email) -> None:
        self.locked.append(email)

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None: ...


class FakeInvitations:
    def __init__(self) -> None:
        self.open: dict[InvitationId, Invitation] = {}
        self.used: set[InvitationId] = set()
        self.superseded: set[InvitationId] = set()
        self.accounts: FakeAccounts | None = None  # set to check the lock comes first

    def replace_open(self, invitation: Invitation, at: datetime) -> None:
        for other in list(self.open.values()):
            if other.email == invitation.email:
                self.superseded.add(other.id)
                del self.open[other.id]
        self.open[invitation.id] = invitation

    def consume(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        invitation = self.open.get(invitation_id)
        if invitation is not None and self.accounts is not None:
            assert invitation.email in self.accounts.locked, "consumed before the address lock"
        if invitation is None or invitation.expires_at <= at:
            return None
        del self.open[invitation_id]
        self.used.add(invitation_id)
        return invitation

    def get_open(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        invitation = self.open.get(invitation_id)
        return invitation if invitation and invitation.expires_at > at else None


class FakeQueue:
    def __init__(self) -> None:
        self.queued: list[InvitationId] = []

    def enqueue(self, invitation_id: InvitationId, now: datetime) -> None:
        self.queued.append(invitation_id)


class FakeEvents:
    def __init__(self) -> None:
        self.published: list[object] = []

    def publish(self, event: object) -> None:
        self.published.append(event)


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
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def events() -> FakeEvents:
    return FakeEvents()


@pytest.fixture
def invite(
    accounts: FakeAccounts, invitations: FakeInvitations, queue: FakeQueue, clock: ManualClock
) -> Invite:
    return Invite(accounts, invitations, queue, clock)


@pytest.fixture
def activate(
    accounts: FakeAccounts, invitations: FakeInvitations, clock: ManualClock, events: FakeEvents
) -> ActivateInvitation:
    invitations.accounts = accounts
    return ActivateInvitation(invitations, accounts, FakeHasher(), clock, events)


def test_an_invitation_lasts_72_hours_and_queues_its_email(
    invite: Invite, queue: FakeQueue
) -> None:
    invitation = invite(InviteCommand("  Bea@Example.com ", "Bea   Ruiz"))

    assert timedelta(hours=72) == VALIDITY
    assert invitation.expires_at == NOW + timedelta(hours=72)
    assert str(invitation.email) == "bea@example.com"
    assert invitation.full_name == "Bea Ruiz"
    assert queue.queued == [invitation.id]


def test_inviting_an_address_with_an_account_is_refused_and_queues_nothing(
    invite: Invite, accounts: FakeAccounts, queue: FakeQueue
) -> None:
    accounts.add(
        Account.open(
            id=AccountId(uuid4()),
            email=Email("bea@example.com"),
            full_name="Bea Ruiz",
            password_hash="x",
            now=NOW,
        )
    )
    with pytest.raises(EmailAlreadyRegistered):
        invite(InviteCommand("bea@example.com", "Bea Ruiz"))
    assert queue.queued == []


def test_an_invalid_email_is_refused(invite: Invite) -> None:
    with pytest.raises(InvalidAccount):
        invite(InviteCommand("not-an-email", "Bea Ruiz"))


def test_a_new_invitation_replaces_the_open_one(
    invite: Invite, invitations: FakeInvitations
) -> None:
    first = invite(InviteCommand("bea@example.com", "Bea Ruiz"))
    second = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    assert list(invitations.open) == [second.id]
    assert invitations.superseded == {first.id}


def test_activating_opens_the_account_with_the_invited_data(
    invite: Invite, activate: ActivateInvitation, accounts: FakeAccounts
) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    account = activate(ActivateCommand(invitation.id, PASSWORD))

    assert (str(account.email), account.full_name) == ("bea@example.com", "Bea Ruiz")
    assert account.password_hash == f"v2:{PASSWORD}"
    assert accounts.get_by_email(Email("bea@example.com")) == account


def test_an_invitation_works_once(invite: Invite, activate: ActivateInvitation) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))
    activate(ActivateCommand(invitation.id, PASSWORD))

    with pytest.raises(InvalidInvitation):
        activate(ActivateCommand(invitation.id, PASSWORD))


def test_a_replaced_invitation_no_longer_works(
    invite: Invite, activate: ActivateInvitation
) -> None:
    old = invite(InviteCommand("bea@example.com", "Bea Ruiz"))
    new = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    with pytest.raises(InvalidInvitation):
        activate(ActivateCommand(old.id, PASSWORD))
    assert activate(ActivateCommand(new.id, PASSWORD)).email == new.email


def test_an_expired_invitation_no_longer_works(
    invite: Invite, activate: ActivateInvitation, clock: ManualClock
) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    clock.advance(VALIDITY)  # the instant it expires

    with pytest.raises(InvalidInvitation):
        activate(ActivateCommand(invitation.id, PASSWORD))


def test_an_unknown_invitation_is_invalid(activate: ActivateInvitation) -> None:
    with pytest.raises(InvalidInvitation):
        activate(ActivateCommand(InvitationId(uuid4()), PASSWORD))


def test_a_weak_password_is_refused_before_touching_the_invitation(
    invite: Invite, activate: ActivateInvitation, invitations: FakeInvitations
) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    with pytest.raises(WeakPassword):
        activate(ActivateCommand(invitation.id, "short"))

    assert invitation.id in invitations.open  # still usable


def test_an_address_that_got_an_account_meanwhile_is_refused(
    invite: Invite, activate: ActivateInvitation, accounts: FakeAccounts
) -> None:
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
        activate(ActivateCommand(invitation.id, PASSWORD))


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


def test_a_token_reads_back_to_its_invitation() -> None:
    tokens = InvitationTokens.from_secret(KEY)
    invitation_id = InvitationId(uuid4())

    assert tokens.read(tokens.issue(invitation_id)) == invitation_id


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


def test_a_token_of_another_key_is_invalid() -> None:
    invitation_id = InvitationId(uuid4())
    token = InvitationTokens.from_secret(KEY).issue(invitation_id)
    with pytest.raises(InvalidInvitation):
        InvitationTokens.from_secret(KEY + "-rotated").read(token)


def test_the_token_of_one_invitation_does_not_open_another() -> None:
    tokens = InvitationTokens.from_secret(KEY)
    id_a, id_b = InvitationId(uuid4()), InvitationId(uuid4())
    signature_of_a = tokens.issue(id_a).split(".")[1]
    with pytest.raises(InvalidInvitation):
        tokens.read(f"{id_b.hex}.{signature_of_a}")


def test_an_uppercase_or_dashed_id_is_not_accepted() -> None:
    tokens = InvitationTokens.from_secret(KEY)
    invitation_id = InvitationId(UUID(int=7))
    signature = tokens.issue(invitation_id).split(".")[1]
    with pytest.raises(InvalidInvitation):
        tokens.read(f"{invitation_id}.{signature}")  # dashes: not the canonical form


def test_invitation_issue_normalizes_the_name() -> None:
    invitation = Invitation.issue(
        id=InvitationId(uuid4()), email=Email("a@b.co"), full_name=" A   B ", now=NOW
    )
    assert invitation.full_name == "A B"


def test_a_name_of_only_whitespace_is_refused(invite: Invite) -> None:
    with pytest.raises(InvalidAccount):
        invite(InviteCommand("bea@example.com", "   "))


def test_a_token_with_a_lone_surrogate_is_invalid_not_an_error() -> None:
    tokens = InvitationTokens.from_secret(KEY)
    with pytest.raises(InvalidInvitation):
        tokens.read(f"{uuid4().hex}.\ud800")


def test_the_signing_key_never_shows_in_a_repr() -> None:
    assert KEY not in repr(InvitationTokens.from_secret(KEY))


def test_activating_publishes_the_account_that_opened_for_that_address(
    invite: Invite, activate: ActivateInvitation, events: FakeEvents
) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    account = activate(ActivateCommand(invitation.id, PASSWORD))

    assert events.published == [InvitationActivated(account.id, account.email)]


def test_a_refused_activation_publishes_nothing(
    activate: ActivateInvitation, events: FakeEvents
) -> None:
    with pytest.raises(InvalidInvitation):
        activate(ActivateCommand(InvitationId(uuid4()), PASSWORD))

    assert events.published == []


def test_activating_takes_the_address_lock_before_it_opens_the_account(
    invite: Invite, activate: ActivateInvitation, accounts: FakeAccounts
) -> None:
    invitation = invite(InviteCommand("bea@example.com", "Bea Ruiz"))

    activate(ActivateCommand(invitation.id, PASSWORD))

    assert accounts.locked == [invitation.email]


def _invitation(origin: UUID | None, at: datetime) -> Invitation:
    return Invitation.issue(
        id=InvitationId(uuid4()),
        email=Email("bea@example.com"),
        full_name="Bea Ruiz",
        now=at,
        origin=origin,
    )


COMMUNITY_A, COMMUNITY_B = uuid4(), uuid4()


def test_a_community_may_not_replace_another_inviters_open_invitation() -> None:
    later = NOW + COOLDOWN + timedelta(minutes=1)
    for held in (None, COMMUNITY_B):  # the platform's, or another community's
        with pytest.raises(InvitationRefused):
            check_may_replace(_invitation(held, NOW), _invitation(COMMUNITY_A, later), later)


def test_a_community_waits_out_the_cooldown_before_inviting_again() -> None:
    first = _invitation(COMMUNITY_A, NOW)
    with pytest.raises(InvitationRefused):
        check_may_replace(
            first, _invitation(COMMUNITY_A, NOW), NOW + COOLDOWN - timedelta(seconds=1)
        )
    check_may_replace(first, _invitation(COMMUNITY_A, NOW), NOW + COOLDOWN)  # boundary: allowed


def test_the_platform_replaces_any_and_nothing_expired_or_absent_holds_an_address() -> None:
    check_may_replace(_invitation(COMMUNITY_A, NOW), _invitation(None, NOW), NOW)
    check_may_replace(None, _invitation(COMMUNITY_A, NOW), NOW)
    expired_at = NOW + VALIDITY
    check_may_replace(
        _invitation(COMMUNITY_B, NOW), _invitation(COMMUNITY_A, expired_at), expired_at
    )

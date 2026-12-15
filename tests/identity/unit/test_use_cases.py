"""Identity's use cases with fake ports and a manual clock."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.identity.application.authenticate import (
    AccountNotFound,
    GrantPlatformAdministrator,
)
from mi_conjunto.identity.application.login import Login, LoginRejected, LoginRejection
from mi_conjunto.identity.application.open_account import (
    EmailAlreadyRegistered,
    OpenAccount,
    OpenAccountCommand,
)
from mi_conjunto.identity.application.sessions import Session
from mi_conjunto.identity.domain.access_token import AccessToken, InvalidToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.login_policy import (
    RecentFailures,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
PASSWORD = "correct horse battery staple"
IP = "203.0.113.7"


class FakeAccounts:
    def __init__(self) -> None:
        self.by_id: dict[AccountId, Account] = {}

    def add(self, account: Account) -> bool:
        if self.get_by_email(account.email):
            return False
        self.by_id[account.id] = account
        return True

    def get(self, account_id: AccountId) -> Account | None:
        return self.by_id.get(account_id)

    def get_by_email(self, email: Email) -> Account | None:
        return next((a for a in self.by_id.values() if a.email == email), None)

    def lock_address(self, email: Email) -> None:
        """Nothing runs concurrently in a unit test, so there is nothing to take turns on."""

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None:
        self.by_id[account_id] = replace(self.by_id[account_id], password_hash=password_hash)

    def disable(self, account_id: AccountId, at: datetime) -> None:
        self.by_id[account_id] = replace(self.by_id[account_id], disabled_at=at)


class FakeHasher:
    """'v2:' hashes are current; anything else asks for a rehash."""

    def __init__(self) -> None:
        self.verified_without_hash = 0

    def hash(self, password: str) -> str:
        return f"v2:{password}"

    def verify(self, password_hash: str | None, password: str) -> bool:
        if password_hash is None:
            self.verified_without_hash += 1
            return False
        return password_hash.split(":", 1)[1] == password

    def needs_rehash(self, password_hash: str) -> bool:
        return not password_hash.startswith("v2:")


class FakeTokens:
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        return AccessToken(f"token-for:{account_id}", now + timedelta(minutes=15))

    def read(self, token: str, now: datetime) -> AccountId:
        prefix, _, account_id = token.partition(":")
        if prefix != "token-for":
            raise InvalidToken("not ours")
        return AccountId(UUID(account_id))


class FakeAttempts:
    def __init__(self) -> None:
        self.failures: list[tuple[Email, str, datetime]] = []

    def recent_failures(self, email: Email, ip: str, since: datetime) -> RecentFailures:
        recent = [(e, i) for e, i, at in self.failures if at >= since]
        return RecentFailures(
            by_email=sum(e == email for e, _ in recent), by_ip=sum(i == ip for _, i in recent)
        )

    def record_failure(self, email: Email, ip: str, at: datetime) -> None:
        self.failures.append((email, ip, at))


class FakeAdministrators:
    def __init__(self) -> None:
        self.grants: dict[AccountId, datetime] = {}

    def grant(self, account_id: AccountId, at: datetime) -> bool:
        if account_id in self.grants:
            return False
        self.grants[account_id] = at
        return True

    def is_active(self, account_id: AccountId, at: datetime) -> bool:
        return account_id in self.grants and self.grants[account_id] <= at


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(NOW)


@pytest.fixture
def accounts() -> FakeAccounts:
    return FakeAccounts()


@pytest.fixture
def hasher() -> FakeHasher:
    return FakeHasher()


@pytest.fixture
def attempts() -> FakeAttempts:
    return FakeAttempts()


@pytest.fixture
def ana(accounts: FakeAccounts, hasher: FakeHasher, clock: ManualClock) -> Account:
    return OpenAccount(accounts, hasher, clock)(
        OpenAccountCommand(email="Ana@Example.com", full_name="Ana Gómez", password=PASSWORD)
    )


@pytest.fixture
def login(
    accounts: FakeAccounts, hasher: FakeHasher, attempts: FakeAttempts, clock: ManualClock
) -> Login:
    def start_session(account_id: AccountId) -> Session:
        access = FakeTokens().issue(account_id, clock.now())
        return Session(account_id, access, f"refresh-for:{account_id}", clock.now())

    return Login(accounts, hasher, start_session, attempts, clock)


def test_one_account_per_email(
    ana: Account, accounts: FakeAccounts, hasher: FakeHasher, clock: ManualClock
) -> None:
    with pytest.raises(EmailAlreadyRegistered):
        OpenAccount(accounts, hasher, clock)(
            OpenAccountCommand(email="ANA@example.com", full_name="Otra Ana", password=PASSWORD)
        )


def test_an_unknown_email_gets_the_same_answer_and_the_same_work(
    login: Login, hasher: FakeHasher
) -> None:
    outcome = login("nobody@example.com", PASSWORD, IP)
    assert outcome == LoginRejected(LoginRejection.INVALID_CREDENTIALS)
    assert hasher.verified_without_hash == 1


def test_an_old_hash_is_upgraded_on_login(
    ana: Account, accounts: FakeAccounts, login: Login
) -> None:
    accounts.update_password_hash(ana.id, f"v1:{PASSWORD}")
    login("ana@example.com", PASSWORD, IP)
    assert accounts.by_id[ana.id].password_hash == f"v2:{PASSWORD}"


def test_granting_to_an_unknown_account_fails(accounts: FakeAccounts, clock: ManualClock) -> None:
    with pytest.raises(AccountNotFound):
        GrantPlatformAdministrator(accounts, FakeAdministrators(), clock)(AccountId(uuid4()))

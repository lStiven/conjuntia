"""Browser sessions: a family of refresh tokens, each replaced on use, with fake ports."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.identity.application.purge_login_attempts import (
    RETENTION,
    PurgeLoginAttempts,
)
from mi_conjunto.identity.application.sessions import (
    EndSession,
    RefreshRejected,
    RefreshSession,
    Renewed,
    StartSession,
)
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.refresh_token import (
    FAMILY_LIFETIME,
    GRACE,
    TOKEN_LIFETIME,
    SessionId,
    StoredRefreshToken,
    expiry,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


class FakeAccounts:
    def __init__(self, *accounts: Account) -> None:
        self.by_id = {a.id: a for a in accounts}

    def get(self, account_id: AccountId) -> Account | None:
        return self.by_id.get(account_id)

    def add(self, account: Account) -> bool:
        raise NotImplementedError

    def get_by_email(self, email: Email) -> Account | None:
        raise NotImplementedError

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None:
        raise NotImplementedError


class FakeAccessTokens:
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        return AccessToken(f"access-for:{account_id}", now + timedelta(minutes=15))


class FakeCodec:
    def __init__(self) -> None:
        self.count = 0

    def generate(self) -> str:
        self.count += 1
        return f"token-{self.count}"

    def digest(self, token: str) -> str:
        return f"digest:{token}"


class FakeRefreshTokens:
    def __init__(self) -> None:
        self.rows: dict[str, StoredRefreshToken] = {}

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
    ) -> None:
        self.rows[digest] = StoredRefreshToken(
            id=token_id,
            family_id=family_id,
            account_id=account_id,
            family_started_at=family_started_at,
            expires_at=expires_at,
            used_at=None,
            revoked_at=None,
        )

    def find(self, digest: str) -> StoredRefreshToken | None:
        return self.rows.get(digest)

    def lock_family(self, family_id: SessionId) -> None:
        """Nothing to wait for: a fake has no concurrent requests."""

    def mark_used(self, token_id: UUID, at: datetime) -> bool:
        for digest, row in self.rows.items():
            if row.id == token_id and row.used_at is None and row.revoked_at is None:
                self.rows[digest] = replace(row, used_at=at)
                return True
        return False

    def revoke_family(self, family_id: SessionId, at: datetime) -> None:
        for digest, row in self.rows.items():
            if row.family_id == family_id and row.revoked_at is None:
                self.rows[digest] = replace(row, revoked_at=at)

    def alive_in(self, family_id: SessionId) -> int:
        return sum(
            1 for r in self.rows.values() if r.family_id == family_id and r.revoked_at is None
        )


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(NOW)


@pytest.fixture
def ana() -> Account:
    return Account.open(
        id=AccountId(uuid4()),
        email=Email("ana@example.com"),
        full_name="Ana Gómez",
        password_hash="x",
        now=NOW,
    )


@pytest.fixture
def accounts(ana: Account) -> FakeAccounts:
    return FakeAccounts(ana)


@pytest.fixture
def store() -> FakeRefreshTokens:
    return FakeRefreshTokens()


@pytest.fixture
def codec() -> FakeCodec:
    return FakeCodec()


@pytest.fixture
def start(store: FakeRefreshTokens, codec: FakeCodec, clock: ManualClock) -> StartSession:
    return StartSession(store, codec, clock)


@pytest.fixture
def refresh(
    accounts: FakeAccounts, store: FakeRefreshTokens, codec: FakeCodec, clock: ManualClock
) -> RefreshSession:
    return RefreshSession(accounts, FakeAccessTokens(), store, codec, clock)


def test_the_expiry_is_7_days_but_never_past_30_from_the_login() -> None:
    assert expiry(NOW, NOW) == NOW + TOKEN_LIFETIME
    late = NOW + timedelta(days=28)
    assert expiry(late, NOW) == NOW + FAMILY_LIFETIME  # 28 + 7 would pass the cap


def test_logging_in_starts_a_session_valid_for_7_days(
    start: StartSession, ana: Account, store: FakeRefreshTokens
) -> None:
    issued = start(ana.id)

    assert issued.expires_at == NOW + TOKEN_LIFETIME
    stored = store.rows[f"digest:{issued.value}"]
    assert stored.account_id == ana.id
    assert stored.used_at is None


def test_the_store_never_holds_the_token_itself(
    start: StartSession, ana: Account, store: FakeRefreshTokens
) -> None:
    issued = start(ana.id)
    assert issued.value not in store.rows


def test_a_refresh_replaces_the_token_and_issues_an_access_token(
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    first = start(ana.id)
    clock.advance(timedelta(days=1))

    outcome = refresh(first.value)

    assert isinstance(outcome, Renewed)
    assert outcome.access.value == f"access-for:{ana.id}"
    assert outcome.refresh.value != first.value
    assert store.rows[f"digest:{first.value}"].used_at == clock.now()
    # The new token belongs to the same session and its expiry restarts at 7 days.
    new = store.rows[f"digest:{outcome.refresh.value}"]
    assert new.family_id == store.rows[f"digest:{first.value}"].family_id
    assert outcome.refresh.expires_at == clock.now() + TOKEN_LIFETIME


def test_a_session_never_outlives_30_days_however_often_it_is_renewed(
    start: StartSession, refresh: RefreshSession, ana: Account, clock: ManualClock
) -> None:
    token = start(ana.id).value
    for _ in range(4):  # a refresh every 6 days
        clock.advance(timedelta(days=6))
        outcome = refresh(token)
        assert isinstance(outcome, Renewed)
        token = outcome.refresh.value
    assert outcome.refresh.expires_at == NOW + FAMILY_LIFETIME  # day 24 + 7 is capped at 30

    clock.advance(timedelta(days=6))  # day 30: the cap
    assert refresh(token) == RefreshRejected()


def test_an_expired_token_is_refused(
    start: StartSession, refresh: RefreshSession, ana: Account, clock: ManualClock
) -> None:
    token = start(ana.id).value
    clock.advance(TOKEN_LIFETIME)  # the instant it expires
    assert refresh(token) == RefreshRejected()


@pytest.mark.parametrize("token", ["", "unknown", "digest:token-1"])
def test_an_unknown_token_is_refused(refresh: RefreshSession, token: str) -> None:
    assert refresh(token) == RefreshRejected()


def test_a_replaced_token_used_again_later_revokes_the_whole_session(
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    stolen = start(ana.id).value
    clock.advance(timedelta(hours=1))
    legitimate = refresh(stolen)
    assert isinstance(legitimate, Renewed)
    family = store.rows[f"digest:{stolen}"].family_id

    clock.advance(GRACE)  # no longer a double click
    assert refresh(stolen) == RefreshRejected()

    # The thief's copy killed the session, including the token the owner holds.
    assert store.alive_in(family) == 0
    assert refresh(legitimate.refresh.value) == RefreshRejected()


def test_a_replaced_token_used_again_within_the_grace_is_refused_without_revoking(
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    first = start(ana.id).value
    clock.advance(timedelta(hours=1))
    renewed = refresh(first)
    assert isinstance(renewed, Renewed)

    clock.advance(GRACE - timedelta(seconds=1))  # the other tab, a moment later
    assert refresh(first) == RefreshRejected()

    assert isinstance(refresh(renewed.refresh.value), Renewed)  # the session lives


def test_a_disabled_account_loses_its_session(
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    accounts: FakeAccounts,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    token = start(ana.id).value
    accounts.by_id[ana.id] = replace(ana, disabled_at=clock.now())

    assert refresh(token) == RefreshRejected()
    assert store.alive_in(store.rows[f"digest:{token}"].family_id) == 0


def test_ending_a_session_revokes_every_token_of_it(
    codec: FakeCodec,
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    first = start(ana.id).value
    renewed = refresh(first)
    assert isinstance(renewed, Renewed)

    EndSession(store, codec, clock)(renewed.refresh.value)

    assert refresh(renewed.refresh.value) == RefreshRejected()
    assert store.alive_in(store.rows[f"digest:{first}"].family_id) == 0


def test_ending_an_unknown_session_does_nothing(
    codec: FakeCodec, store: FakeRefreshTokens, clock: ManualClock
) -> None:
    EndSession(store, codec, clock)("never-issued")


# --- Clean-up of failed logins ---


class FakePurge:
    def __init__(self) -> None:
        self.before: datetime | None = None

    def delete_before(self, instant: datetime) -> int:
        self.before = instant
        return 3


def test_failed_logins_older_than_a_day_are_deleted(clock: ManualClock) -> None:
    purge = FakePurge()

    deleted = PurgeLoginAttempts(purge, clock)()

    assert deleted == 3
    assert purge.before == NOW - RETENTION
    assert timedelta(hours=24) == RETENTION


def test_a_replaced_token_presented_after_its_own_expiry_still_ends_the_session(
    start: StartSession,
    refresh: RefreshSession,
    ana: Account,
    store: FakeRefreshTokens,
    clock: ManualClock,
) -> None:
    copied = start(ana.id).value
    renewed = refresh(copied)
    assert isinstance(renewed, Renewed)

    clock.advance(TOKEN_LIFETIME + timedelta(days=1))  # the copy is long expired
    assert refresh(copied) == RefreshRejected()

    assert store.alive_in(store.rows[f"digest:{copied}"].family_id) == 0

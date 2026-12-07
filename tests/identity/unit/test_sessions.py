"""Sessions with fake ports: when a refresh token rotates, is refused or revokes its family."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.identity.application.sessions import (
    EndSession,
    RefreshSession,
    Session,
    SessionRejected,
    StartSession,
)
from mi_conjunto.identity.domain.access_token import AccessToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.session import (
    IDLE_LIFETIME,
    MAX_LIFETIME,
    REUSE_GRACE,
    RefreshRecord,
    Reject,
    RevokeFamily,
    Rotate,
    on_refresh,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def record(**changes: object) -> RefreshRecord:
    base = RefreshRecord(
        uuid4(), uuid4(), AccountId(uuid4()), NOW, NOW + IDLE_LIFETIME, NOW + MAX_LIFETIME
    )
    return replace(base, **changes)  # type: ignore[arg-type]  # a helper: any field may change


def test_a_fresh_token_rotates_with_seven_more_days() -> None:
    later = NOW + timedelta(days=3)
    assert on_refresh(record(), later) == Rotate(later + IDLE_LIFETIME)


def test_rotation_never_passes_the_30_days_of_the_login() -> None:
    later = NOW + timedelta(days=27)
    fresh = record(issued_at=later - timedelta(days=1), expires_at=later + timedelta(days=6))
    assert on_refresh(fresh, later) == Rotate(NOW + MAX_LIFETIME)


@pytest.mark.parametrize(
    ("changes", "at"),
    [
        ({}, NOW + IDLE_LIFETIME),  # idle for 7 days
        ({"expires_at": NOW + MAX_LIFETIME}, NOW + MAX_LIFETIME),  # 30 days after the login
        ({"revoked_at": NOW}, NOW + timedelta(minutes=1)),
    ],
)
def test_expired_or_revoked_tokens_are_refused(changes: dict[str, object], at: datetime) -> None:
    assert on_refresh(record(**changes), at) == Reject()


def test_a_rotated_token_still_works_during_the_grace_and_then_revokes_the_family() -> None:
    rotated = record(rotated_at=NOW)
    assert isinstance(on_refresh(rotated, NOW + REUSE_GRACE), Rotate)
    assert on_refresh(rotated, NOW + REUSE_GRACE + timedelta(microseconds=1)) == RevokeFamily()


@dataclass
class FakeStore:
    rows: dict[bytes, RefreshRecord] = field(default_factory=dict)

    def add(self, record: RefreshRecord, token_hash: bytes) -> None:
        assert token_hash not in self.rows
        self.rows[token_hash] = record

    def lock(self, token_hash: bytes) -> RefreshRecord | None:
        return self.rows.get(token_hash)

    def mark_rotated(self, token_id: UUID, at: datetime) -> None:
        for key, row in self.rows.items():
            if row.id == token_id and row.rotated_at is None:
                self.rows[key] = replace(row, rotated_at=at)

    def revoke_family(self, family_id: UUID, at: datetime) -> None:
        for key, row in self.rows.items():
            if row.family_id == family_id and row.revoked_at is None:
                self.rows[key] = replace(row, revoked_at=at)

    def family(self, family_id: UUID) -> list[RefreshRecord]:
        return [row for row in self.rows.values() if row.family_id == family_id]


class Secrets:
    def __init__(self) -> None:
        self.issued = 0

    def new(self) -> str:
        self.issued += 1
        return f"secret-{self.issued}"

    def digest(self, token: str) -> bytes:
        return f"hash:{token}".encode()


class Tokens:
    def issue(self, account_id: AccountId, now: datetime) -> AccessToken:
        return AccessToken(f"access:{account_id}", now + timedelta(minutes=15))

    def read(self, token: str, now: datetime) -> AccountId:
        raise NotImplementedError


class Accounts:
    def __init__(self, *accounts: Account) -> None:
        self.by_id = {account.id: account for account in accounts}

    def add(self, account: Account) -> bool:
        raise NotImplementedError

    def get(self, account_id: AccountId) -> Account | None:
        return self.by_id.get(account_id)

    def get_by_email(self, email: Email) -> Account | None:
        raise NotImplementedError

    def lock_address(self, email: Email) -> None:
        raise NotImplementedError

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None:
        raise NotImplementedError


ANA = Account(AccountId(uuid4()), Email("ana@example.com"), "Ana Gómez", "hash", NOW)


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(NOW)


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


def start(store: FakeStore, clock: ManualClock, secrets: Secrets) -> Session:
    return StartSession(store, secrets, Tokens(), clock)(ANA.id)


def refresh(
    store: FakeStore, clock: ManualClock, secrets: Secrets, *accounts: Account
) -> RefreshSession:
    return RefreshSession(store, secrets, Tokens(), Accounts(*(accounts or (ANA,))), clock)


def test_login_opens_a_family_and_never_stores_the_token(
    store: FakeStore, clock: ManualClock
) -> None:
    secrets = Secrets()
    session = start(store, clock, secrets)
    assert session.access.value == f"access:{ANA.id}"
    assert session.refresh_expires_at == NOW + IDLE_LIFETIME
    [(stored_hash, row)] = store.rows.items()
    assert stored_hash == b"hash:secret-1" and row.account_id == ANA.id


def test_refresh_rotates_within_the_family(store: FakeStore, clock: ManualClock) -> None:
    secrets = Secrets()
    first = start(store, clock, secrets)
    clock.advance(timedelta(hours=1))
    second = refresh(store, clock, secrets)(first.refresh)

    assert isinstance(second, Session) and second.refresh != first.refresh
    old, new = store.rows[b"hash:secret-1"], store.rows[b"hash:secret-2"]
    assert old.rotated_at == clock.now() and new.rotated_at is None
    assert new.family_id == old.family_id
    assert new.expires_at == clock.now() + IDLE_LIFETIME


def test_a_stolen_token_used_after_the_grace_revokes_the_whole_family(
    store: FakeStore, clock: ManualClock
) -> None:
    secrets = Secrets()
    first = start(store, clock, secrets)
    second = refresh(store, clock, secrets)(first.refresh)
    assert isinstance(second, Session)
    clock.advance(REUSE_GRACE + timedelta(seconds=1))

    assert refresh(store, clock, secrets)(first.refresh) == SessionRejected()
    assert all(
        row.revoked_at is not None for row in store.family(store.rows[b"hash:secret-1"].family_id)
    )
    assert refresh(store, clock, secrets)(second.refresh) == SessionRejected()


def test_a_disabled_account_ends_its_sessions(store: FakeStore, clock: ManualClock) -> None:
    secrets = Secrets()
    first = start(store, clock, secrets)
    disabled = replace(ANA, disabled_at=NOW)
    assert refresh(store, clock, secrets, disabled)(first.refresh) == SessionRejected()
    assert store.rows[b"hash:secret-1"].revoked_at == NOW


def test_an_unknown_token_is_refused(store: FakeStore, clock: ManualClock) -> None:
    assert refresh(store, clock, Secrets())("forged") == SessionRejected()


def test_logout_revokes_the_family_and_ignores_unknown_tokens(
    store: FakeStore, clock: ManualClock
) -> None:
    secrets = Secrets()
    first = start(store, clock, secrets)
    EndSession(store, secrets, clock)("forged")
    assert store.rows[b"hash:secret-1"].revoked_at is None
    EndSession(store, secrets, clock)(first.refresh)
    assert store.rows[b"hash:secret-1"].revoked_at == NOW
    assert refresh(store, clock, secrets)(first.refresh) == SessionRejected()


def test_a_rotated_token_replayed_after_its_own_expiry_still_revokes_the_family() -> None:
    rotated = record(rotated_at=NOW)
    later = NOW + IDLE_LIFETIME + timedelta(days=1)  # within the family's 30 days
    assert on_refresh(rotated, later) == RevokeFamily()


def test_after_the_family_ends_nothing_is_revoked_or_rotated() -> None:
    assert on_refresh(record(rotated_at=NOW), NOW + MAX_LIFETIME) == Reject()


def test_a_rotated_token_past_its_own_expiry_still_refreshes_within_the_grace() -> None:
    """Approved 2026-11-23 (option b): the 30-second grace is checked before the token's own
    7-day expiry, so a second tab right after a last-second rotation is not logged out."""
    expires_at = NOW + IDLE_LIFETIME
    rotated = record(expires_at=expires_at, rotated_at=expires_at - timedelta(seconds=1))
    later = expires_at + timedelta(seconds=5)
    assert on_refresh(rotated, later) == Rotate(later + IDLE_LIFETIME)

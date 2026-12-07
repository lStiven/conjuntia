"""Identity's adapters: argon2, JWT and the Postgres repositories."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import argon2
import jwt
import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.contact import account_id_for_email, is_platform_administrator
from mi_conjunto.identity.adapters.jwt_tokens import ALGORITHM, ISSUER, JwtAccessTokens
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresLoginAttempts,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.adapters.tables import PlatformAdministratorRow
from mi_conjunto.identity.domain.access_token import InvalidToken
from mi_conjunto.identity.domain.account import Account, AccountId, Email

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
SECRET = "test-only-secret-that-is-long-enough-for-hs256"
CHEAP = argon2.PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


def account(email: str = "ana@example.com") -> Account:
    return Account.open(
        id=AccountId(uuid4()),
        email=Email.parse(email),
        full_name="Ana Gómez",
        password_hash="$argon2id$v=19$m=8,t=1,p=1$c2FsdA$aGFzaA",
        now=NOW,
    )


def test_argon2_verifies_only_the_right_password() -> None:
    hasher = Argon2PasswordHasher(CHEAP)
    password_hash = hasher.hash("correct horse battery staple")
    assert password_hash.startswith("$argon2id$")
    assert hasher.verify(password_hash, "correct horse battery staple")
    assert not hasher.verify(password_hash, "wrong")


def test_argon2_without_a_hash_is_always_false() -> None:
    assert not Argon2PasswordHasher(CHEAP).verify(None, "anything at all")


def test_argon2_rejects_a_corrupt_hash_without_raising() -> None:
    assert not Argon2PasswordHasher(CHEAP).verify("not-a-hash", "anything")


def test_argon2_asks_to_rehash_weaker_hashes() -> None:
    weak = Argon2PasswordHasher(CHEAP).hash("correct horse battery staple")
    assert Argon2PasswordHasher().needs_rehash(weak)
    assert not Argon2PasswordHasher(CHEAP).needs_rehash(weak)


def test_a_token_names_its_account_for_15_minutes() -> None:
    tokens = JwtAccessTokens(SECRET)
    account_id = AccountId(uuid4())
    token = tokens.issue(account_id, NOW)

    assert token.expires_at == NOW + timedelta(minutes=15)
    assert tokens.read(token.value, NOW + timedelta(minutes=14, seconds=59)) == account_id
    with pytest.raises(InvalidToken, match="expired"):
        tokens.read(token.value, NOW + timedelta(minutes=15))


def test_the_token_carries_nothing_but_who_the_user_is() -> None:
    token = JwtAccessTokens(SECRET).issue(AccountId(uuid4()), NOW)
    claims = jwt.decode(token.value, options={"verify_signature": False})
    assert set(claims) == {"sub", "iss", "iat", "exp"}


@pytest.mark.parametrize(
    "token",
    [
        "not a token",
        jwt.encode({"sub": str(uuid4()), "iss": ISSUER, "iat": NOW, "exp": NOW}, "other" * 10),
        jwt.encode({"sub": str(uuid4()), "iss": "someone-else", "iat": NOW, "exp": NOW}, SECRET),
        jwt.encode({"iss": ISSUER, "iat": NOW, "exp": NOW + timedelta(hours=1)}, SECRET),
        jwt.encode({"sub": "not-a-uuid", "iss": ISSUER, "iat": NOW, "exp": NOW}, SECRET),
        jwt.encode({"sub": str(uuid4()), "iss": ISSUER, "iat": NOW, "exp": NOW}, None, "none"),
    ],
    ids=["garbage", "other-key", "other-issuer", "no-subject", "bad-subject", "alg-none"],
)
def test_forged_or_broken_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidToken):
        JwtAccessTokens(SECRET).read(token, NOW - timedelta(minutes=1))


def test_hs256_is_the_only_algorithm() -> None:
    assert ALGORITHM == "HS256"


def test_accounts_round_trip_and_emails_are_unique(
    session_factory: sessionmaker[Session],
) -> None:
    ana = account()
    with session_factory.begin() as session:
        accounts = PostgresAccountRepository(session)
        assert accounts.add(ana)
        same_email_other_id = account()
        assert not accounts.add(same_email_other_id)

    with session_factory.begin() as session:
        accounts = PostgresAccountRepository(session)
        assert accounts.get(ana.id) == ana
        assert accounts.get_by_email(Email.parse("ANA@example.com")) == ana
        assert accounts.get_by_email(Email.parse("nobody@example.com")) is None
        assert accounts.get(AccountId(uuid4())) is None
        accounts.update_password_hash(ana.id, "$argon2id$new")

    with session_factory() as session:
        stored = PostgresAccountRepository(session).get(ana.id)
        assert stored is not None
        assert stored.password_hash == "$argon2id$new"


def test_login_failures_are_counted_per_email_and_per_ip_inside_the_window(
    session_factory: sessionmaker[Session],
) -> None:
    ana, bob = Email.parse("ana@example.com"), Email.parse("bob@example.com")
    with session_factory.begin() as session:
        attempts = PostgresLoginAttempts(session)
        before_the_window = NOW - timedelta(hours=1)
        attempts.record_failure(ana, "10.0.0.1", before_the_window)
        attempts.record_failure(ana, "10.0.0.1", NOW)
        attempts.record_failure(ana, "10.0.0.2", NOW)
        attempts.record_failure(bob, "10.0.0.1", NOW)

    with session_factory() as session:
        failures = PostgresLoginAttempts(session).recent_failures(
            ana, "10.0.0.1", since=NOW - timedelta(minutes=15)
        )
    assert (failures.by_email, failures.by_ip) == (2, 2)


def test_platform_administrator_grants_have_a_validity_period(
    session_factory: sessionmaker[Session],
) -> None:
    ana = account()
    with session_factory.begin() as session:
        PostgresAccountRepository(session).add(ana)
        administrators = PostgresPlatformAdministrators(session)
        assert not administrators.is_active(ana.id, NOW)
        assert administrators.grant(ana.id, NOW)
        assert not administrators.grant(ana.id, NOW)
        assert administrators.is_active(ana.id, NOW)
        assert not administrators.is_active(ana.id, NOW - timedelta(seconds=1))

    revoked_at = NOW + timedelta(days=30)
    with session_factory.begin() as session:
        session.execute(
            update(PlatformAdministratorRow)
            .where(PlatformAdministratorRow.account_id == ana.id)
            .values(valid_until=revoked_at)
        )
    with session_factory() as session:
        administrators = PostgresPlatformAdministrators(session)
        assert administrators.is_active(ana.id, revoked_at - timedelta(seconds=1))
        assert not administrators.is_active(ana.id, revoked_at)


def test_the_application_role_cannot_delete_an_invitation(
    session_factory: sessionmaker[Session],
) -> None:
    """Invitations are closed with used_at or superseded_at, never deleted."""
    with session_factory.begin() as session:
        session.execute(
            text(
                "INSERT INTO identity.invitation (id, email, full_name, created_at, expires_at) "
                "VALUES (gen_random_uuid(), 'bea@example.com', 'Bea Ruiz', now(), "
                "now() + interval '72 hours')"
            )
        )
    with session_factory() as session, pytest.raises(ProgrammingError, match="permission denied"):
        session.execute(text("DELETE FROM identity.invitation"))


def test_account_id_for_email_finds_only_active_accounts(
    session_factory: sessionmaker[Session],
) -> None:
    ana = account()
    with session_factory.begin() as session:
        assert PostgresAccountRepository(session).add(ana)

    with session_factory() as session:
        assert account_id_for_email(session, Email.parse("ANA@example.com")) == ana.id
        assert account_id_for_email(session, Email.parse("nobody@example.com")) is None

    with session_factory.begin() as session:
        session.execute(
            text("UPDATE identity.account SET disabled_at = :at WHERE id = :id"),
            {"at": NOW, "id": ana.id},
        )
    with session_factory() as session:
        assert account_id_for_email(session, Email.parse("ana@example.com")) is None


def test_is_platform_administrator_follows_the_grant_period(
    session_factory: sessionmaker[Session],
) -> None:
    ana = account()
    with session_factory.begin() as session:
        assert PostgresAccountRepository(session).add(ana)
        assert PostgresPlatformAdministrators(session).grant(ana.id, NOW)
    after = NOW + timedelta(days=1)
    with session_factory() as session:
        assert is_platform_administrator(session, ana.id, after)
        assert not is_platform_administrator(session, ana.id, NOW - timedelta(days=1))
        assert not is_platform_administrator(session, uuid4(), after)

"""Identity's domain rules, without a database."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from mi_conjunto.identity.domain.account import (
    FULL_NAME_MAX_LENGTH,
    Account,
    AccountId,
    Email,
    InvalidAccount,
)
from mi_conjunto.identity.domain.login_policy import (
    MAX_FAILURES_PER_EMAIL,
    MAX_FAILURES_PER_IP,
    RecentFailures,
)
from mi_conjunto.identity.domain.password import (
    PASSWORD_MAX_LENGTH,
    WeakPassword,
    check_password_policy,
)

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def account(**changes: object) -> Account:
    opened = Account.open(
        id=AccountId(uuid4()),
        email=Email.parse("ana@example.com"),
        full_name="Ana  Gómez ",
        password_hash="$argon2id$hash",
        now=NOW,
    )
    return replace(opened, **changes)


def test_email_is_stored_trimmed_and_in_lower_case() -> None:
    assert str(Email.parse("  Ana.Gomez@Example.COM ")) == "ana.gomez@example.com"


@pytest.mark.parametrize(
    "raw", ["", "ana", "@example.com", "ana@", "ana@localhost", "a" * 250 + "@x.co"]
)
def test_what_is_not_an_email_is_rejected(raw: str) -> None:
    with pytest.raises(InvalidAccount, match="Not an email"):
        Email.parse(raw)


def test_an_unnormalized_email_cannot_be_built_directly() -> None:
    with pytest.raises(InvalidAccount, match="lower case"):
        Email("Ana@example.com")


def test_open_normalizes_the_name_and_starts_active() -> None:
    opened = account()
    assert opened.full_name == "Ana Gómez"
    assert opened.is_active
    assert opened.created_at == NOW


def test_a_disabled_account_is_not_active() -> None:
    assert not account(disabled_at=NOW).is_active


def test_the_password_hash_never_shows_in_repr() -> None:
    assert "argon2" not in repr(account())


@pytest.mark.parametrize("name", ["", " Ana", "x" * (FULL_NAME_MAX_LENGTH + 1)])
def test_bad_full_names_are_rejected(name: str) -> None:
    with pytest.raises(InvalidAccount, match="full name"):
        account(full_name=name)


def test_an_account_always_has_a_hash() -> None:
    with pytest.raises(InvalidAccount, match="password hash"):
        account(password_hash="")


def test_instants_must_be_utc() -> None:
    bogota = timezone(timedelta(hours=-5))
    with pytest.raises(InvalidAccount, match="UTC"):
        account(disabled_at=NOW.astimezone(bogota))


@pytest.mark.parametrize("password", ["short", " " * 20, "x" * (PASSWORD_MAX_LENGTH + 1)])
def test_weak_passwords_are_rejected(password: str) -> None:
    with pytest.raises(WeakPassword):
        check_password_policy(password)


def test_a_long_passphrase_is_accepted() -> None:
    check_password_policy("correct horse battery staple")


@pytest.mark.parametrize(
    ("by_email", "by_ip", "blocked"),
    [
        (MAX_FAILURES_PER_EMAIL - 1, MAX_FAILURES_PER_IP - 1, False),
        (MAX_FAILURES_PER_EMAIL, 0, True),
        (0, MAX_FAILURES_PER_IP, True),
    ],
)
def test_login_is_blocked_at_either_limit(by_email: int, by_ip: int, blocked: bool) -> None:
    assert RecentFailures(by_email=by_email, by_ip=by_ip).blocked is blocked

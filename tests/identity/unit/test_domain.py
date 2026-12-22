"""Identity's domain rules, without a database."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from mi_conjunto.identity.domain.account import (
    Account,
    AccountId,
    Email,
    InvalidAccount,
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


def test_an_unnormalized_email_cannot_be_built_directly() -> None:
    with pytest.raises(InvalidAccount, match="lower case"):
        Email("Ana@example.com")


def test_the_password_hash_never_shows_in_repr() -> None:
    assert "argon2" not in repr(account())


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

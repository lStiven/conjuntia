"""An account: one per person, whatever units or communities they belong to."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.shared.api import DomainError

AccountId = NewType("AccountId", UUID)

EMAIL_MAX_LENGTH: Final = 254
FULL_NAME_MAX_LENGTH: Final = 200


class InvalidAccount(DomainError):
    """An account's data breaks one of its invariants."""


@dataclass(frozen=True, slots=True)
class Email:
    """Lower case, so the same address cannot be registered twice with different casing.

    The full syntax check happens at the HTTP edge (Pydantic's EmailStr); the domain
    only guards what makes two addresses the same.
    """

    value: str

    def __post_init__(self) -> None:
        if self.value != self.value.strip().lower():
            raise InvalidAccount("An email is stored trimmed and in lower case")
        local, at, domain = self.value.rpartition("@")
        if not (at and local and "." in domain) or len(self.value) > EMAIL_MAX_LENGTH:
            raise InvalidAccount("Not an email address")

    @classmethod
    def parse(cls, raw: str) -> Email:
        return cls(raw.strip().lower())

    def __str__(self) -> str:
        return self.value


def normalize_full_name(full_name: str) -> str:
    """Whitespace collapsed; the same rule the account applies to the name it stores."""
    return " ".join(full_name.split())


def check_full_name(name: str) -> None:
    """A stored name: required, whitespace already collapsed, at most 200 characters."""
    if not name or name != normalize_full_name(name) or len(name) > FULL_NAME_MAX_LENGTH:
        raise InvalidAccount(
            f"The full name is required, without extra whitespace and at most "
            f"{FULL_NAME_MAX_LENGTH} characters"
        )


@dataclass(frozen=True, slots=True)
class Account:
    id: AccountId
    email: Email
    full_name: str
    password_hash: str = field(repr=False)
    created_at: datetime
    disabled_at: datetime | None = None

    def __post_init__(self) -> None:
        check_full_name(self.full_name)
        if not self.password_hash:
            raise InvalidAccount("An account always has a password hash")
        for instant in (self.created_at, self.disabled_at):
            if instant is not None and instant.utcoffset() != timedelta(0):
                raise InvalidAccount("Account instants are in UTC")

    @classmethod
    def open(
        cls, *, id: AccountId, email: Email, full_name: str, password_hash: str, now: datetime
    ) -> Account:
        return cls(
            id=id,
            email=email,
            full_name=normalize_full_name(full_name),
            password_hash=password_hash,
            created_at=now,
        )

    @property
    def is_active(self) -> bool:
        return self.disabled_at is None

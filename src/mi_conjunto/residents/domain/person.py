"""A person of one community: an owner, a tenant or a household member (M8.1).

A person belongs to one community; somebody in two communities is two persons with the same
account. The identity document is personal data: it is never logged, and only `units.manage`
holders read it (M8.2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import DomainError

PersonId = NewType("PersonId", UUID)

FULL_NAME_MAX_LENGTH: Final = 200
DOCUMENT_NUMBER_PATTERN: Final = re.compile(r"[A-Z0-9]{3,20}")
# Separators people type inside a document number (1.234.567, AB-123); never stored.
_DOCUMENT_SEPARATORS: Final = str.maketrans("", "", " .-")


class InvalidPerson(DomainError):
    """A person's data breaks one of its invariants."""


class DocumentType(StrEnum):
    """Approved 2026-12-04. A new type needs a migration (the database repeats the list)."""

    CC = "CC"  # cédula de ciudadanía
    CE = "CE"  # cédula de extranjería
    TI = "TI"  # tarjeta de identidad
    PA = "PA"  # pasaporte
    PPT = "PPT"  # Permiso por Protección Temporal


@dataclass(frozen=True, slots=True)
class Document:
    type: DocumentType
    number: str = field(repr=False)

    def __post_init__(self) -> None:
        if not DOCUMENT_NUMBER_PATTERN.fullmatch(self.number):
            raise InvalidPerson("A document number has 3 to 20 letters or digits")

    @classmethod
    def parse(cls, type_: DocumentType, number: str) -> Document:
        return cls(type_, number.translate(_DOCUMENT_SEPARATORS).upper())


def normalize_full_name(full_name: str) -> str:
    return " ".join(full_name.split())


@dataclass(frozen=True, slots=True)
class Person:
    """An adult has a document and, until linked to an account (M8.2), the address it will be
    invited at. A minor (declared by whoever registers them) has neither account nor
    address, and the document is optional."""

    id: PersonId
    community_id: CommunityId
    full_name: str
    document: Document | None
    is_minor: bool
    invited_email: str | None
    created_at: datetime
    account_id: UUID | None = None
    # Staff (`units.manage` or the platform) vouched for this address, either by registering the
    # person or by completing the link. Only then does an activation of the address link the
    # person (author, 2026-12-08): a resident's registration alone attaches nobody's account.
    link_on_activation: bool = False

    def __post_init__(self) -> None:
        name = self.full_name
        if not name or name != normalize_full_name(name) or len(name) > FULL_NAME_MAX_LENGTH:
            raise InvalidPerson(
                f"The full name is required, without extra whitespace and at most "
                f"{FULL_NAME_MAX_LENGTH} characters"
            )
        if self.is_minor:
            if self.account_id is not None or self.invited_email is not None:
                raise InvalidPerson("A minor has no account and no email")
        else:
            if self.document is None:
                raise InvalidPerson("An adult needs an identity document")
            if self.account_id is None and self.invited_email is None:
                raise InvalidPerson("An adult needs an email to be invited at")
        if self.created_at.utcoffset() != timedelta(0):
            raise InvalidPerson("created_at must be in UTC")

    def linked(self, account_id: UUID) -> Person:
        """The same person once they have an account: the address they waited at is spent."""
        if self.is_minor:
            raise InvalidPerson("A minor has no account")
        if self.account_id is not None:
            raise InvalidPerson("This person already has an account")
        return replace(self, account_id=account_id, invited_email=None, link_on_activation=False)

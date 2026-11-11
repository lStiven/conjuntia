"""A community (conjunto residencial): the root that every other record hangs from."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, NewType
from uuid import UUID

from mi_conjunto.communities.domain.nit import Nit
from mi_conjunto.shared.api import DomainError

CommunityId = NewType("CommunityId", UUID)

NAME_MAX_LENGTH: Final = 200
CITY_MAX_LENGTH: Final = 100
ADDRESS_MAX_LENGTH: Final = 200


class InvalidCommunity(DomainError):
    """A community's data breaks one of its invariants."""


def normalize_text(value: str) -> str:
    """Trims and collapses inner whitespace, so 'Torres  del Parque ' is 'Torres del Parque'."""
    return " ".join(value.split())


def _check_text(field: str, value: str, max_length: int) -> None:
    if not value:
        raise InvalidCommunity(f"The {field} is required")
    if value != normalize_text(value):
        raise InvalidCommunity(f"The {field} has extra whitespace")
    if len(value) > max_length:
        raise InvalidCommunity(f"The {field} is longer than {max_length} characters")


@dataclass(frozen=True, slots=True)
class Community:
    id: CommunityId
    name: str
    nit: Nit
    city: str
    address: str
    created_at: datetime

    def __post_init__(self) -> None:
        _check_text("name", self.name, NAME_MAX_LENGTH)
        _check_text("city", self.city, CITY_MAX_LENGTH)
        _check_text("address", self.address, ADDRESS_MAX_LENGTH)
        if self.created_at.utcoffset() != timedelta(0):
            raise InvalidCommunity("created_at must be in UTC")

    @classmethod
    def register(
        cls,
        *,
        id: CommunityId,
        name: str,
        nit: Nit,
        city: str,
        address: str,
        now: datetime,
    ) -> Community:
        """A new community, with its text normalized. `now` comes from the Clock port."""
        return cls(
            id=id,
            name=normalize_text(name),
            nit=nit,
            city=normalize_text(city),
            address=normalize_text(address),
            created_at=now,
        )

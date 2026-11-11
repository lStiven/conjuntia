"""Community invariants, checked without a database."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from mi_conjunto.communities.domain.community import (
    NAME_MAX_LENGTH,
    Community,
    CommunityId,
    InvalidCommunity,
)
from mi_conjunto.communities.domain.nit import Nit

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)


def registered(**changes: str) -> Community:
    values = {"name": "Torres del Parque", "city": "Bogotá", "address": "Calle 26 # 5-60"}
    values.update(changes)
    return Community.register(
        id=CommunityId(uuid4()), nit=Nit.parse("900123456-8"), now=NOW, **values
    )


def test_register_normalizes_whitespace() -> None:
    community = registered(
        name="  Torres   del Parque ", city=" Bogotá", address="Calle 26  # 5-60 "
    )
    assert (community.name, community.city, community.address) == (
        "Torres del Parque",
        "Bogotá",
        "Calle 26 # 5-60",
    )
    assert community.created_at == NOW


@pytest.mark.parametrize("field", ["name", "city", "address"])
def test_blank_text_is_rejected(field: str) -> None:
    with pytest.raises(InvalidCommunity, match=f"The {field} is required"):
        registered(**{field: "   "})


def test_text_longer_than_the_column_is_rejected() -> None:
    with pytest.raises(InvalidCommunity, match="longer than"):
        registered(name="x" * (NAME_MAX_LENGTH + 1))


def test_rehydrating_unnormalized_text_is_rejected() -> None:
    with pytest.raises(InvalidCommunity, match="extra whitespace"):
        replace(registered(), name=" Torres")


def test_created_at_must_be_utc() -> None:
    bogota = timezone(timedelta(hours=-5))
    with pytest.raises(InvalidCommunity, match="UTC"):
        replace(registered(), created_at=NOW.astimezone(bogota))

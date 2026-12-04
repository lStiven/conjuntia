"""The RegisterCommunity use case, with a fake repository and a manual clock."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from mi_conjunto.communities.application.register_community import (
    NitAlreadyRegistered,
    RegisterCommunity,
    RegisterCommunityCommand,
)
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.nit import InvalidNit
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
FIXED_ID = UUID("00000000-0000-4000-8000-000000000001")


class FakeCommunityRepository:
    """Behaves like the unique constraint: a repeated NIT is not saved."""

    def __init__(self) -> None:
        self.saved: dict[CommunityId, Community] = {}

    def add(self, community: Community) -> bool:
        if any(c.nit == community.nit for c in self.saved.values()):
            return False
        self.saved[community.id] = community
        return True

    def get(self, community_id: CommunityId) -> Community | None:
        return self.saved.get(community_id)

    def lock(self, community_id: CommunityId) -> bool:
        raise AssertionError("registering a community locks nothing")


def command(nit: str = "900123456-8") -> RegisterCommunityCommand:
    return RegisterCommunityCommand(
        name="Torres del Parque", nit=nit, city="Bogotá", address="Calle 26 # 5-60"
    )


def test_registers_with_the_clock_time_and_a_new_id() -> None:
    repository = FakeCommunityRepository()
    register = RegisterCommunity(repository, ManualClock(NOW), new_id=lambda: FIXED_ID)

    community = register(command())

    assert community.id == FIXED_ID
    assert community.created_at == NOW
    assert repository.get(CommunityId(FIXED_ID)) == community


def test_a_repeated_nit_is_rejected() -> None:
    register = RegisterCommunity(FakeCommunityRepository(), ManualClock(NOW))
    register(command())

    with pytest.raises(NitAlreadyRegistered, match="900123456-8"):
        register(command("900.123.456-8"))


def test_an_invalid_nit_saves_nothing() -> None:
    repository = FakeCommunityRepository()
    with pytest.raises(InvalidNit):
        RegisterCommunity(repository, ManualClock(NOW))(command("900123456-0"))
    assert repository.saved == {}

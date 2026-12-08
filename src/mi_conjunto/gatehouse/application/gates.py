"""Gates of a community: created and listed by the staff."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import uuid4

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.gatehouse.application.ports import GateNameTaken, GateRepository
from mi_conjunto.gatehouse.domain.visit import Gate, GateId, clean_name


class Gates:
    def __init__(self, gates: GateRepository) -> None:
        self._gates = gates

    def create(self, community_id: CommunityId, name: str) -> Gate:
        gate = Gate(GateId(uuid4()), community_id, clean_name(name))
        if not self._gates.add(gate):
            raise GateNameTaken("A gate with that name already exists")
        return gate

    def list(self, community_id: CommunityId) -> Sequence[Gate]:
        return self._gates.list(community_id)

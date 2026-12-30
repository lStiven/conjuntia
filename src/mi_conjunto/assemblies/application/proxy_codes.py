"""A resident's own proxy code (B2): reading it, and creating it or changing it for another."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from mi_conjunto.assemblies.application.ports import ProxyCodeRepository
from mi_conjunto.assemblies.domain.proxy_code import ALPHABET, LENGTH
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class NotAResident(Refusal):
    reason = AssemblyReason.NOT_A_RESIDENT

    def __init__(self) -> None:
        super().__init__("Only a person related to a unit has a proxy code")


def draw_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


@dataclass(frozen=True, slots=True)
class ProxyCodes:
    codes: ProxyCodeRepository
    clock: Clock
    draw: Callable[[], str] = draw_code

    def of(self, community_id: CommunityId, person_id: UUID) -> str | None:
        return self.codes.code_of(community_id, person_id)

    def change(self, community_id: CommunityId, person_id: UUID) -> str:
        """Gives them a new code, for one proxy; the one they had stops working at once."""
        while not self.codes.save(
            community_id, person_id, code := self.draw(), at=self.clock.now()
        ):
            pass  # someone else has it: draw again
        return code

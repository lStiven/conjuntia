"""Opening an assembly (M11.2): copies the rules, the coefficients and who may vote, once.

The conditional update that turns `convened` into `open` decides under concurrency: two
simultaneous openings have one winner and the other is told the assembly is no longer waiting.
Everything runs in the caller's transaction, so a refusal leaves nothing behind.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyOpenings,
    AssemblyRepository,
    Census,
    Rules,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.attendance import SEED_BYTES
from mi_conjunto.assemblies.domain.opening import (
    NotConvened,
    good_standing_deadline,
    plan_opening,
)
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class OpenAssembly:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        openings: AssemblyOpenings,
        census: Census,
        rules: Rules,
        clock: Clock,
        new_seed: Callable[[], bytes] = lambda: secrets.token_bytes(SEED_BYTES),
    ) -> None:
        self._assemblies = assemblies
        self._openings = openings
        self._census = census
        self._rules = rules
        self._clock = clock
        self._new_seed = new_seed

    def __call__(
        self, community_id: CommunityId, assembly_id: AssemblyId, units_confirmed: int
    ) -> Assembly:
        """Raises `AssemblyNotFound` or an `OpeningRefused`; nothing is written then."""
        assembly = self._assemblies.get(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        if assembly.status is not AssemblyStatus.CONVENED:
            raise NotConvened
        now = self._clock.now()
        rules = self._rules(community_id)
        coefficients = self._census.coefficients(community_id)
        standing = self._census.in_good_standing(
            community_id, list(coefficients), good_standing_deadline(assembly.scheduled_at, rules)
        )
        opening = plan_opening(
            scheduled_at=assembly.scheduled_at,
            now=now,
            rules=rules,
            units_confirmed=units_confirmed,
            coefficients=coefficients,
            in_good_standing=standing,
        )
        if not self._openings.claim(
            community_id,
            assembly_id,
            at=now,
            rules=opening.rules,
            units_confirmed=units_confirmed,
            coefficient_total=opening.total,
            attendance_seed=self._new_seed(),
        ):
            raise NotConvened
        self._openings.copy_units(community_id, assembly_id, opening.units)
        reopened = self._assemblies.get(community_id, assembly_id)
        assert reopened is not None  # it was just read in this transaction
        return reopened

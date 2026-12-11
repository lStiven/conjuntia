"""Ports of communities: what the use cases need from the outside world."""

from __future__ import annotations

from collections.abc import Collection
from decimal import Decimal
from typing import Protocol

from mi_conjunto.communities.domain.coefficient_change import CoefficientChange
from mi_conjunto.communities.domain.community import Community, CommunityId
from mi_conjunto.communities.domain.rules import CommunityRules, RuleChange
from mi_conjunto.communities.domain.unit import Unit, UnitId


class CommunityRepository(Protocol):
    def add(self, community: Community) -> bool:
        """False when the NIT is already registered; the database decides atomically."""
        ...

    def get(self, community_id: CommunityId) -> Community | None: ...

    def lock(self, community_id: CommunityId) -> bool:
        """Lock the community row until the transaction ends; False when it does not exist."""
        ...


class CommunityCatalog(Protocol):
    def all(self) -> list[Community]:
        """Every community of the platform, ordered by name and then id."""
        ...


class UnitRepository(Protocol):
    """Every method is scoped to one community; a foreign unit looks like a missing one."""

    def add(self, unit: Unit) -> bool:
        """False when (community, tower, number) already exists; the database decides."""
        ...

    def coefficients_by_key(self, community_id: CommunityId) -> dict[tuple[str, str], Decimal]:
        """Every unit of the community as `(tower, number) -> coefficient`."""
        ...

    def coefficients(
        self, community_id: CommunityId, unit_ids: Collection[UnitId]
    ) -> dict[UnitId, Decimal]:
        """Unknown or foreign ids are simply absent from the answer."""
        ...

    def get(self, community_id: CommunityId, unit_id: UnitId) -> Unit | None: ...

    def list(self, community_id: CommunityId) -> list[Unit]: ...

    def set_coefficient(
        self, community_id: CommunityId, unit_id: UnitId, coefficient: Decimal
    ) -> None:
        """Only the coefficient changes. The unit must exist (the caller read it)."""
        ...


class CoefficientChangeRepository(Protocol):
    """Append-only: changes are added and never updated or deleted."""

    def add(self, change: CoefficientChange) -> None: ...


class RulesRepository(Protocol):
    """One community's rules; a community with no stored row follows every default."""

    def get(self, community_id: CommunityId) -> CommunityRules: ...

    def lock(self, community_id: CommunityId) -> CommunityRules:
        """The rules, locked until the transaction ends. Stores the defaults first when the
        community has no row yet, so there is always a row to lock. The community must exist."""
        ...

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        """Overwrite the locked row."""
        ...


class RuleChangeRepository(Protocol):
    """Append-only: changes are added and never updated or deleted."""

    def add(self, change: RuleChange) -> None: ...

    def list(self, community_id: CommunityId) -> list[RuleChange]:
        """Newest first."""
        ...

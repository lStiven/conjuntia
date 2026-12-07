"""The audit record of a unit's coefficient change: who, when, previous and new value."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import NewType
from uuid import UUID

from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import UnitId
from mi_conjunto.shared.api import DomainError

CoefficientChangeId = NewType("CoefficientChangeId", UUID)


class InvalidCoefficientChange(DomainError):
    """An audit record that breaks one of its invariants."""


@dataclass(frozen=True, slots=True)
class CoefficientChange:
    """Written once and never changed or deleted. `changed_by` is an account id."""

    id: CoefficientChangeId
    community_id: CommunityId
    unit_id: UnitId
    previous: Decimal
    new: Decimal
    changed_by: UUID
    changed_at: datetime
    by_platform: bool = False  # a platform administrator acted, not the community's staff

    def __post_init__(self) -> None:
        if self.previous == self.new:
            raise InvalidCoefficientChange("An unchanged coefficient is not audited")
        if self.changed_at.utcoffset() != timedelta(0):
            raise InvalidCoefficientChange("changed_at must be in UTC")

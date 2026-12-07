"""Use cases: change the coefficient of existing units, by CSV or one unit at a time.

Only the coefficient changes; tower and number identify the unit. Both use cases lock
the community row before reading its total, like the load, so simultaneous operations
can never take it above 100 % plus the community's coefficient tolerance. Every change
is audited (who, when, previous and new value); a unit whose coefficient does not change
is reported and not audited.

The CSV is staged by `load_units.stage_units` (same format and row rules), so a slow
upload holds no connection or lock. All or nothing: any rejection raises before the
caller commits. The caller owns the transaction: nothing here commits.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from uuid import UUID, uuid4

from mi_conjunto.communities.application.load_units import (
    COEFFICIENT_SCALE,
    MAX_REPORTED_ERRORS,
    CommunityNotFound,
    RowError,
    StagedUnits,
    TotalAboveLimit,
    UnitsLoadRejected,
    coefficient_limit,
)
from mi_conjunto.communities.application.ports import (
    CoefficientChangeRepository,
    CommunityRepository,
    RulesRepository,
    UnitRepository,
)
from mi_conjunto.communities.domain.coefficient_change import (
    CoefficientChange,
    CoefficientChangeId,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import Unit, UnitId, validate_coefficient
from mi_conjunto.shared.api import Clock, DomainError


class UnitNotFound(DomainError):
    """No unit with this id in this community (another community's unit included)."""


class UnknownUnits(UnitsLoadRejected):
    """Rows naming a tower and number that no unit of the community has."""


@dataclass(frozen=True, slots=True)
class UnchangedRow:
    line: int
    tower: str
    number: str


@dataclass(frozen=True, slots=True)
class CoefficientsUpdateReport:
    units_updated: int
    unchanged: tuple[UnchangedRow, ...]
    total_coefficient: Decimal


@dataclass(frozen=True, slots=True)
class UnitCoefficientUpdate:
    unit: Unit
    changed: bool
    total_coefficient: Decimal


class _Auditor:
    """Applies one coefficient change and writes its audit record."""

    def __init__(
        self,
        units: UnitRepository,
        changes: CoefficientChangeRepository,
        clock: Clock,
        new_id: Callable[[], UUID],
    ) -> None:
        self._units = units
        self._changes = changes
        self._clock = clock
        self._new_id = new_id

    def change(
        self, unit: Unit, coefficient: Decimal, account_id: UUID, *, by_platform: bool = False
    ) -> Unit:
        updated = replace(unit, coefficient=coefficient)  # validates it again
        self._units.set_coefficient(unit.community_id, unit.id, coefficient)
        self._changes.add(
            CoefficientChange(
                id=CoefficientChangeId(self._new_id()),
                community_id=unit.community_id,
                unit_id=unit.id,
                previous=unit.coefficient,
                new=coefficient,
                changed_by=account_id,
                changed_at=self._clock.now(),
                by_platform=by_platform,
            )
        )
        return updated


def _total(units: list[Unit]) -> Decimal:
    return sum((u.coefficient for u in units), Decimal(0))


class UpdateCoefficients:
    """`PATCH /communities/{id}/units`: the coefficients of the units listed in a CSV."""

    def __init__(
        self,
        communities: CommunityRepository,
        units: UnitRepository,
        rules: RulesRepository,
        changes: CoefficientChangeRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._units = units
        self._rules = rules
        self._auditor = _Auditor(units, changes, clock, new_id)

    def precheck(self, community_id: CommunityId) -> None:
        """Cheap early answer, without a lock; `__call__` repeats it under the lock."""
        if self._communities.get(community_id) is None:
            raise CommunityNotFound("Community not found")

    def __call__(
        self,
        community_id: CommunityId,
        staged: StagedUnits,
        account_id: UUID,
        *,
        by_platform: bool = False,
    ) -> CoefficientsUpdateReport:
        """Phase 2. Raises `LoadInProgress` if the community lock cannot be had in time."""
        if not self._communities.lock(community_id):
            raise CommunityNotFound("Community not found")
        existing = self._units.list(community_id)
        by_key = {(u.tower, u.number): u for u in existing}
        total = _total(existing)
        unknown: list[RowError] = []
        truncated = False
        unchanged: list[UnchangedRow] = []
        for row in staged.rows():
            unit = by_key.get((row.draft.tower, row.draft.number))
            if unit is None:
                if len(unknown) >= MAX_REPORTED_ERRORS:
                    truncated = True
                    break
                unknown.append(
                    RowError(row.line, "No unit of the community has this tower and number")
                )
            elif unit.coefficient == row.draft.coefficient:
                unchanged.append(UnchangedRow(row.line, unit.tower, unit.number))
            else:
                total += row.draft.coefficient - unit.coefficient
        if unknown:
            raise UnknownUnits(
                "Some rows name units that do not exist", tuple(unknown), truncated=truncated
            )
        total = total.quantize(COEFFICIENT_SCALE)
        # Read under the community lock, which every change of the tolerance takes too.
        limit = coefficient_limit(self._rules.get(community_id).coefficient_tolerance)
        if total > limit:
            raise TotalAboveLimit(total, limit)

        updated = 0
        for row in staged.rows():
            unit = by_key[(row.draft.tower, row.draft.number)]
            if unit.coefficient != row.draft.coefficient:
                self._auditor.change(
                    unit, row.draft.coefficient, account_id, by_platform=by_platform
                )
                updated += 1
        return CoefficientsUpdateReport(updated, tuple(unchanged), total)


class UpdateUnitCoefficient:
    """`PATCH /communities/{id}/units/{unit_id}`: one unit's coefficient."""

    def __init__(
        self,
        communities: CommunityRepository,
        units: UnitRepository,
        rules: RulesRepository,
        changes: CoefficientChangeRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._units = units
        self._rules = rules
        self._auditor = _Auditor(units, changes, clock, new_id)

    def __call__(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        coefficient: Decimal,
        account_id: UUID,
        *,
        by_platform: bool = False,
    ) -> UnitCoefficientUpdate:
        """Raises `InvalidUnit` for a coefficient out of range, before taking the lock."""
        validate_coefficient(coefficient)
        if not self._communities.lock(community_id):
            raise CommunityNotFound("Community not found")
        existing = self._units.list(community_id)
        unit = next((u for u in existing if u.id == unit_id), None)
        if unit is None:
            raise UnitNotFound("Unit not found")
        if unit.coefficient == coefficient:
            return UnitCoefficientUpdate(unit, False, _total(existing).quantize(COEFFICIENT_SCALE))
        total = (_total(existing) - unit.coefficient + coefficient).quantize(COEFFICIENT_SCALE)
        limit = coefficient_limit(self._rules.get(community_id).coefficient_tolerance)
        if total > limit:
            raise TotalAboveLimit(total, limit)
        return UnitCoefficientUpdate(
            self._auditor.change(unit, coefficient, account_id, by_platform=by_platform),
            True,
            total,
        )

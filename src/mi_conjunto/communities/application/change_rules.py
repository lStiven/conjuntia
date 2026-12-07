"""Use cases: read and change a community's configurable rules (rule 16).

A change is all or nothing: the new values are validated together before anything is
written. The rules row is locked (`FOR UPDATE`) before it is read, so two simultaneous
changes are applied one after the other and each audit record's previous value is the
value really in force. Every rule whose value changes writes one audit record; a rule
sent with its current value is neither changed nor audited.

The caller owns the transaction: nothing here commits.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

from mi_conjunto.communities.application.load_units import (
    COEFFICIENT_SCALE,
    CommunityNotFound,
    LoadInProgress,
    coefficient_limit,
)
from mi_conjunto.communities.application.ports import (
    CommunityRepository,
    RuleChangeRepository,
    RulesRepository,
    UnitRepository,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    RuleChange,
    RuleChangeId,
    RuleName,
    RuleValue,
    rule_text,
)
from mi_conjunto.shared.api import Clock, DomainError


class RulesChangeInProgress(DomainError):
    """Another change to the same community's rules held the lock for too long."""


class ToleranceBelowTotal(DomainError):
    """The new coefficient tolerance would leave the units' total above 100 % plus it."""

    def __init__(self, total: Decimal, limit: Decimal) -> None:
        super().__init__(
            f"The community's coefficients add up to {total:f}, above {limit:f}: "
            "correct the coefficients before lowering the tolerance"
        )
        self.total = total
        self.limit = limit


@dataclass(frozen=True, slots=True)
class RulesChangeReport:
    rules: CommunityRules
    changed: tuple[RuleName, ...]


class ChangeRules:
    """`PATCH /communities/{id}/rules`: change some rules, audit each one that changes."""

    def __init__(
        self,
        communities: CommunityRepository,
        units: UnitRepository,
        rules: RulesRepository,
        changes: RuleChangeRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._units = units
        self._rules = rules
        self._changes = changes
        self._clock = clock
        self._new_id = new_id

    def __call__(
        self,
        community_id: CommunityId,
        new_values: Mapping[RuleName, RuleValue],
        account_id: UUID,
        *,
        by_platform: bool = False,
    ) -> RulesChangeReport:
        """Raises `InvalidRules` before taking any lock when a value is out of range."""
        if not new_values:
            raise InvalidRules("Send at least one rule")
        # Validated against the defaults first, so a bad value never waits for the lock.
        CommunityRules().with_values(new_values)
        if self._communities.get(community_id) is None:
            raise CommunityNotFound("Community not found")
        # Nothing to change: answer without locking, so a no-op never writes the rules row.
        unlocked = self._rules.get(community_id)
        if not unlocked.differences(unlocked.with_values(new_values)):
            return RulesChangeReport(unlocked, ())
        # One lock order for every change: the community row first, then the rules row. The
        # audit row and the default rules row have a foreign key to the community, which needs
        # `FOR KEY SHARE` on it and waits for whoever holds it `FOR UPDATE`; a change that took
        # the rules row first and then waited for the community would deadlock with a tolerance
        # change that holds the community and waits for the rules row. The community lock is
        # also what loads and coefficient updates hold while they read the tolerance, so the
        # check below stays final. The wait is for a load or an update of the units, or for a
        # first change that is inserting the default rules row.
        try:
            locked = self._communities.lock(community_id)
        except LoadInProgress as error:
            raise RulesChangeInProgress(
                "Another change to this community's rules or an operation on its units "
                "is in progress"
            ) from error
        if not locked:
            raise CommunityNotFound("Community not found")
        current = self._rules.lock(community_id)
        updated = current.with_values(new_values)
        differences = current.differences(updated)
        if not differences:
            return RulesChangeReport(current, ())
        if updated.coefficient_tolerance < current.coefficient_tolerance:
            total = sum(self._units.coefficients_by_key(community_id).values(), Decimal(0))
            limit = coefficient_limit(updated.coefficient_tolerance)
            if total > limit:
                raise ToleranceBelowTotal(total.quantize(COEFFICIENT_SCALE), limit)
        self._rules.save(community_id, updated)
        now = self._clock.now()
        for rule, previous, new in differences:
            self._changes.add(
                RuleChange(
                    id=RuleChangeId(self._new_id()),
                    community_id=community_id,
                    rule=rule,
                    previous=rule_text(previous),
                    new=rule_text(new),
                    changed_by=account_id,
                    by_platform=by_platform,
                    changed_at=now,
                )
            )
        return RulesChangeReport(updated, tuple(rule for rule, _, _ in differences))

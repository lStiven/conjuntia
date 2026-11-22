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
from uuid import UUID, uuid4

from mi_conjunto.communities.application.load_units import CommunityNotFound
from mi_conjunto.communities.application.ports import (
    CommunityRepository,
    RuleChangeRepository,
    RulesRepository,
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


@dataclass(frozen=True, slots=True)
class RulesChangeReport:
    rules: CommunityRules
    changed: tuple[RuleName, ...]


class ChangeRules:
    """`PATCH /communities/{id}/rules`: change some rules, audit each one that changes."""

    def __init__(
        self,
        communities: CommunityRepository,
        rules: RulesRepository,
        changes: RuleChangeRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._communities = communities
        self._rules = rules
        self._changes = changes
        self._clock = clock
        self._new_id = new_id

    def __call__(
        self,
        community_id: CommunityId,
        new_values: Mapping[RuleName, RuleValue],
        account_id: UUID,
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
        current = self._rules.lock(community_id)
        updated = current.with_values(new_values)
        differences = current.differences(updated)
        if not differences:
            return RulesChangeReport(current, ())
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
                    changed_at=now,
                )
            )
        return RulesChangeReport(updated, tuple(rule for rule, _, _ in differences))

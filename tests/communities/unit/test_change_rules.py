"""Changing a community's rules, with fake repositories and a manual clock."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from mi_conjunto.communities.application.change_rules import ChangeRules, RulesChangeReport
from mi_conjunto.communities.application.load_units import CommunityNotFound
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    InvalidRules,
    LotteryFrequency,
    RuleChange,
    RuleName,
)
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2026, 3, 1, 15, tzinfo=UTC)
COMMUNITY = CommunityId(UUID("00000000-0000-4000-8000-000000000001"))
ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")


class FakeCommunities:
    def __init__(self, known: bool = True) -> None:
        self.known = known

    def get(self, community_id: CommunityId) -> object | None:
        return object() if self.known else None


class FakeRules:
    def __init__(self, stored: CommunityRules | None = None) -> None:
        self.stored = stored
        self.locked = False

    def get(self, community_id: CommunityId) -> CommunityRules:
        return self.stored or CommunityRules()

    def lock(self, community_id: CommunityId) -> CommunityRules:
        self.locked = True
        if self.stored is None:
            self.stored = CommunityRules()
        return self.stored

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        assert self.locked, "saved without the lock"
        self.stored = rules


class FakeChanges:
    def __init__(self) -> None:
        self.added: list[RuleChange] = []

    def add(self, change: RuleChange) -> None:
        self.added.append(change)

    def list(self, community_id: CommunityId) -> list[RuleChange]:
        return list(reversed(self.added))


def use_case(rules: FakeRules, changes: FakeChanges, known: bool = True) -> ChangeRules:
    return ChangeRules(FakeCommunities(known), rules, changes, ManualClock(NOW), uuid4)


def test_each_changed_rule_is_saved_and_audited() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY,
        {
            RuleName.MAX_PROXIES_PER_PERSON: 3,
            RuleName.LOTTERY_FREQUENCY: LotteryFrequency.SEMIANNUAL,
        },
        ACCOUNT,
    )
    expected = CommunityRules(
        max_proxies_per_person=3, lottery_frequency=LotteryFrequency.SEMIANNUAL
    )
    assert report == RulesChangeReport(
        expected, (RuleName.MAX_PROXIES_PER_PERSON, RuleName.LOTTERY_FREQUENCY)
    )
    assert rules.stored == expected
    audit = [(c.rule, c.previous, c.new, c.changed_by, c.changed_at) for c in changes.added]
    assert audit == [
        (RuleName.MAX_PROXIES_PER_PERSON, "2", "3", ACCOUNT, NOW),
        (RuleName.LOTTERY_FREQUENCY, "yearly", "semiannual", ACCOUNT, NOW),
    ]
    assert all(c.community_id == COMMUNITY for c in changes.added)


def test_the_previous_value_is_the_one_in_force_not_the_default() -> None:
    rules, changes = FakeRules(CommunityRules(min_notice_days=30)), FakeChanges()
    use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    assert [(c.previous, c.new) for c in changes.added] == [("30", "20")]


def test_a_rule_sent_with_its_current_value_is_not_audited() -> None:
    rules, changes = FakeRules(CommunityRules(max_proxies_per_person=3)), FakeChanges()
    report = use_case(rules, changes)(
        COMMUNITY,
        {RuleName.MAX_PROXIES_PER_PERSON: 3, RuleName.TENANT_MAY_ENTER_LOTTERY: True},
        ACCOUNT,
    )
    assert report.changed == (RuleName.TENANT_MAY_ENTER_LOTTERY,)
    assert [c.rule for c in changes.added] == [RuleName.TENANT_MAY_ENTER_LOTTERY]


def test_nothing_changed_writes_nothing_not_even_the_row() -> None:
    rules, changes = FakeRules(), FakeChanges()
    report = use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 15}, ACCOUNT)
    assert report == RulesChangeReport(CommunityRules(), ())
    assert not rules.locked and rules.stored is None
    assert changes.added == []


class ChangedMeanwhile(FakeRules):
    """Another change committed the same value between the unlocked read and the lock."""

    def get(self, community_id: CommunityId) -> CommunityRules:
        return CommunityRules()


def test_a_change_already_made_by_someone_else_is_not_audited_twice() -> None:
    rules, changes = ChangedMeanwhile(CommunityRules(min_notice_days=20)), FakeChanges()
    report = use_case(rules, changes)(COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT)
    assert report == RulesChangeReport(CommunityRules(min_notice_days=20), ())
    assert rules.locked and changes.added == []


def test_one_invalid_value_rejects_every_change_before_the_lock() -> None:
    rules, changes = FakeRules(), FakeChanges()
    with pytest.raises(InvalidRules, match="max_people_per_tenant must be between 0 and 4"):
        use_case(rules, changes)(
            COMMUNITY,
            {RuleName.MAX_PROXIES_PER_PERSON: 3, RuleName.MAX_PEOPLE_PER_TENANT: 5},
            ACCOUNT,
        )
    assert not rules.locked
    assert rules.stored is None and changes.added == []


def test_an_empty_change_is_rejected() -> None:
    with pytest.raises(InvalidRules, match="at least one rule"):
        use_case(FakeRules(), FakeChanges())(COMMUNITY, {}, ACCOUNT)


def test_an_unknown_community_is_not_found() -> None:
    rules = FakeRules()
    with pytest.raises(CommunityNotFound):
        use_case(rules, FakeChanges(), known=False)(
            COMMUNITY, {RuleName.MIN_NOTICE_DAYS: 20}, ACCOUNT
        )
    assert not rules.locked

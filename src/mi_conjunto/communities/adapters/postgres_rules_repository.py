"""RulesRepository and RuleChangeRepository on Postgres."""

from __future__ import annotations

from datetime import UTC

from sqlalchemy import insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from mi_conjunto.communities.adapters.postgres_repository import (
    LOCK_NOT_AVAILABLE,
    LOCK_TIMEOUT_MS,
    restore_lock_timeout,
    set_lock_timeout,
)
from mi_conjunto.communities.adapters.tables import CommunityRulesRow, RuleChangeRow
from mi_conjunto.communities.application.change_rules import RulesChangeInProgress
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    CommunityRules,
    LotteryFrequency,
    RuleChange,
    RuleChangeId,
    RuleName,
)

_CURRENT_CONTEXT = text("SELECT NULLIF(current_setting('app.community_id', true), '')::uuid")


class WrongCommunityContext(RuntimeError):
    """A programming error: the caller did not set the community context it asks about."""


def _values(rules: CommunityRules) -> dict[str, object]:
    return {
        "unit_with_outstanding_items_may_vote": rules.unit_with_outstanding_items_may_vote,
        "max_proxies_per_person": rules.max_proxies_per_person,
        "min_notice_days": rules.min_notice_days,
        "temporary_pass_days": rules.temporary_pass_days,
        "tenant_may_enter_lottery": rules.tenant_may_enter_lottery,
        "max_people_per_tenant": rules.max_people_per_tenant,
        "max_tenants_per_unit": rules.max_tenants_per_unit,
        "lottery_frequency": rules.lottery_frequency.value,
        "coefficient_tolerance": rules.coefficient_tolerance,
        "max_active_visitor_qr_per_unit": rules.max_active_visitor_qr_per_unit,
        "max_active_passes_per_unit": rules.max_active_passes_per_unit,
        "outstanding_items_deadline_days": rules.outstanding_items_deadline_days,
        "assembly_entry_limit_minutes": rules.assembly_entry_limit_minutes,
    }


def _to_domain(row: CommunityRulesRow) -> CommunityRules:
    return CommunityRules(
        unit_with_outstanding_items_may_vote=row.unit_with_outstanding_items_may_vote,
        max_proxies_per_person=row.max_proxies_per_person,
        min_notice_days=row.min_notice_days,
        temporary_pass_days=row.temporary_pass_days,
        tenant_may_enter_lottery=row.tenant_may_enter_lottery,
        max_people_per_tenant=row.max_people_per_tenant,
        max_tenants_per_unit=row.max_tenants_per_unit,
        lottery_frequency=LotteryFrequency(row.lottery_frequency),
        coefficient_tolerance=row.coefficient_tolerance,
        max_active_visitor_qr_per_unit=row.max_active_visitor_qr_per_unit,
        max_active_passes_per_unit=row.max_active_passes_per_unit,
        outstanding_items_deadline_days=row.outstanding_items_deadline_days,
        assembly_entry_limit_minutes=row.assembly_entry_limit_minutes,
    )


class PostgresRulesRepository:
    """Works inside the caller's session and transaction; it never commits. Every query
    filters by `community_id` as well as row-level security."""

    def __init__(self, session: Session, lock_timeout_ms: int = LOCK_TIMEOUT_MS) -> None:
        self._session = session
        self._lock_timeout_ms = lock_timeout_ms

    def get(self, community_id: CommunityId) -> CommunityRules:
        row = self._session.scalars(
            select(CommunityRulesRow).where(CommunityRulesRow.community_id == community_id)
        ).one_or_none()
        if row is not None:
            return _to_domain(row)
        # No visible row means "every default" only under this community's context; without
        # it, row-level security hides the row, and the defaults would be a silent lie.
        context = self._session.scalar(_CURRENT_CONTEXT)
        if context != community_id:
            raise WrongCommunityContext(
                "The rules of a community are read under that community's context"
            )
        return CommunityRules()

    def lock(self, community_id: CommunityId) -> CommunityRules:
        previous = set_lock_timeout(self._session, self._lock_timeout_ms)
        try:
            # A simultaneous first change waits here on the primary key until the other
            # commits, then inserts nothing and locks the row the other one wrote.
            self._session.execute(
                pg_insert(CommunityRulesRow)
                .values(community_id=community_id, **_values(CommunityRules()))
                .on_conflict_do_nothing(index_elements=[CommunityRulesRow.community_id])
            )
            row = self._session.scalars(
                select(CommunityRulesRow)
                .where(CommunityRulesRow.community_id == community_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).one()
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
                raise RulesChangeInProgress(
                    "Another change to this community's rules is in progress"
                ) from error
            raise
        restore_lock_timeout(self._session, previous)
        return _to_domain(row)

    def save(self, community_id: CommunityId, rules: CommunityRules) -> None:
        self._session.execute(
            update(CommunityRulesRow)
            .where(CommunityRulesRow.community_id == community_id)
            .values(**_values(rules))
        )


class PostgresRuleChangeRepository:
    """Works inside the caller's session and transaction; it never commits. It offers no
    update or delete: the audit is never changed."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, change: RuleChange) -> None:
        self._session.execute(
            insert(RuleChangeRow).values(
                id=change.id,
                community_id=change.community_id,
                rule=change.rule.value,
                previous_value=change.previous,
                new_value=change.new,
                changed_by=change.changed_by,
                by_platform=change.by_platform,
                changed_at=change.changed_at,
            )
        )

    def list(self, community_id: CommunityId) -> list[RuleChange]:
        rows = self._session.scalars(
            select(RuleChangeRow)
            .where(RuleChangeRow.community_id == community_id)
            .order_by(RuleChangeRow.changed_at.desc(), RuleChangeRow.rule)
        )
        return [
            RuleChange(
                id=RuleChangeId(row.id),
                community_id=CommunityId(row.community_id),
                rule=RuleName(row.rule),
                previous=row.previous_value,
                new=row.new_value,
                changed_by=row.changed_by,
                by_platform=row.by_platform,
                changed_at=row.changed_at.astimezone(UTC),
            )
            for row in rows
        ]

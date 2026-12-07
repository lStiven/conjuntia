"""communities.community_rules and rule_change under row-level security, as the application
role; rule_change is append-only."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import CursorResult, Engine, delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_rules_repository import (
    PostgresRuleChangeRepository,
    PostgresRulesRepository,
)
from mi_conjunto.communities.adapters.tables import CommunityRulesRow, RuleChangeRow
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.rules import (
    INT_RANGES,
    CommunityRules,
    LotteryFrequency,
    RuleChange,
    RuleChangeId,
    RuleName,
)
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.community_context import set_community_context

from .test_unit_isolation import NOW, new_community, rls_violation

ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")
GRANTS_SQL = Path(__file__).resolve().parents[3] / "scripts" / "app-role-grants.sql"


def change(community_id: CommunityId) -> RuleChange:
    return RuleChange(
        RuleChangeId(uuid4()), community_id, RuleName.MIN_NOTICE_DAYS, "15", "20", ACCOUNT, NOW
    )


def changed(session_factory: sessionmaker[Session], context: UUID, rules: CommunityRules) -> None:
    with session_factory.begin() as session:
        set_community_context(session, context)
        repository = PostgresRulesRepository(session)
        repository.lock(CommunityId(context))
        repository.save(CommunityId(context), rules)
        PostgresRuleChangeRepository(session).add(change(CommunityId(context)))


@pytest.fixture
def two(session_factory: sessionmaker[Session]) -> tuple[CommunityId, CommunityId]:
    a = new_community(session_factory, "900123456-8")
    b = new_community(session_factory, "800197268-4")
    changed(session_factory, a, CommunityRules(min_notice_days=20))
    changed(session_factory, b, CommunityRules(min_notice_days=30))
    return a, b


def test_unfiltered_reads_as_a_never_return_rows_of_b(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    with session_factory() as session:
        set_community_context(session, a)
        assert session.scalars(select(CommunityRulesRow.community_id)).all() == [a]
        assert session.scalars(select(RuleChangeRow.community_id)).all() == [a]
        assert PostgresRulesRepository(session).get(a) == CommunityRules(min_notice_days=20)


def test_without_context_nothing_is_read_or_written(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    with session_factory() as session:
        for table in (CommunityRulesRow, RuleChangeRow):
            assert session.scalar(select(func.count()).select_from(table)) == 0
        # With no visible row it never answers the defaults: it fails closed.
        with pytest.raises(RuntimeError, match="under that community's context"):
            PostgresRulesRepository(session).get(a)
        with rls_violation():
            PostgresRuleChangeRepository(session).add(change(a))
    with session_factory() as session, rls_violation():
        PostgresRulesRepository(session).lock(a)


def test_rules_of_another_community_are_never_answered_as_defaults(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    c = new_community(session_factory, "860002964-4")  # never changed: its row does not exist
    with session_factory() as session:
        set_community_context(session, a)
        for other in (b, c):
            with pytest.raises(RuntimeError, match="under that community's context"):
                PostgresRulesRepository(session).get(other)
    with session_factory() as session:
        set_community_context(session, c)
        assert PostgresRulesRepository(session).get(c) == CommunityRules()


def test_writes_for_another_community_are_rejected(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, b = two
    with rls_violation(), session_factory.begin() as session:
        set_community_context(session, a)
        PostgresRuleChangeRepository(session).add(change(b))
    with session_factory.begin() as session:
        set_community_context(session, a)
        # B's row is invisible: the update touches nothing, and moving A's row to B fails.
        moved = session.execute(
            update(CommunityRulesRow)
            .where(CommunityRulesRow.community_id == b)
            .values(min_notice_days=60)
        )
        assert isinstance(moved, CursorResult)
        assert moved.rowcount == 0
    with rls_violation(), session_factory.begin() as session:
        set_community_context(session, a)
        session.execute(update(CommunityRulesRow).values(community_id=b))
    with session_factory() as session:
        set_community_context(session, b)
        assert PostgresRulesRepository(session).get(b) == CommunityRules(min_notice_days=30)


@pytest.mark.parametrize("rule", list(INT_RANGES))
def test_the_database_ranges_are_the_domain_ranges(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId], rule: RuleName
) -> None:
    a, _ = two
    low, high = INT_RANGES[rule]
    for accepted in (low, high):
        with session_factory.begin() as session:
            set_community_context(session, a)
            session.execute(update(CommunityRulesRow).values({rule.value: accepted}))
    for rejected in (low - 1, high + 1):
        with (
            pytest.raises(IntegrityError, match=f"ck_community_rules_{rule}_range"),
            session_factory.begin() as session,
        ):
            set_community_context(session, a)
            session.execute(update(CommunityRulesRow).values({rule.value: rejected}))


def test_the_database_rejects_unknown_frequencies_and_rules(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    for frequency in LotteryFrequency:
        with session_factory.begin() as session:
            set_community_context(session, a)
            session.execute(update(CommunityRulesRow).values(lottery_frequency=frequency.value))
    with (
        pytest.raises(IntegrityError, match="ck_community_rules_lottery_frequency_allowed"),
        session_factory.begin() as session,
    ):
        set_community_context(session, a)
        session.execute(update(CommunityRulesRow).values(lottery_frequency="monthly"))
    with (
        pytest.raises(IntegrityError, match="ck_rule_change_rule_known"),
        session_factory.begin() as session,
    ):
        set_community_context(session, a)
        session.execute(
            insert(RuleChangeRow).values(
                id=uuid4(),
                community_id=a,
                rule="whatever",
                previous_value="1",
                new_value="2",
                changed_by=ACCOUNT,
                changed_at=NOW,
            )
        )


def test_the_application_role_can_neither_rewrite_nor_delete_the_audit(
    session_factory: sessionmaker[Session], two: tuple[CommunityId, CommunityId]
) -> None:
    a, _ = two
    for statement in (update(RuleChangeRow).values(new_value="60"), delete(RuleChangeRow)):
        with session_factory() as session:
            set_community_context(session, a)
            with pytest.raises(ProgrammingError, match="permission denied"):
                session.execute(statement)
    with session_factory() as session:
        set_community_context(session, a)
        assert session.scalars(select(RuleChangeRow.new_value)).all() == ["20"]


def test_running_the_grants_again_does_not_restore_update_or_delete(
    owner_engine: Engine, session_factory: sessionmaker[Session]
) -> None:
    app_role = DatabaseSettings().sqlalchemy_app_url().username
    with owner_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.role_name', :name, true)"), {"name": app_role}
        )
        connection.connection.cursor().execute(GRANTS_SQL.read_text(encoding="utf-8"))
        privileges = {
            privilege: connection.scalar(
                text("SELECT has_table_privilege(:role, 'communities.rule_change', :p)"),
                {"role": app_role, "p": privilege},
            )
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
        }
    assert privileges == {"SELECT": True, "INSERT": True, "UPDATE": False, "DELETE": False}

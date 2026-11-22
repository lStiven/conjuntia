"""communities.coefficient_change under row-level security, run as the application role."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_coefficient_change_repository import (
    PostgresCoefficientChangeRepository,
)
from mi_conjunto.communities.adapters.tables import CoefficientChangeRow
from mi_conjunto.communities.domain.coefficient_change import (
    CoefficientChange,
    CoefficientChangeId,
)
from mi_conjunto.communities.domain.community import CommunityId
from mi_conjunto.communities.domain.unit import UnitId
from mi_conjunto.settings import DatabaseSettings
from mi_conjunto.shared.adapters.community_context import set_community_context

from .test_unit_isolation import NOW, insert_as, new_community, rls_violation, unit

ACCOUNT = UUID("00000000-0000-4000-8000-0000000000aa")
GRANTS_SQL = Path(__file__).resolve().parents[3] / "scripts" / "app-role-grants.sql"


def change(community_id: CommunityId, unit_id: UnitId) -> CoefficientChange:
    return CoefficientChange(
        id=CoefficientChangeId(uuid4()),
        community_id=community_id,
        unit_id=unit_id,
        previous=Decimal("1.5"),
        new=Decimal(2),
        changed_by=ACCOUNT,
        changed_at=NOW,
    )


def audited(
    session_factory: sessionmaker[Session], context: UUID, value: CoefficientChange
) -> None:
    with session_factory.begin() as session:
        set_community_context(session, context)
        PostgresCoefficientChangeRepository(session).add(value)


def two_with_units(
    session_factory: sessionmaker[Session],
) -> tuple[CommunityId, UnitId, CommunityId, UnitId]:
    a = new_community(session_factory, "900123456-8")
    b = new_community(session_factory, "800197268-4")
    in_a, in_b = unit(a), unit(b)
    assert insert_as(session_factory, a, in_a)
    assert insert_as(session_factory, b, in_b)
    return a, in_a.id, b, in_b.id


def test_unfiltered_reads_as_a_never_return_changes_of_b(
    session_factory: sessionmaker[Session],
) -> None:
    a, unit_a, b, unit_b = two_with_units(session_factory)
    audited(session_factory, a, change(a, unit_a))
    audited(session_factory, b, change(b, unit_b))
    with session_factory() as session:
        set_community_context(session, a)
        rows = session.scalars(select(CoefficientChangeRow.community_id)).all()
    assert rows == [a]


def test_without_context_nothing_is_read_or_written(
    session_factory: sessionmaker[Session],
) -> None:
    a, unit_a, _, _ = two_with_units(session_factory)
    audited(session_factory, a, change(a, unit_a))
    with session_factory() as session:
        count = select(func.count()).select_from(CoefficientChangeRow)
        assert session.scalar(count) == 0
        with rls_violation():
            PostgresCoefficientChangeRepository(session).add(change(a, unit_a))


def test_a_change_for_another_community_is_rejected(
    session_factory: sessionmaker[Session],
) -> None:
    a, _, b, unit_b = two_with_units(session_factory)
    with rls_violation():
        audited(session_factory, a, change(b, unit_b))


def test_a_change_cannot_point_at_a_unit_of_another_community(
    session_factory: sessionmaker[Session],
) -> None:
    a, _, _, unit_b = two_with_units(session_factory)
    # Its own community_id passes RLS; the composite foreign key stops the foreign unit.
    with pytest.raises(IntegrityError, match="fk_coefficient_change_community_id_unit"):
        audited(session_factory, a, change(a, unit_b))


def test_the_application_role_can_neither_rewrite_nor_delete_the_audit(
    session_factory: sessionmaker[Session],
) -> None:
    a, unit_a, _, _ = two_with_units(session_factory)
    audited(session_factory, a, change(a, unit_a))
    for statement in (
        update(CoefficientChangeRow).values(changed_by=uuid4()),
        delete(CoefficientChangeRow),
    ):
        with session_factory() as session:
            set_community_context(session, a)
            with pytest.raises(ProgrammingError, match="permission denied"):
                session.execute(statement)
    with session_factory() as session:
        set_community_context(session, a)
        assert session.scalars(select(CoefficientChangeRow.changed_by)).all() == [ACCOUNT]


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
                text("SELECT has_table_privilege(:role, 'communities.coefficient_change', :p)"),
                {"role": app_role, "p": privilege},
            )
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
        }
    assert privileges == {"SELECT": True, "INSERT": True, "UPDATE": False, "DELETE": False}

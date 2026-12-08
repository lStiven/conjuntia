"""The reaction to residents' `LeaseEnding`: owners are asked to confirm, the tenant is told."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.main import subscribe_reactions
from mi_conjunto.notifications.adapters.postgres_notifications import PostgresNotifications
from mi_conjunto.notifications.adapters.reactions import NoticeOfLeaseEnding
from mi_conjunto.residents.api import LeaseEnding, LeaseNotRenewing, PersonId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.adapters.events import EventBus
from mi_conjunto.shared.api import ManualClock

COMMUNITY = uuid4()
# 11 March 2026, 00:00 in Bogotá: the lease ended on the 10th.
ENDS = datetime(2026, 3, 11, 5, tzinfo=UTC)


def event(owners: list[UUID], tenant: UUID, *, not_renewing: bool = False) -> LeaseEnding:
    return LeaseEnding(
        CommunityId(COMMUNITY),
        UnitId(uuid4()),
        PersonId(tenant),
        tuple(PersonId(o) for o in owners),
        ENDS,
        not_renewing,
    )


def queued(
    session_factory: sessionmaker[Session],
) -> dict[str, list[str]]:
    """Each notification's subject (and body) against the persons it is queued for."""
    with session_factory() as session:
        set_community_context(session, COMMUNITY)
        rows = session.execute(
            text("SELECT payload->>'notification_id', payload->>'person_id' FROM shared.job")
        ).all()
        found: dict[str, list[str]] = {}
        for notification, person in rows:
            message = PostgresNotifications(session).message_of(COMMUNITY, UUID(notification))
            assert message is not None
            found.setdefault(f"{message.subject}|{message.body}", []).append(person)
    return found


def test_owners_confirm_and_the_tenant_is_told_the_day_it_ends(
    open_resident: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> None:
    owners = [open_resident(COMMUNITY, f"dueno{n}@example.com") for n in range(2)]
    tenant = open_resident(COMMUNITY, "inquilino@example.com")
    with session_factory.begin() as session:
        set_community_context(session, COMMUNITY)
        NoticeOfLeaseEnding(ManualClock(ENDS))(session, event(owners, tenant))

    sent = queued(session_factory)

    assert len(sent) == 2
    [for_owners] = [k for k in sent if k.startswith("Confirme")]
    [for_tenant] = [k for k in sent if k.startswith("Su contrato")]
    assert sorted(sent[for_owners]) == sorted(str(o) for o in owners)
    assert sent[for_tenant] == [str(tenant)]
    assert "10 de marzo de 2026" in for_owners  # the last day, in Colombian time
    assert "10 de marzo de 2026" in for_tenant
    assert "Nada se renueva solo" in for_owners


def test_a_lease_marked_not_renewing_asks_nobody_to_confirm(
    open_resident: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> None:
    owner = open_resident(COMMUNITY, "dueno@example.com")
    tenant = open_resident(COMMUNITY, "inquilino@example.com")
    with session_factory.begin() as session:
        set_community_context(session, COMMUNITY)
        NoticeOfLeaseEnding(ManualClock(ENDS))(session, event([owner], tenant, not_renewing=True))

    [only] = queued(session_factory)

    assert only.startswith("Su contrato")
    assert "no se renovará" in only


def test_a_unit_without_owners_still_tells_the_tenant(
    open_resident: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> None:
    tenant = open_resident(COMMUNITY, "inquilino@example.com")
    with session_factory.begin() as session:
        set_community_context(session, COMMUNITY)
        NoticeOfLeaseEnding(ManualClock(ENDS))(session, event([], tenant))

    assert len(queued(session_factory)) == 1


def test_the_composition_root_subscribes_the_reaction(
    open_resident: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> None:
    tenant = open_resident(COMMUNITY, "inquilino@example.com")
    bus = EventBus()
    subscribe_reactions(bus, ManualClock(ENDS))

    with session_factory.begin() as session:
        set_community_context(session, COMMUNITY)
        bus.publisher(session).publish(event([], tenant))

    assert len(queued(session_factory)) == 1


def test_marking_not_renewing_tells_the_tenant_at_once(
    open_resident: Callable[..., UUID], session_factory: sessionmaker[Session]
) -> None:
    tenant = open_resident(COMMUNITY, "inquilino@example.com")
    bus = EventBus()
    subscribe_reactions(bus, ManualClock(ENDS))

    with session_factory.begin() as session:
        set_community_context(session, COMMUNITY)
        bus.publisher(session).publish(
            LeaseNotRenewing(CommunityId(COMMUNITY), UnitId(uuid4()), PersonId(tenant), ENDS)
        )

    [only] = queued(session_factory)
    assert only.startswith("Su contrato de arriendo no se renovará")
    assert "10 de marzo de 2026" in only

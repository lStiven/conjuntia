"""(C) rules of gatehouse's QR codes against PostgreSQL, with simultaneous sessions
(gatehouse `CLAUDE.md`, "Tests (C)"): one entry per code, a void racing a scan, and the unit's
cap under simultaneous issues."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.gatehouse.integration.support import build, short_codes
from tests.residents.integration.support import NOW

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    CommunityUnits,
    PostgresGateRepository,
    PostgresQrRepository,
)
from mi_conjunto.gatehouse.application.ports import TooManyActive
from mi_conjunto.gatehouse.application.visitor_qrs import VisitorQrs
from mi_conjunto.gatehouse.domain.visit import Gate, GateId, QrId, QrStatus, VisitorId, VisitQr
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date

ISSUER = UUID(int=9)


def a_qr(community: CommunityId, unit: UnitId) -> VisitQr:
    return VisitQr(
        id=QrId(uuid4()),
        community_id=community,
        unit_id=unit,
        visitor_id=VisitorId(uuid4()),
        issued_by=ISSUER,
        valid_on=local_date(NOW),
        status=QrStatus.ACTIVE,
        issued_at=NOW,
    )


def prepared(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
    gates: int = 2,
) -> tuple[CommunityId, UnitId, QrId, list[GateId]]:
    building = build(session_factory, open_account, clock)
    qr = a_qr(building.community, building.unit)
    ids: list[GateId] = []
    with session_factory.begin() as session:
        set_community_context(session, building.community)
        PostgresQrRepository(session).add(qr, "Juan", None)
        for n in range(gates):
            gate = Gate(GateId(uuid4()), building.community, f"G{n}")
            assert PostgresGateRepository(session).add(gate)
            ids.append(gate.id)
    return building.community, building.unit, qr.id, ids


def entries(session_factory: sessionmaker[Session], community: CommunityId) -> int:
    with session_factory() as session:
        set_community_context(session, community)
        return int(session.scalar(text("SELECT count(*) FROM gatehouse.qr_entry")) or 0)


def test_the_same_code_scanned_at_two_gates_at_once_lets_one_person_in_once(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community, _, qr_id, gates = prepared(session_factory, open_account, clock)
    start = Barrier(len(gates))

    def scan(gate: GateId) -> bool:
        with session_factory() as session:
            set_community_context(session, community)
            start.wait()
            won = PostgresQrRepository(session).claim_entry(community, qr_id, gate, NOW)
            session.commit()
            return won

    with ThreadPoolExecutor(max_workers=len(gates)) as pool:
        outcomes = sorted(pool.map(scan, gates))

    assert outcomes == [False, True]
    assert entries(session_factory, community) == 1


def test_a_void_and_a_scan_of_the_same_code_at_once_are_ordered_by_the_row_lock(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    results: set[tuple[bool, bool]] = set()
    community, unit, _, gates = prepared(session_factory, open_account, clock, gates=1)
    for _ in range(8):
        qr = a_qr(community, unit)
        with session_factory.begin() as session:
            set_community_context(session, community)
            PostgresQrRepository(session).add(qr, "Juan", None)
        before = entries(session_factory, community)
        start = Barrier(2)

        def scan(qr_id: QrId = qr.id, start: Barrier = start) -> bool:
            with session_factory() as session:
                set_community_context(session, community)
                start.wait()
                won = PostgresQrRepository(session).claim_entry(community, qr_id, gates[0], NOW)
                session.commit()
                return won

        def void(qr_id: QrId = qr.id, start: Barrier = start) -> bool:
            with session_factory() as session:
                set_community_context(session, community)
                start.wait()
                done = PostgresQrRepository(session).void(community, qr_id, NOW, "test")
                session.commit()
                return done

        with ThreadPoolExecutor(max_workers=2) as pool:
            scanning, voiding = pool.submit(scan), pool.submit(void)
            entered, voided = scanning.result(), voiding.result()
        results.add((entered, voided))
        # The void always answers; a scan that lost to it is refused, never both without order.
        assert voided
        assert entries(session_factory, community) == before + (1 if entered else 0)
        with session_factory() as session:
            set_community_context(session, community)
            view = PostgresQrRepository(session).get(community, qr.id)
            assert view is not None and view.qr.status is QrStatus.VOID
    assert results <= {(True, True), (False, True)}


def test_two_issues_at_once_never_pass_the_units_cap(
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    clock: ManualClock,
) -> None:
    community, unit, _, _ = prepared(session_factory, open_account, clock)
    cap = 10
    with session_factory.begin() as session:
        set_community_context(session, community)
        repo = PostgresQrRepository(session)
        for _ in range(cap - 2):  # with the prepared code, one place is left
            repo.add(a_qr(community, unit), "Fill", None)
    competitors = 4
    start = Barrier(competitors)

    def issue(n: int) -> str:
        with session_factory() as session:
            set_community_context(session, community)
            use = VisitorQrs(
                PostgresQrRepository(session), CommunityUnits(session), short_codes(session), clock
            )
            start.wait()
            try:
                use.issue(community, unit, uuid4(), f"V{n}", local_date(clock.now()), None)
            except TooManyActive:
                session.rollback()
                return "rejected"
            session.commit()
            return "issued"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(issue, range(competitors)))

    assert outcomes == ["issued", "rejected", "rejected", "rejected"]
    with session_factory() as session:
        set_community_context(session, community)
        stored = session.scalar(
            text("SELECT count(*) FROM gatehouse.visit_qr WHERE status = 'active'")
        )
    assert stored == cap

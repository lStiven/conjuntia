"""Short codes without a database: six digits per code, none repeated in a unit, and what a
wrong one costs."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from tests.gatehouse.unit.test_temporary_passes import FakePasses, temporary_passes
from tests.gatehouse.unit.test_use_cases import (
    COMMUNITY,
    KEYS,
    NOW,
    PERSON,
    TODAY,
    UNIT,
    FakeQrs,
    FakeUnits,
    issue,
    visitor_qrs,
)

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.ports import TooManyWrongCodes, UnitNotFound
from mi_conjunto.gatehouse.application.short_codes import TypedCodes, UnitShortCodes
from mi_conjunto.gatehouse.domain.short_code import (
    MAX_FAILURES_PER_ACCOUNT,
    MAX_FAILURES_PER_UNIT,
    WINDOW,
    RecentFailures,
    ShortCodes,
)
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.gatehouse.domain.visit import PassId, QrId
from mi_conjunto.shared.api import ManualClock

CODES = ShortCodes(KEYS)
GUARD = uuid4()


class Qrs:
    def __init__(self, *ids: UUID) -> None:
        self._ids = ids

    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrId]:
        return [QrId(i) for i in self._ids]


class Passes:
    def __init__(self, *ids: UUID) -> None:
        self._ids = ids

    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassId]:
        return (
            [PassId(i) for i in self._ids] if (community_id, unit_id) == (COMMUNITY, UNIT) else []
        )


class FakeFailures:
    def __init__(self) -> None:
        self.rows: list[tuple[UnitId, UUID, datetime]] = []
        self.turns: list[tuple[CommunityId, UnitId, UUID]] = []

    def take_turn(self, community_id: CommunityId, unit_id: UnitId, account_id: UUID) -> None:
        self.turns.append((community_id, unit_id, account_id))

    def recent(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, since: datetime
    ) -> RecentFailures:
        recent = [r for r in self.rows if r[2] >= since]
        return RecentFailures(
            by_unit=sum(r[0] == unit_id for r in recent),
            by_account=sum(r[1] == account_id for r in recent),
        )

    def record(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, at: datetime
    ) -> None:
        self.rows.append((unit_id, account_id, at))


def colliding_pair() -> tuple[UUID, UUID]:
    """Two ids with the same short code: about a thousand draws, by the birthday paradox."""
    seen: dict[str, UUID] = {}
    n = 0
    while True:
        n += 1
        candidate = UUID(int=n)
        code = CODES.of(COMMUNITY, candidate)
        if code in seen:
            return seen[code], candidate
        seen[code] = candidate


def test_a_short_code_is_six_digits_that_depend_on_the_id_the_community_and_the_key() -> None:
    ids = [UUID(int=n) for n in range(300)]
    codes = [CODES.of(COMMUNITY, i) for i in ids]

    assert all(len(c) == 6 and c.isascii() and c.isdigit() for c in codes)
    assert any(c.startswith("0") for c in codes)  # the leading zeros are kept
    assert len(set(codes)) > 290
    assert codes == [CODES.of(COMMUNITY, i) for i in ids]
    assert CODES.of(uuid4(), ids[0]) != codes[0]
    assert ShortCodes(GatehouseKeys.derive("z" * 40)).of(COMMUNITY, ids[0]) != codes[0]
    assert KEYS.short_code not in {KEYS.qr, KEYS.temporary_pass, KEYS.document, KEYS.address}


@pytest.mark.parametrize("taken_by", ["qr", "pass"])
def test_a_new_id_never_repeats_a_short_code_of_the_unit(taken_by: str) -> None:
    first, second = colliding_pair()
    free = uuid4()
    draws = iter([second, free])
    codes = UnitShortCodes(
        Qrs(first) if taken_by == "qr" else Qrs(),
        Passes(first) if taken_by == "pass" else Passes(),
        KEYS,
        lambda: next(draws),
    )

    assert codes.new_id(COMMUNITY, UNIT) == free


def test_a_short_code_finds_the_code_or_the_pass_it_stands_for() -> None:
    qrs, passes, clock = FakeQrs(), FakePasses(), ManualClock(NOW)
    qr = issue(visitor_qrs(qrs, FakeUnits(), clock)).qr
    issued = (
        temporary_passes(passes, FakeUnits(), clock)
        .issue(COMMUNITY, UNIT, PERSON, "Ana", TODAY, None)
        .temporary_pass
    )
    codes = UnitShortCodes(qrs, passes, KEYS)

    assert codes.token(COMMUNITY, UNIT, CODES.of(COMMUNITY, qr.id)) == QrTokens(KEYS).issue(
        COMMUNITY, qr.id
    )
    assert codes.token(COMMUNITY, UNIT, CODES.of(COMMUNITY, issued.id)) == PassTokens(KEYS).issue(
        COMMUNITY, issued.id
    )
    assert codes.token(COMMUNITY, UnitId(uuid4()), CODES.of(COMMUNITY, qr.id)) is None


def test_a_short_code_of_two_visitors_is_never_a_guess_between_them() -> None:
    first, second = colliding_pair()
    codes = UnitShortCodes(Qrs(first), Passes(second), KEYS)

    assert codes.token(COMMUNITY, UNIT, CODES.of(COMMUNITY, first)) is None


class Gate:
    def __init__(self) -> None:
        self.qr = uuid4()
        self.right = CODES.of(COMMUNITY, self.qr)
        self.wrong = f"{(int(self.right) + 1) % 10**6:06d}"
        self.failures = FakeFailures()
        self.clock = ManualClock(NOW)
        self.use = TypedCodes(
            UnitShortCodes(Qrs(self.qr), Passes(), KEYS),
            FakeUnits(),
            self.failures,
            self.clock,
        )

    def type(self, code: str, unit: UnitId = UNIT, account: UUID = GUARD) -> str | None:
        return self.use.token(COMMUNITY, unit, account, code)


def test_only_a_code_with_no_match_counts_as_a_failure() -> None:
    gate = Gate()

    assert gate.type(gate.right) == QrTokens(KEYS).issue(COMMUNITY, gate.qr)
    assert gate.failures.rows == []
    assert gate.type(gate.wrong) is None
    assert gate.failures.rows == [(UNIT, GUARD, NOW)]
    assert gate.failures.turns == [(COMMUNITY, UNIT, GUARD)] * 2


def test_a_unit_waits_after_five_wrong_codes_and_the_right_one_waits_too() -> None:
    gate = Gate()
    for _ in range(MAX_FAILURES_PER_UNIT):
        assert gate.type(gate.wrong, account=uuid4()) is None

    with pytest.raises(TooManyWrongCodes) as refused:
        gate.type(gate.right)
    assert refused.value.wait == WINDOW == timedelta(minutes=15)
    assert len(gate.failures.rows) == 5
    assert gate.type(gate.right, unit=UnitId(uuid4())) is not None  # another unit goes on

    gate.clock.advance(WINDOW + timedelta(seconds=1))
    assert gate.type(gate.right) is not None


def test_an_account_waits_after_twenty_wrong_codes_across_units() -> None:
    gate = Gate()
    for _ in range(MAX_FAILURES_PER_ACCOUNT):
        assert gate.type(gate.wrong, unit=UnitId(uuid4())) is None

    with pytest.raises(TooManyWrongCodes):
        gate.type(gate.right)
    assert gate.type(gate.right, account=uuid4()) is not None  # another guard goes on


def test_an_unknown_unit_is_not_a_failure() -> None:
    failures = FakeFailures()
    use = TypedCodes(
        UnitShortCodes(Qrs(), Passes(), KEYS),
        FakeUnits(exists=False),
        failures,
        ManualClock(NOW),
    )

    with pytest.raises(UnitNotFound):
        use.token(COMMUNITY, UNIT, GUARD, "123456")
    assert failures.rows == []

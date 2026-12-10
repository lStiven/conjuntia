"""The rotating attendance code and the entry rules (`domain/attendance.py`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.attendance import (
    CODE_SECONDS,
    EntryClosed,
    NotOpen,
    check_can_register,
    code_is_valid,
    current_code,
)
from mi_conjunto.communities.api import CommunityId

SEED = b"s" * 32
ASSEMBLY = AssemblyId(uuid4())
NOW = datetime(2027, 1, 20, 15, 0, 5, tzinfo=UTC)


def _assembly(status: AssemblyStatus = AssemblyStatus.OPEN, limit: int | None = None) -> Assembly:
    return Assembly(
        id=ASSEMBLY,
        community_id=CommunityId(uuid4()),
        title="Ordinaria",
        location=None,
        scheduled_at=NOW,
        status=status,
        convened_by=uuid4(),
        created_at=NOW,
        notice_queued_at=NOW,
        whatsapp_text="",
        opened_at=NOW,
        units_confirmed=1,
        coefficient_total=Decimal(100),
        rules={} if limit is None else {"assembly_entry_limit_minutes": limit},
        attendance_seed=SEED,
    )


def test_the_code_is_stable_inside_a_window_and_changes_with_the_next() -> None:
    first = current_code(SEED, ASSEMBLY, NOW)

    assert current_code(SEED, ASSEMBLY, NOW + timedelta(seconds=10)).value == first.value
    assert current_code(SEED, ASSEMBLY, first.valid_until).value != first.value
    assert first.valid_until - NOW <= timedelta(seconds=CODE_SECONDS)


def test_the_code_depends_on_the_seed_and_on_the_assembly() -> None:
    code = current_code(SEED, ASSEMBLY, NOW).value

    assert current_code(b"t" * 32, ASSEMBLY, NOW).value != code
    assert current_code(SEED, AssemblyId(uuid4()), NOW).value != code


def test_the_current_and_the_previous_window_are_accepted_and_nothing_older() -> None:
    code = current_code(SEED, ASSEMBLY, NOW).value

    assert code_is_valid(SEED, ASSEMBLY, code, NOW)
    assert code_is_valid(SEED, ASSEMBLY, code, NOW + timedelta(seconds=CODE_SECONDS))  # previous
    assert not code_is_valid(SEED, ASSEMBLY, code, NOW + timedelta(seconds=2 * CODE_SECONDS))


def test_a_wrong_code_a_blank_one_and_another_seeds_are_refused() -> None:
    other = current_code(b"t" * 32, ASSEMBLY, NOW).value

    for bad in ("", "   ", "AAAAAAAAAAAAAAAA", other):
        assert not code_is_valid(SEED, ASSEMBLY, bad, NOW)


def test_the_code_is_read_without_caring_for_case_or_spaces() -> None:
    code = current_code(SEED, ASSEMBLY, NOW).value

    assert code_is_valid(SEED, ASSEMBLY, f" {code.lower()} ", NOW)


def test_attendance_needs_an_open_assembly() -> None:
    for status in (AssemblyStatus.CONVENED, AssemblyStatus.CLOSED, AssemblyStatus.CANCELLED):
        with pytest.raises(NotOpen):
            check_can_register(_assembly(status), NOW)
    check_can_register(_assembly(), NOW)


def test_the_entry_limit_counts_from_the_opening_and_zero_means_none() -> None:
    check_can_register(_assembly(limit=0), NOW + timedelta(days=3))  # no limit
    check_can_register(_assembly(limit=30), NOW + timedelta(minutes=30))  # exactly at the limit
    with pytest.raises(EntryClosed) as closed:
        check_can_register(_assembly(limit=30), NOW + timedelta(minutes=30, seconds=1))
    assert closed.value.minutes == 30


def test_a_code_with_other_characters_is_just_invalid_never_an_error() -> None:
    for odd in ("É", "ñandú", "\u0000", "コード", "A" * 64):
        assert not code_is_valid(SEED, ASSEMBLY, odd, NOW)

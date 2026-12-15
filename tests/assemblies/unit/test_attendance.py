"""The rotating attendance code (`domain/attendance.py`).

The windows a code is accepted in, an open assembly and the entry limit are checked
through the API in tests/assemblies/integration.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.attendance import (
    CODE_SECONDS,
    code_is_valid,
    current_code,
)

SEED = b"s" * 32
ASSEMBLY = AssemblyId(uuid4())
NOW = datetime(2027, 1, 20, 15, 0, 5, tzinfo=UTC)


def test_the_code_is_stable_inside_a_window_and_changes_with_the_next() -> None:
    first = current_code(SEED, ASSEMBLY, NOW)

    assert current_code(SEED, ASSEMBLY, NOW + timedelta(seconds=10)).value == first.value
    assert current_code(SEED, ASSEMBLY, first.valid_until).value != first.value
    assert first.valid_until - NOW <= timedelta(seconds=CODE_SECONDS)


def test_the_code_depends_on_the_seed_and_on_the_assembly() -> None:
    code = current_code(SEED, ASSEMBLY, NOW).value

    assert current_code(b"t" * 32, ASSEMBLY, NOW).value != code
    assert current_code(SEED, AssemblyId(uuid4()), NOW).value != code


def test_the_code_is_read_without_caring_for_case_or_spaces() -> None:
    code = current_code(SEED, ASSEMBLY, NOW).value

    assert code_is_valid(SEED, ASSEMBLY, f" {code.lower()} ", NOW)


def test_a_code_with_other_characters_is_just_invalid_never_an_error() -> None:
    for odd in ("É", "ñandú", "\u0000", "コード", "A" * 64):
        assert not code_is_valid(SEED, ASSEMBLY, odd, NOW)

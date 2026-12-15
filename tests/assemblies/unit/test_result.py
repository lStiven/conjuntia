"""Majority policies and the result of a question (M11.5), pure."""

from __future__ import annotations

from decimal import Decimal

from mi_conjunto.assemblies.domain.question import Majority
from mi_conjunto.assemblies.domain.result import (
    OptionTotal,
    build_result,
    result_from_json,
)
from mi_conjunto.assemblies.domain.vote import VoteOption


def _counted(yes: str, no: str, blank: str = "0") -> dict[VoteOption, OptionTotal]:
    return {
        VoteOption.YES: OptionTotal(1, Decimal(yes)),
        VoteOption.NO: OptionTotal(1, Decimal(no)),
        VoteOption.BLANK: OptionTotal(1, Decimal(blank)),
    }


def _build(majority: Majority, yes: str, no: str, present: str = "75", blank: str = "0"):  # type: ignore[no-untyped-def]
    return build_result(
        majority,
        _counted(yes, no, blank),
        participated=3,
        stored=3,
        quorum_coefficient=Decimal(present),
    )


def test_a_simple_majority_needs_more_yes_than_no_and_ignores_blank() -> None:
    assert _build(Majority.SIMPLE, "25", "20", blank="30").approved
    assert not _build(Majority.SIMPLE, "20", "25").approved
    assert not _build(Majority.SIMPLE, "25", "25").approved  # a tie does not approve


def test_a_qualified_majority_is_seventy_percent_of_the_present_coefficients() -> None:
    assert _build(Majority.QUALIFIED, "52.5", "0", present="75").approved  # exactly 70 %
    assert not _build(Majority.QUALIFIED, "52.4", "0", present="75").approved
    assert not _build(Majority.QUALIFIED, "50", "5", present="100").approved  # more yes than no


def test_the_saved_result_reads_back_equal() -> None:
    result = _build(Majority.QUALIFIED, "52.5", "10", present="75")
    assert result_from_json(result.as_json()) == result

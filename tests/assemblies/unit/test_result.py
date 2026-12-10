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


def test_a_result_with_missing_options_counts_them_as_zero() -> None:
    result = build_result(
        Majority.SIMPLE,
        {VoteOption.YES: OptionTotal(2, Decimal("50"))},
        participated=2,
        stored=2,
        quorum_coefficient=Decimal(75),
    )
    assert result.no.votes == 0 and result.blank.coefficient == 0
    assert result.approved and result.consistent


def test_the_result_is_inconsistent_when_counted_and_stored_differ() -> None:
    differing = build_result(
        Majority.SIMPLE,
        _counted("25", "25"),
        participated=3,
        stored=4,
        quorum_coefficient=Decimal(75),
    )
    fewer_participations = build_result(
        Majority.SIMPLE,
        _counted("25", "25"),
        participated=2,
        stored=3,
        quorum_coefficient=Decimal(75),
    )
    assert not differing.consistent and not fewer_participations.consistent


def test_the_saved_result_reads_back_equal() -> None:
    result = _build(Majority.QUALIFIED, "52.5", "10", present="75")
    assert result_from_json(result.as_json()) == result

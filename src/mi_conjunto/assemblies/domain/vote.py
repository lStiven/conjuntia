"""Votes (M11.4). Pure: no clock, no I/O.

One vote per unit and question, weighted by the unit's coefficient (rule 7). The insert decides
under concurrency; when it writes nothing, `refusal_for` says why, after the fact, from what the
database then holds: an identical earlier vote, a different one, a closed question or a unit
that may not vote.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from mi_conjunto.assemblies.domain.question import Ballot, Question, QuestionStatus
from mi_conjunto.shared.api import DomainError


class VoteOption(StrEnum):
    YES = "yes"
    NO = "no"
    BLANK = "blank"


class VoteRefused(DomainError):
    """A rule stops this vote from being recorded."""


class NotYourUnit(VoteRefused):
    def __init__(self) -> None:
        super().__init__("Only an owner of the unit, or the holder of its proxy, votes for it")


class UnitMayNotVote(VoteRefused):
    def __init__(self) -> None:
        super().__init__(
            "The unit had outstanding items at the deadline: it attends but does not vote"
        )


class UnitNotPresent(VoteRefused):
    def __init__(self) -> None:
        super().__init__("The unit has not registered its attendance")


class QuestionClosed(VoteRefused):
    def __init__(self) -> None:
        super().__init__("The question is not open for votes")


class DifferentVote(VoteRefused):
    def __init__(self) -> None:
        super().__init__("This unit already voted differently on this question")


class AlreadyVoted(VoteRefused):
    def __init__(self) -> None:
        super().__init__(
            "This unit already voted on this secret question; a secret vote is never shown "
            "or changed"
        )


@dataclass(frozen=True, slots=True)
class UnitStanding:
    """What the assembly copied about a unit, and whether it is present."""

    copied: bool
    may_vote: bool
    present: bool


def refusal_for(
    question: Question,
    *,
    earlier: VoteOption | None,
    participated: bool,
    standing: UnitStanding,
    option: VoteOption,
) -> VoteRefused | None:
    """Why a vote wrote nothing, or `None` when it is an identical retry of an open ballot
    (answered 200). `earlier`: the option of the unit's open-ballot vote; `participated`: it
    already voted on a secret ballot (whose option is not kept)."""
    if question.ballot is Ballot.OPEN and earlier is not None:
        return None if earlier is option else DifferentVote()
    if question.ballot is Ballot.SECRET and participated:
        return AlreadyVoted()
    if question.status is not QuestionStatus.OPEN:
        return QuestionClosed()
    if not standing.copied:
        return NotYourUnit()
    if not standing.may_vote:
        return UnitMayNotVote()
    if not standing.present:
        return UnitNotPresent()
    return QuestionClosed()  # unreachable in practice: the insert only fails for these reasons

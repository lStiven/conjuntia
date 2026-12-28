"""Questions of an assembly and the rules that open them (M11.4). Pure: no clock, no I/O.

A question is drafted, then opened, then closed, never reopened. It opens only while the
assembly is open and with quorum, measured at that instant (rule 12) over the coefficients that
were copied when the assembly opened: strictly more than half of their total (Ley 675, art. 45).
Quorum is a policy class so the lawyer's answer replaces one class and not the flow.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, NewType, Protocol
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyStatus
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.shared.api import DomainError

QuestionId = NewType("QuestionId", UUID)

TEXT_MAX_LENGTH: Final = 1000


class Majority(StrEnum):
    SIMPLE = "simple"  # more yes than no, by coefficient
    QUALIFIED = "qualified"  # at least 70 % of the coefficients present at the start


class Ballot(StrEnum):
    OPEN = "open"  # who voted what is recorded, per unit
    SECRET = "secret"  # only the totals are; nothing links a unit to an option


class QuestionStatus(StrEnum):
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class Question:
    id: QuestionId
    community_id: UUID
    assembly_id: UUID
    position: int
    text: str
    majority: Majority
    ballot: Ballot
    status: QuestionStatus
    created_at: datetime
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    quorum_coefficient: Decimal | None = None  # what was present when it opened
    result: dict[str, object] | None = None  # the official result, saved when it closed


class InvalidQuestion(DomainError):
    """A text that is empty or too long."""


class QuestionRefused(Refusal):
    """A rule stops this question from being created, opened or closed."""


class AssemblyNotOpen(QuestionRefused):
    reason = AssemblyReason.ASSEMBLY_NOT_OPEN

    def __init__(self) -> None:
        super().__init__("The assembly is not open")


class AssemblyNotConvened(QuestionRefused):
    reason = AssemblyReason.ASSEMBLY_NOT_CONVENED

    def __init__(self) -> None:
        super().__init__("Only an assembly still waiting to open can be cancelled")


class AssemblyFinished(QuestionRefused):
    reason = AssemblyReason.ASSEMBLY_FINISHED

    def __init__(self) -> None:
        super().__init__("The assembly is closed or cancelled: no more questions")


class NotDraft(QuestionRefused):
    reason = AssemblyReason.QUESTION_NOT_DRAFT

    def __init__(self) -> None:
        super().__init__("The question is not waiting to open")


class NotOpen(QuestionRefused):
    reason = AssemblyReason.QUESTION_NOT_OPEN

    def __init__(self) -> None:
        super().__init__("The question is not open")


class AnotherQuestionOpen(QuestionRefused):
    reason = AssemblyReason.ANOTHER_QUESTION_OPEN

    def __init__(self) -> None:
        super().__init__("Another question is open: close it before opening this one")


class NotStarted(QuestionRefused):
    reason = AssemblyReason.QUESTION_NOT_STARTED

    def __init__(self) -> None:
        super().__init__("The question has not opened yet: it has no result")


class OpenQuestionRemains(QuestionRefused):
    reason = AssemblyReason.QUESTION_STILL_OPEN

    def __init__(self) -> None:
        super().__init__("A question is still open: close it before closing the assembly")


class NoQuorum(QuestionRefused):
    reason = AssemblyReason.NO_QUORUM

    def __init__(self, present: Decimal, total: Decimal) -> None:
        super().__init__(
            f"No quorum: the units present hold {present} % of {total} %, and more than half "
            "is needed"
        )
        self.present = present
        self.total = total


class QuorumPolicy(Protocol):
    def reached(self, present: Decimal, total: Decimal) -> bool: ...


class MoreThanHalf:
    """Ley 675 de 2001, art. 45 (read in sentence C-738 de 2002): more than half of the
    community's coefficients, measured against the real sum loaded, not against 100. Units with
    outstanding items that are present count (rule 8 only affects the vote)."""

    def reached(self, present: Decimal, total: Decimal) -> bool:
        return present * 2 > total


QUORUM: Final = MoreThanHalf()


def clean_text(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned or len(cleaned) > TEXT_MAX_LENGTH:
        raise InvalidQuestion(f"The question needs between 1 and {TEXT_MAX_LENGTH} characters")
    return cleaned


def check_can_draft(assembly: Assembly) -> None:
    """Questions are drafted before and during the assembly, never after it."""
    if assembly.status in (AssemblyStatus.CLOSED, AssemblyStatus.CANCELLED):
        raise AssemblyFinished


def check_can_open(
    assembly: Assembly,
    question: Question,
    *,
    present: Decimal,
    policy: QuorumPolicy = QUORUM,
) -> Decimal:
    """What a question needs to open; returns the coefficient present, to be saved. Raises
    `AssemblyNotOpen`, `NotDraft` or `NoQuorum`."""
    if assembly.status is not AssemblyStatus.OPEN:
        raise AssemblyNotOpen
    if question.status is not QuestionStatus.DRAFT:
        raise NotDraft
    total = assembly.coefficient_total
    assert total is not None  # an open assembly copied its total
    if not policy.reached(present, total):
        raise NoQuorum(present, total)
    return present

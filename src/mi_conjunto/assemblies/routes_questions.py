"""FastAPI endpoints of questions and votes (M11.4), under an assembly.

`events.convene` drafts, opens and closes questions; whoever may read the assembly
reads them, and an owner, or the holder of its proxy, votes for a unit.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    PostgresAssemblyRepository,
    PostgresProxyRepository,
    PostgresQuestionRepository,
    PostgresVoteRepository,
    ResidentsOwners,
)
from mi_conjunto.assemblies.application.ports import QuestionNotFound
from mi_conjunto.assemblies.application.questions import Questions
from mi_conjunto.assemblies.application.results import ResultCache, Results
from mi_conjunto.assemblies.application.voting import Voting
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.question import (
    TEXT_MAX_LENGTH,
    Ballot,
    Majority,
    Question,
    QuestionId,
    QuestionStatus,
)
from mi_conjunto.assemblies.domain.result import OptionTotal, Result
from mi_conjunto.assemblies.domain.vote import (
    NotYourUnit,
    VoteOption,
)
from mi_conjunto.assemblies.routes_errors import (
    ANSWERED,
    OWN_FORBIDDEN,
    acting_person,
    conflict,
    http_error,
)
from mi_conjunto.assemblies.routes_reading import reader_of, reading
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.residents.api import (
    COMMUNITY_ACCESS_RESPONSES,
    Actor,
    CommunityAccess,
    Permission,
)
from mi_conjunto.shared.api import AppClock, DbSession, ErrorResponse, UnprocessableResponse

router = APIRouter(
    prefix="/communities/{community_id}/assemblies/{assembly_id}/questions",
    tags=["assemblies"],
)

Convener = Annotated[Actor, CommunityAccess(Permission.EVENTS_CONVENE)]
Member = Annotated[Actor, CommunityAccess()]

_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **COMMUNITY_ACCESS_RESPONSES,
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
    **conflict("The assembly or the question is not in the state this needs"),
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": UnprocessableResponse,
        "description": "An invalid text, majority, ballot or option",
    },
}
_READ_ERRORS: Final[dict[int | str, dict[str, object]]] = {**_ERRORS, **OWN_FORBIDDEN}
_VOTE_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    **_ERRORS,
    status.HTTP_403_FORBIDDEN: {
        **OWN_FORBIDDEN[status.HTTP_403_FORBIDDEN],
        "description": (
            "Not an owner of the unit or the holder of its proxy; the unit may not vote "
            "(outstanding items); the unit has not registered its attendance; or, as a text, "
            "the account lacks access to the community"
        ),
    },
}


class QuestionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=TEXT_MAX_LENGTH)
    majority: Majority
    ballot: Ballot


class QuestionResponse(BaseModel):
    id: UUID
    position: int
    text: str
    majority: str  # `simple` or `qualified` (70 % of the coefficients present at the start)
    ballot: str  # `open` or `secret`
    status: str  # `draft`, `open` or `closed`
    opened_at: datetime | None
    closed_at: datetime | None
    quorum_coefficient: str | None  # the percentage present when it opened, as text


class OptionTotalResponse(BaseModel):
    votes: int
    coefficient: str  # the percentage of the community's coefficients, as text


class ResultResponse(BaseModel):
    question_id: UUID
    status: str  # `open` (counted now) or `closed` (the official result, saved at closing)
    official: bool
    # `null` on a secret ballot while it is open: a total that moves with each vote would
    # reveal how the unit that just voted chose. They are published when it closes.
    yes: OptionTotalResponse | None
    no: OptionTotalResponse | None
    blank: OptionTotalResponse | None
    participated: int  # units that voted
    quorum_coefficient: str  # what was present when the question opened
    approved: bool | None  # by the question's majority, over what was counted
    consistent: bool  # what was counted is what is stored; `false` raises an alert


class UnitVoteResponse(BaseModel):
    unit_id: UUID
    option: str | None  # `null` on a secret ballot: only that the unit voted


class VoteRequest(BaseModel):
    unit_id: UUID
    option: VoteOption


class VoteResponse(BaseModel):
    question_id: UUID
    unit_id: UUID
    option: str | None  # `null` on a secret ballot: it is never given back


def _response(question: Question) -> QuestionResponse:
    quorum = question.quorum_coefficient
    return QuestionResponse(
        id=question.id,
        position=question.position,
        text=question.text,
        majority=question.majority.value,
        ballot=question.ballot.value,
        status=question.status.value,
        opened_at=question.opened_at,
        closed_at=question.closed_at,
        quorum_coefficient=None if quorum is None else f"{quorum:f}",
    )


_CACHE = ResultCache()  # live results, one count a second per question in this process


def _total(total: OptionTotal) -> OptionTotalResponse:
    return OptionTotalResponse(votes=total.votes, coefficient=f"{total.coefficient:f}")


def _result_response(question: Question, result: Result, *, official: bool) -> ResultResponse:
    hidden = question.ballot is Ballot.SECRET and question.status is QuestionStatus.OPEN
    return ResultResponse(
        question_id=question.id,
        status=question.status.value,
        official=official,
        yes=None if hidden else _total(result.yes),
        no=None if hidden else _total(result.no),
        blank=None if hidden else _total(result.blank),
        participated=result.participated,
        quorum_coefficient=f"{result.quorum_coefficient:f}",
        approved=None if hidden else result.approved,
        consistent=result.consistent,
    )


def _results(session: DbSession, clock: AppClock) -> Results:
    return Results(
        PostgresQuestionRepository(session), PostgresVoteRepository(session), clock, _CACHE
    )


def _questions(session: DbSession, clock: AppClock) -> Questions:
    return Questions(
        PostgresAssemblyRepository(session),
        PostgresQuestionRepository(session),
        PostgresVoteRepository(session),
        clock,
    )


def _voting(session: DbSession, clock: AppClock) -> Voting:
    return Voting(
        PostgresQuestionRepository(session),
        PostgresVoteRepository(session),
        PostgresProxyRepository(session),
        ResidentsOwners(session),
        clock,
    )


def _of_assembly(
    questions: Questions, actor: Actor, assembly_id: UUID, question_id: UUID
) -> Question:
    """The question, only if it belongs to the assembly in the path."""
    question = questions.get(CommunityId(actor.community_id), QuestionId(question_id))
    if question.assembly_id != assembly_id:
        raise QuestionNotFound("Question not found")
    return question


@router.post("", status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def draft_question(
    assembly_id: UUID, body: QuestionRequest, actor: Convener, session: DbSession, clock: AppClock
) -> QuestionResponse:
    """Drafts a question for the assembly, before or during it; it opens with quorum."""
    try:
        drafted = _questions(session, clock).draft(
            CommunityId(actor.community_id),
            AssemblyId(assembly_id),
            text=body.text,
            majority=body.majority,
            ballot=body.ballot,
        )
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    return _response(drafted)


@router.get("", responses=_READ_ERRORS)
def list_questions(
    assembly_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> list[QuestionResponse]:
    """The assembly's questions in order, with their state."""
    try:
        reading(session, clock).assembly(
            CommunityId(actor.community_id), AssemblyId(assembly_id), reader_of(actor)
        )
        found = _questions(session, clock).list(
            CommunityId(actor.community_id), AssemblyId(assembly_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return [_response(question) for question in found]


@router.post("/{question_id}/open", responses=_ERRORS)
def open_question(
    assembly_id: UUID, question_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> QuestionResponse:
    """Opens the question for votes if the units present hold more than half of the
    coefficients (rule 12), measured now; 409 `no_quorum` otherwise. One question is open at a
    time."""
    questions = _questions(session, clock)
    try:
        _of_assembly(questions, actor, assembly_id, question_id)
        opened = questions.open(CommunityId(actor.community_id), QuestionId(question_id))
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    return _response(opened)


@router.post("/{question_id}/close", responses=_ERRORS)
def close_question(
    assembly_id: UUID, question_id: UUID, actor: Convener, session: DbSession, clock: AppClock
) -> QuestionResponse:
    """Closes the question: votes in flight finish, later ones are refused (rule 10)."""
    questions = _questions(session, clock)
    try:
        _of_assembly(questions, actor, assembly_id, question_id)
        closed = questions.close(CommunityId(actor.community_id), QuestionId(question_id))
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    return _response(closed)


@router.get("/{question_id}/result", responses=_READ_ERRORS)
def question_result(
    assembly_id: UUID, question_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> ResultResponse:
    """The totals by option, weighted by coefficient: counted now while the question is open
    (polled; the count is cached for one second), the official saved result once it closed. On
    a secret ballot that is still open the option totals and `approved` are `null`: show
    `participated` until it closes. 409 for a question that has not opened."""
    try:
        reading(session, clock).assembly(
            CommunityId(actor.community_id), AssemblyId(assembly_id), reader_of(actor)
        )
        _of_assembly(_questions(session, clock), actor, assembly_id, question_id)
        found = _results(session, clock).of(
            CommunityId(actor.community_id), QuestionId(question_id)
        )
    except ANSWERED as error:
        raise http_error(error) from error
    return _result_response(found.question, found.result, official=found.official)


@router.get("/{question_id}/votes", responses=_READ_ERRORS)
def question_votes(
    assembly_id: UUID, question_id: UUID, actor: Member, session: DbSession, clock: AppClock
) -> list[UnitVoteResponse]:
    """Who voted. The convener reads every unit (and, on an open ballot, what each chose, for
    the minutes); a resident reads the units they own or hold a proxy for. A secret ballot
    never gives an option, to anyone."""
    community, assembly, reader = (
        CommunityId(actor.community_id),
        AssemblyId(assembly_id),
        reader_of(actor),
    )
    rule = reading(session, clock)
    units: frozenset[UnitId] | None = None
    try:
        rule.assembly(community, assembly, reader)
        if not reader.convenes:
            units = reader.owned | {p.unit_id for p in rule.held(community, reader, assembly)}
        _of_assembly(_questions(session, clock), actor, assembly_id, question_id)
        found = _results(session, clock).votes_of(community, QuestionId(question_id), units)
    except ANSWERED as error:
        raise http_error(error) from error
    return [
        UnitVoteResponse(unit_id=unit, option=None if option is None else option.value)
        for unit, option in found
    ]


@router.post(
    "/{question_id}/vote",
    status_code=status.HTTP_201_CREATED,
    responses={
        **_VOTE_ERRORS,
        status.HTTP_200_OK: {
            "model": VoteResponse,
            "description": "An identical retry: the vote was already recorded",
        },
    },
)
def cast_vote(
    assembly_id: UUID,
    question_id: UUID,
    body: VoteRequest,
    actor: Member,
    session: DbSession,
    clock: AppClock,
    response: Response,
) -> VoteResponse:
    """One vote per unit and question, weighted by the unit's coefficient. 201 when recorded,
    200 for an identical retry of an open ballot, 409 for a different vote (or any repeat of a
    secret ballot, whose option is never kept) and for a new vote on a question that is not
    open (an identical retry of an open-ballot vote still answers 200 after it closed)."""
    try:
        person = acting_person(actor, NotYourUnit())
        _of_assembly(_questions(session, clock), actor, assembly_id, question_id)
        cast = _voting(session, clock).cast(
            CommunityId(actor.community_id),
            QuestionId(question_id),
            unit_id=UnitId(body.unit_id),
            person_id=person,
            option=body.option,
        )
    except ANSWERED as error:
        raise http_error(error) from error
    session.commit()
    if not cast.created:
        response.status_code = status.HTTP_200_OK
    return VoteResponse(
        question_id=question_id,
        unit_id=body.unit_id,
        option=None if cast.option is None else cast.option.value,
    )

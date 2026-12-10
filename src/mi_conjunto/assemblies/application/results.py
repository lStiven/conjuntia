"""The live and the official result of a question (M11.5).

While a question is open the result is counted from the votes on each query, with a one second
cache so many residents polling cost one count a second. When it closes, the result is saved in
the question (`Questions.close`) and is what every later reading returns. Every count compares
what it added up with what is stored and logs a structured warning, without any option, when
they differ.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from mi_conjunto.assemblies.application.ports import (
    QuestionNotFound,
    QuestionRepository,
    VoteRepository,
)
from mi_conjunto.assemblies.domain.question import NotStarted, Question, QuestionId, QuestionStatus
from mi_conjunto.assemblies.domain.result import Result, build_result, result_from_json
from mi_conjunto.assemblies.domain.vote import VoteOption
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock

logger = logging.getLogger(__name__)

CACHE_TTL: Final = timedelta(seconds=1)


class ResultCache:
    """A process-wide cache of live results, by community and question, valid for a second."""

    def __init__(self, ttl: timedelta = CACHE_TTL) -> None:
        self._ttl = ttl
        self._entries: dict[tuple[CommunityId, QuestionId], tuple[datetime, Result]] = {}

    def get(self, key: tuple[CommunityId, QuestionId], now: datetime) -> Result | None:
        found = self._entries.get(key)
        if found is None or now - found[0] >= self._ttl:
            return None
        return found[1]

    def put(self, key: tuple[CommunityId, QuestionId], now: datetime, result: Result) -> None:
        self._entries[key] = (now, result)


@dataclass(frozen=True, slots=True)
class QuestionResult:
    question: Question
    result: Result
    official: bool  # saved when the question closed, never recounted


def count_result(votes: VoteRepository, community_id: CommunityId, question: Question) -> Result:
    """Counts the question's votes and warns when what was counted is not what is stored."""
    assert question.quorum_coefficient is not None  # only an opened question has votes
    counted, participated, stored = votes.counted(community_id, question)
    result = build_result(
        question.majority,
        counted,
        participated=participated,
        stored=stored,
        quorum_coefficient=question.quorum_coefficient,
    )
    if not result.consistent:
        # Ids and figures only: never an option, a unit or a person.
        logger.warning(
            "assemblies.result_mismatch",
            extra={
                "community_id": str(community_id),
                "question_id": str(question.id),
                "counted_votes": sum(t.votes for t in (result.yes, result.no, result.blank)),
                "stored_votes": stored,
                "participated": participated,
            },
        )
    return result


class Results:
    def __init__(
        self,
        questions: QuestionRepository,
        votes: VoteRepository,
        clock: Clock,
        cache: ResultCache,
    ) -> None:
        self._questions = questions
        self._votes = votes
        self._clock = clock
        self._cache = cache

    def of(self, community_id: CommunityId, question_id: QuestionId) -> QuestionResult:
        """Raises `QuestionNotFound`, or `NotStarted` for a question not opened yet."""
        question = self._questions.get(community_id, question_id)
        if question is None:
            raise QuestionNotFound("Question not found")
        if question.status is QuestionStatus.DRAFT:
            raise NotStarted
        if question.status is QuestionStatus.CLOSED and question.result is not None:
            return QuestionResult(question, result_from_json(question.result), official=True)
        now = self._clock.now()
        key = (community_id, question_id)
        cached = self._cache.get(key, now)
        if cached is not None:
            return QuestionResult(question, cached, official=False)
        result = count_result(self._votes, community_id, question)
        self._cache.put(key, now, result)
        return QuestionResult(question, result, official=False)

    def votes_of(
        self, community_id: CommunityId, question_id: QuestionId, units: Collection[UnitId] | None
    ) -> list[tuple[UnitId, VoteOption | None]]:
        """Who voted and, on an open ballot, what they chose; `units` limits it (a resident
        reads their own). Raises `QuestionNotFound`."""
        question = self._questions.get(community_id, question_id)
        if question is None:
            raise QuestionNotFound("Question not found")
        return self._votes.votes_of(community_id, question, units)

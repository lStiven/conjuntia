"""Drafting, opening and closing the questions of an assembly (M11.4).

Opening checks quorum at that instant (rule 12) and is one conditional update, so two
simultaneous openings have one winner; closing is one conditional update that waits for the
votes in flight (they hold a share lock on the question) and leaves later votes refused.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    QuestionNotFound,
    QuestionRepository,
    VoteRepository,
)
from mi_conjunto.assemblies.application.results import count_result
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.question import (
    AnotherQuestionOpen,
    Ballot,
    Majority,
    NotDraft,
    NotOpen,
    Question,
    QuestionId,
    QuestionStatus,
    check_can_draft,
    check_can_open,
    clean_text,
)
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class Questions:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        questions: QuestionRepository,
        votes: VoteRepository,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._assemblies = assemblies
        self._questions = questions
        self._votes = votes
        self._clock = clock
        self._new_id = new_id

    def draft(
        self,
        community_id: CommunityId,
        assembly_id: AssemblyId,
        *,
        text: str,
        majority: Majority,
        ballot: Ballot,
    ) -> Question:
        """Raises `AssemblyNotFound`, `InvalidQuestion` or `AssemblyFinished`."""
        # A share lock: closing the assembly waits for this, so no draft lands after it closed.
        assembly = self._assemblies.get_shared(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        check_can_draft(assembly)
        return self._questions.add(
            Question(
                id=QuestionId(self._new_id()),
                community_id=community_id,
                assembly_id=assembly_id,
                position=0,  # given out when it is written
                text=clean_text(text),
                majority=majority,
                ballot=ballot,
                status=QuestionStatus.DRAFT,
                created_at=self._clock.now(),
            )
        )

    def list(self, community_id: CommunityId, assembly_id: AssemblyId) -> Sequence[Question]:
        if self._assemblies.get(community_id, assembly_id) is None:
            raise AssemblyNotFound("Assembly not found")
        return self._questions.list(community_id, assembly_id)

    def get(self, community_id: CommunityId, question_id: QuestionId) -> Question:
        question = self._questions.get(community_id, question_id)
        if question is None:
            raise QuestionNotFound("Question not found")
        return question

    def open(self, community_id: CommunityId, question_id: QuestionId) -> Question:
        """Raises `QuestionNotFound`, `AssemblyNotOpen`, `NotDraft`, `NoQuorum` or
        `AnotherQuestionOpen`; nothing is written then."""
        question = self.get(community_id, question_id)
        # A share lock on the assembly: closing it (a conditional update) waits for this.
        assembly = self._assemblies.get_shared(community_id, AssemblyId(question.assembly_id))
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        present = self._questions.present_coefficient(community_id, assembly.id)
        check_can_open(assembly, question, present=present)  # attendance only ever grows
        if self._questions.another_is_open(community_id, assembly.id):
            raise AnotherQuestionOpen
        if not self._questions.open(community_id, question_id, at=self._clock.now()):
            # Lost a race: say why from what is there now.
            current = self.get(community_id, question_id)
            raise NotDraft if current.status is not QuestionStatus.DRAFT else AnotherQuestionOpen
        return self.get(community_id, question_id)

    def close(self, community_id: CommunityId, question_id: QuestionId) -> Question:
        """Closes it and saves the official result, in this transaction. Raises
        `QuestionNotFound` or `NotOpen`."""
        self.get(community_id, question_id)
        if not self._questions.close(community_id, question_id, at=self._clock.now()):
            raise NotOpen
        # Closing waited for the votes in flight and refuses the ones that come after, so what
        # is counted now is final.
        closed = self.get(community_id, question_id)
        result = count_result(self._votes, community_id, closed)
        self._questions.save_result(community_id, question_id, result.as_json())
        return self.get(community_id, question_id)

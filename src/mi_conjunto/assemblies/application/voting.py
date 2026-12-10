"""Casting a vote (M11.4).

Who votes for a unit is checked first, from the caller and the unit alone: an owner, or the
holder of the unit's granted proxy while that proxy's grantor still owns it. The write is one
insert, `ON CONFLICT DO NOTHING`, that only succeeds for an open question and a unit that was
copied, may vote and is present. Only when it writes nothing is the database read again, to say
why: an identical retry (200), a different vote or a closed question (409), a unit that may not
vote (403).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from mi_conjunto.assemblies.application.ports import (
    Owners,
    ProxyRepository,
    QuestionNotFound,
    QuestionRepository,
    VoteRepository,
)
from mi_conjunto.assemblies.domain.assembly import AssemblyId
from mi_conjunto.assemblies.domain.question import Ballot, QuestionId
from mi_conjunto.assemblies.domain.vote import NotYourUnit, VoteOption, VoteRefused, refusal_for
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class Cast:
    created: bool  # False: an identical vote was already there
    option: VoteOption | None  # `None` on a secret ballot: it is never given back


class Voting:
    def __init__(
        self,
        questions: QuestionRepository,
        votes: VoteRepository,
        proxies: ProxyRepository,
        owners: Owners,
        clock: Clock,
    ) -> None:
        self._questions = questions
        self._votes = votes
        self._proxies = proxies
        self._owners = owners
        self._clock = clock

    def cast(
        self,
        community_id: CommunityId,
        question_id: QuestionId,
        *,
        unit_id: UnitId,
        person_id: UUID,
        option: VoteOption,
    ) -> Cast:
        """Raises `QuestionNotFound` or a `VoteRefused`; nothing is written then."""
        question = self._questions.get(community_id, question_id)
        if question is None:
            raise QuestionNotFound("Question not found")
        self._check_may_stand_for(
            community_id, AssemblyId(question.assembly_id), unit_id, person_id
        )
        shown = option if question.ballot is Ballot.OPEN else None
        if self._votes.cast(community_id, question, unit_id, person_id, option):
            return Cast(created=True, option=shown)
        # Nothing was written: read what is there now to say why.
        current = self._questions.get(community_id, question_id)
        assert current is not None  # it was just read in this transaction
        refusal = refusal_for(
            current,
            earlier=self._votes.earlier_option(community_id, question_id, unit_id),
            participated=self._votes.has_participated(community_id, question_id, unit_id),
            standing=self._votes.standing(community_id, AssemblyId(question.assembly_id), unit_id),
            option=option,
        )
        if refusal is not None:
            raise refusal
        return Cast(created=False, option=shown)

    def _check_may_stand_for(
        self, community_id: CommunityId, assembly_id: AssemblyId, unit_id: UnitId, person_id: UUID
    ) -> None:
        now = self._clock.now()
        if self._owners.is_owner(community_id, person_id, unit_id, now):
            return
        proxy = self._proxies.granted_for_unit(community_id, assembly_id, unit_id)
        if (
            proxy is not None
            and proxy.grantee_person == person_id
            # A proxy is the owner's: it stops counting the moment they stop being one.
            and self._owners.is_owner(community_id, proxy.grantor_person, unit_id, now)
        ):
            return
        raise NotYourUnit


__all__ = ["Cast", "VoteRefused", "Voting"]

"""The minutes of a closed assembly (M11.6).

Asking for them queues a job (a PDF is slow work that must not hold up other communities); the
job reads what the assembly stored, draws the PDF and writes it once. Both the request and the
job are safe to repeat: the minutes are one row per assembly.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    AttendanceRepository,
    MinutesQueue,
    MinutesRepository,
    MinutesSources,
    QuestionRepository,
    VoteRepository,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.minutes import (
    AssemblyNotClosed,
    AttendanceLine,
    MinutesData,
    MinutesId,
    QuestionLine,
    StoredMinutes,
)
from mi_conjunto.assemblies.domain.question import Ballot, QuestionId, QuestionStatus
from mi_conjunto.assemblies.domain.result import result_from_json
from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.shared.api import Clock, DomainError

Renderer = Callable[[MinutesData], bytes]


class MinutesNotReady(DomainError):
    """The job has not written them yet."""


class Minutes:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        attendance: AttendanceRepository,
        questions: QuestionRepository,
        votes: VoteRepository,
        sources: MinutesSources,
        stored: MinutesRepository,
        queue: MinutesQueue,
        render: Renderer,
        clock: Clock,
    ) -> None:
        self._assemblies = assemblies
        self._attendance = attendance
        self._questions = questions
        self._votes = votes
        self._sources = sources
        self._stored = stored
        self._queue = queue
        self._render = render
        self._clock = clock

    def _closed(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        assembly = self._assemblies.get(community_id, assembly_id)
        if assembly is None:
            raise AssemblyNotFound("Assembly not found")
        if assembly.status is not AssemblyStatus.CLOSED:
            raise AssemblyNotClosed
        return assembly

    def request(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        """Queues the minutes unless they exist. `True`: they are already written."""
        self._closed(community_id, assembly_id)
        if self._stored.exists(community_id, assembly_id):
            return True
        self._queue.enqueue(community_id, assembly_id, now=self._clock.now())
        return False

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> StoredMinutes:
        if self._assemblies.get(community_id, assembly_id) is None:
            raise AssemblyNotFound("Assembly not found")
        found = self._stored.get(community_id, assembly_id)
        if found is None:
            raise MinutesNotReady("The minutes are not ready yet")
        return found

    def generate(self, community_id: CommunityId, assembly_id: AssemblyId) -> bool:
        """The job: writes the minutes unless they exist. `True` if this call wrote them."""
        assembly = self._closed(community_id, assembly_id)
        if self._stored.exists(community_id, assembly_id):
            return False
        data = self._data(assembly)
        content = self._render(data)
        return self._stored.add(
            StoredMinutes(
                id=MinutesId(uuid4()),
                community_id=community_id,
                assembly_id=assembly_id,
                content=content,
                sha256=hashlib.sha256(content).hexdigest(),
                generated_at=data.generated_at,
            )
        )

    def _data(self, assembly: Assembly) -> MinutesData:
        community_id, assembly_id = assembly.community_id, assembly.id
        assert assembly.opened_at is not None and assembly.closed_at is not None
        assert assembly.coefficient_total is not None and assembly.units_confirmed is not None
        coefficients = self._sources.coefficients(community_id, assembly_id)
        arrivals = self._attendance.list(community_id, assembly_id)
        questions = [
            q
            for q in self._questions.list(community_id, assembly_id)
            if q.status is QuestionStatus.CLOSED and q.result is not None
        ]
        shown: dict[QuestionId, list[tuple[UnitId, str]]] = {
            q.id: [
                (unit, option.value)
                for unit, option in self._votes.votes_of(community_id, q, None)
                if option is not None
            ]
            if q.ballot is Ballot.OPEN
            else []
            for q in questions
        }
        labels = self._sources.labels(
            community_id,
            {a.unit_id for a in arrivals} | {unit for votes in shown.values() for unit, _ in votes},
        )
        lines: list[QuestionLine] = []
        for question in questions:
            assert question.result is not None
            assert question.opened_at is not None and question.closed_at is not None
            assert question.quorum_coefficient is not None
            votes = sorted((labels.get(unit, "?"), option) for unit, option in shown[question.id])
            lines.append(
                QuestionLine(
                    position=question.position,
                    text=question.text,
                    majority=question.majority,
                    ballot=question.ballot,
                    opened_at=question.opened_at,
                    closed_at=question.closed_at,
                    quorum_coefficient=question.quorum_coefficient,
                    result=result_from_json(question.result),
                    unit_votes=tuple(votes),
                )
            )
        return MinutesData(
            community=self._sources.community_name(community_id),
            title=assembly.title,
            location=assembly.location,
            scheduled_at=assembly.scheduled_at,
            opened_at=assembly.opened_at,
            closed_at=assembly.closed_at,
            units_total=assembly.units_confirmed,
            coefficient_total=assembly.coefficient_total,
            attendance=tuple(
                AttendanceLine(
                    unit=labels.get(a.unit_id, "?"),
                    coefficient=coefficients.get(a.unit_id, Decimal(0)),
                    arrived_at=a.arrived_at,
                    method=a.method,
                    by_proxy=a.representing_person_id is not None,
                )
                for a in arrivals
            ),
            questions=tuple(lines),
            generated_at=self._clock.now(),
        )

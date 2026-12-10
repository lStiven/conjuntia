"""Closing an assembly (M11.5).

The conditional update that turns `open` into `closed` takes the assembly row, so it waits for
whoever is opening a question (they hold a share lock on it) and a question cannot open after
it. With a question still open the closing is refused and nothing is written.
"""

from __future__ import annotations

from mi_conjunto.assemblies.application.ports import (
    AssemblyClosings,
    AssemblyNotFound,
    AssemblyRepository,
    QuestionRepository,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.assemblies.domain.question import (
    AssemblyNotConvened,
    AssemblyNotOpen,
    OpenQuestionRemains,
)
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class CloseAssembly:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        closings: AssemblyClosings,
        questions: QuestionRepository,
        clock: Clock,
    ) -> None:
        self._assemblies = assemblies
        self._closings = closings
        self._questions = questions
        self._clock = clock

    def __call__(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        """Raises `AssemblyNotFound`, `AssemblyNotOpen` or `OpenQuestionRemains`; the caller
        rolls back, so nothing is written then."""
        if self._assemblies.get(community_id, assembly_id) is None:
            raise AssemblyNotFound("Assembly not found")
        if not self._closings.claim(community_id, assembly_id, at=self._clock.now()):
            raise AssemblyNotOpen
        if self._questions.another_is_open(community_id, assembly_id):
            raise OpenQuestionRemains
        closed = self._assemblies.get(community_id, assembly_id)
        assert closed is not None  # it was just read in this transaction
        return closed


class CancelAssembly:
    """Cancels an assembly that has not opened (a postponed meeting is cancelled and convened
    again). One conditional update decides against a simultaneous opening."""

    def __init__(self, assemblies: AssemblyRepository, closings: AssemblyClosings) -> None:
        self._assemblies = assemblies
        self._closings = closings

    def __call__(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        """Raises `AssemblyNotFound` or `AssemblyNotConvened`."""
        if self._assemblies.get(community_id, assembly_id) is None:
            raise AssemblyNotFound("Assembly not found")
        if not self._closings.cancel(community_id, assembly_id):
            raise AssemblyNotConvened
        cancelled = self._assemblies.get(community_id, assembly_id)
        assert cancelled is not None
        return cancelled

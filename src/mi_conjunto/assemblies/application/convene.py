"""Convening an assembly (M11.1): the row and its notice, in the caller's transaction.

The notice is queued through `notifications` in the same transaction as the assembly, so a
failure leaves neither, and a successful commit leaves one queued send per owner: nobody gets it
twice, and nothing is sent inside the request.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    NoRecipients,
    Notices,
    Rules,
)
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, convene
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class Assemblies:
    def __init__(
        self,
        assemblies: AssemblyRepository,
        rules: Rules,
        notices: Notices,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._assemblies = assemblies
        self._rules = rules
        self._notices = notices
        self._clock = clock
        self._new_id = new_id

    def convene(
        self,
        community_id: CommunityId,
        by: UUID,
        *,
        title: str,
        location: str | None,
        scheduled_at: datetime,
    ) -> Assembly:
        """Raises `InvalidAssembly`, `NoticeTooShort` (communities) or `NoRecipients`; nothing is
        written then."""
        now = self._clock.now()
        assembly, texts = convene(
            assembly_id=AssemblyId(self._new_id()),
            community_id=community_id,
            title=title,
            location=location,
            scheduled_at=scheduled_at,
            convened_by=by,
            rules=self._rules(community_id),
            now=now,
        )
        recipients = self._notices.audience(community_id, now)
        if not recipients:
            raise NoRecipients("The community has no owners to send the notice to")
        self._assemblies.add(assembly)
        self._notices.send(community_id, recipients, texts.subject, texts.body)
        return assembly

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly:
        found = self._assemblies.get(community_id, assembly_id)
        if found is None:
            raise AssemblyNotFound("Assembly not found")
        return found

    def list(self, community_id: CommunityId, limit: int) -> list[Assembly]:
        return list(self._assemblies.list(community_id, limit))

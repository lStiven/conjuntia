"""Convening an assembly (M11.1): the row and its notice, in the caller's transaction.

The client sends an idempotency key (M11.2): the same request repeated, even at the same
instant, creates one assembly and queues one notice. PostgreSQL decides: a unique
`(community_id, idempotency_key)` and `INSERT ... ON CONFLICT DO NOTHING`; the notice is queued
only by the request whose insert wrote the row.

The notice is queued through `notifications` in the same transaction as the assembly, so a
failure leaves neither, and a successful commit leaves one queued send per owner: nobody gets it
twice, and nothing is sent inside the request.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from mi_conjunto.assemblies.application.ports import (
    AssemblyRepository,
    NoRecipients,
    Notices,
    Rules,
)
from mi_conjunto.assemblies.domain.assembly import (
    Assembly,
    AssemblyId,
    IdempotencyKeyReused,
    convene,
    same_request,
)
from mi_conjunto.communities.api import CommunityId, earliest_event_at
from mi_conjunto.shared.api import Clock


@dataclass(frozen=True, slots=True)
class Convened:
    assembly: Assembly
    created: bool  # False: the request was a repeat and nothing new was written or sent


@dataclass(frozen=True, slots=True)
class Notice:
    min_days: int
    earliest_at: datetime  # moves with the clock: one computed earlier is already too soon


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

    def notice(self, community_id: CommunityId) -> Notice:
        """What a date must respect if the assembly is convened now."""
        rules = self._rules(community_id)
        return Notice(rules.min_notice_days, earliest_event_at(self._clock.now(), rules))

    def convene(
        self,
        community_id: CommunityId,
        by: UUID,
        *,
        idempotency_key: str,
        title: str,
        location: str | None,
        scheduled_at: datetime,
    ) -> Convened:
        """Creates the assembly and queues its notice, or, when the key was already used for
        the same request, returns that assembly without sending anything again.

        Raises `InvalidAssembly`, `NoticeTooShort` (communities), `NoRecipients` or
        `IdempotencyKeyReused` (the key was used for a different request); nothing is written
        then."""

        def repeated(earlier: Assembly) -> Convened:
            if not same_request(
                earlier,
                title=title,
                location=location,
                scheduled_at=scheduled_at,
                convened_by=by,
            ):
                raise IdempotencyKeyReused
            return Convened(earlier, created=False)

        earlier = self._assemblies.by_key(community_id, idempotency_key)
        if earlier is not None:
            return repeated(earlier)
        now = self._clock.now()
        assembly, texts = convene(
            assembly_id=AssemblyId(self._new_id()),
            community_id=community_id,
            title=title,
            location=location,
            scheduled_at=scheduled_at,
            convened_by=by,
            idempotency_key=idempotency_key,
            rules=self._rules(community_id),
            now=now,
        )
        recipients = self._notices.audience(community_id, now)
        if not recipients:
            raise NoRecipients
        if not self._assemblies.add(assembly):
            # A simultaneous request with the same key committed first: it sent the notice.
            winner = self._assemblies.by_key(community_id, idempotency_key)
            assert winner is not None  # the conflict is on this very key
            return repeated(winner)
        self._notices.send(community_id, recipients, texts.subject, texts.body)
        return Convened(assembly, created=True)

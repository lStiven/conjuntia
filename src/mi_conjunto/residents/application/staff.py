"""Registering a person who works for the community without a unit (author, 2026-12-09).

At most `STAFF_PER_HOUR` registrations within the last hour per community: the count and the
registration run under a per-community lock, so two requests at once never pass it."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.residents.application.people import People
from mi_conjunto.residents.application.ports import ChangeLog
from mi_conjunto.residents.domain.change_log import Action, ChangeLogEntry, ChangeLogId
from mi_conjunto.residents.domain.person import DocumentType, Person
from mi_conjunto.residents.domain.staff import STAFF_WINDOW, StaffLimitReached, staff_wait
from mi_conjunto.shared.api import Clock


class RegisterStaff:
    def __init__(
        self,
        people: People,
        log: ChangeLog,
        clock: Clock,
        new_id: Callable[[], UUID] = uuid4,
    ) -> None:
        self._people = people
        self._log = log
        self._clock = clock
        self._new_id = new_id

    def __call__(
        self,
        community_id: CommunityId,
        by: UUID,
        *,
        full_name: str,
        document_type: DocumentType,
        document_number: str,
        email: str,
    ) -> Person:
        """Raises `StaffLimitReached` (with the wait), or what `register_person` raises. The
        person is linked at once when the address has an account and invited otherwise: only
        `units.manage` calls this, and it may know."""
        self._log.lock_staff(community_id)
        now = self._clock.now()
        wait = staff_wait(self._log.staff_registered_since(community_id, now - STAFF_WINDOW), now)
        if wait is not None:
            raise StaffLimitReached(wait)
        person = self._people.register_person(
            community_id,
            by,
            full_name=full_name,
            document_type=document_type,
            document_number=document_number,
            is_minor=False,
            email=email,
            link_account=True,
        )
        self._log.add(
            ChangeLogEntry(
                id=ChangeLogId(self._new_id()),
                community_id=community_id,
                at=now,
                by=by,
                action=Action.STAFF_REGISTERED,
                person_id=person.id,
            )
        )
        return person

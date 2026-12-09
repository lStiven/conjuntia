"""What gatehouse does when residents publishes an event (wired in `main.py`).

Both reactions run in the publisher's transaction, inside the community, and void what the person
issued for that unit. Correctness never waits for them: a code or pass whose issuer lost access
is already refused at the gate (`issuer_lost_access`); these make the state tell the truth.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy.orm import Session

from mi_conjunto.gatehouse.adapters.postgres_repositories import (
    PostgresPassRepository,
    PostgresQrRepository,
)
from mi_conjunto.residents.api import OwnerRemoved, TenancyEnded, is_titular
from mi_conjunto.shared.api import Clock

OWNER_REMOVED_REASON: Final = "voided: the owner who issued it was removed"
TENANCY_ENDED_REASON: Final = "voided: the issuer's tenancy ended"


class VoidWhatTheyIssued:
    """`OwnerRemoved` and `TenancyEnded` reaction: voids the QR codes and passes the person
    issued for that unit, at the instant the event says."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def on_owner_removed(self, session: Session, event: OwnerRemoved) -> None:
        self._void(session, event, OWNER_REMOVED_REASON)

    def on_tenancy_ended(self, session: Session, event: TenancyEnded) -> None:
        self._void(session, event, TENANCY_ENDED_REASON)

    def _void(self, session: Session, event: OwnerRemoved | TenancyEnded, reason: str) -> None:
        at = self._clock.now()
        if is_titular(session, event.community_id, event.person_id, event.unit_id, at):
            # Still an owner or tenant of this unit (a tenant who bought it, a new lease): what
            # they issued stays valid, and the gate keeps checking at the door.
            return
        PostgresQrRepository(session).void_issued_by(
            event.community_id, event.person_id, event.unit_id, at, reason
        )
        PostgresPassRepository(session).void_issued_by(
            event.community_id, event.person_id, event.unit_id, at, reason
        )

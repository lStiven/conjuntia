"""What assemblies does when residents publishes an event (wired in `main.py`).

The reaction runs in the publisher's transaction, inside the community. Correctness never waits
for it: a proxy is also checked against the unit's owner when it is used (M11.4), this one makes
the state tell the truth.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from mi_conjunto.assemblies.adapters.postgres_repositories import PostgresProxyRepository
from mi_conjunto.residents.api import OwnerRemoved, is_owner
from mi_conjunto.shared.api import Clock


class VoidProxies:
    """`OwnerRemoved` reaction: voids the proxies that owner granted for that unit at the
    assemblies that are not closed or cancelled yet. Votes and attendance are kept."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def on_owner_removed(self, session: Session, event: OwnerRemoved) -> None:
        at = self._clock.now()
        if is_owner(session, event.community_id, event.person_id, event.unit_id, at):
            # Still an owner of this unit (another relation of theirs remains): what they
            # granted stays valid.
            return
        PostgresProxyRepository(session).void_granted_by(
            event.community_id, event.person_id, event.unit_id, at
        )

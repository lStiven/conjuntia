"""Send slots on PostgreSQL: one row per provider, reserved in a short transaction of its own.

The reservation is a single `INSERT ... ON CONFLICT DO UPDATE ... RETURNING`: the row lock
serialises concurrent reservations for an instant, and each one moves the next free slot one
interval forward, so two workers never get the same slot. It commits at once, apart from the
job's transaction, so the lock is never held while the provider is called. A slot reserved
by an attempt that then rolls back is simply left unused.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.notifications.domain.send_rate import SendRate

_RESERVE = text(
    """
    INSERT INTO notifications.send_slot AS slot (provider, next_at)
    VALUES (:provider, CAST(:now AS timestamptz) + CAST(:interval AS interval))
    ON CONFLICT (provider) DO UPDATE
        SET next_at = greatest(slot.next_at, CAST(:now AS timestamptz))
                      + CAST(:interval AS interval)
    RETURNING slot.next_at - CAST(:interval AS interval)
    """
)


class PostgresSendSlots:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def reserve(self, provider: str, rate: SendRate, now: datetime) -> datetime:
        with self._sessions.begin() as session:
            slot: datetime = session.execute(
                _RESERVE, {"provider": provider, "now": now, "interval": rate.interval}
            ).scalar_one()
        return slot

"""Use case: delete the sessions that ended long ago.

A session ends at most 30 days after its login (`family_expires_at`). Its tokens are kept 30
more days, as the trail of a stolen-token revocation, and then deleted so the table does not
grow without end (approved 2026-11-23, an exception to keeping history). It runs once a day
through the job queue.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from mi_conjunto.identity.application.ports import RefreshTokensPurge
from mi_conjunto.shared.api import Clock

RETENTION: Final = timedelta(days=30)
INTERVAL: Final = timedelta(days=1)


class PurgeRefreshTokens:
    def __init__(self, tokens: RefreshTokensPurge, clock: Clock) -> None:
        self._tokens = tokens
        self._clock = clock

    def __call__(self) -> int:
        return self._tokens.delete_families_expired_before(self._clock.now() - RETENTION)

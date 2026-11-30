"""Use case: delete failed logins that no longer count.

The rate limit looks back 15 minutes (`login_policy.WINDOW`); a day keeps a margin and little
else, so emails and addresses of failed logins do not pile up (approved 2026-11-30). It runs
every hour through the job queue.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from mi_conjunto.identity.application.ports import LoginAttemptsPurge
from mi_conjunto.shared.api import Clock

RETENTION: Final = timedelta(hours=24)
INTERVAL: Final = timedelta(hours=1)


class PurgeLoginAttempts:
    def __init__(self, attempts: LoginAttemptsPurge, clock: Clock) -> None:
        self._attempts = attempts
        self._clock = clock

    def __call__(self) -> int:
        return self._attempts.delete_before(self._clock.now() - RETENTION)

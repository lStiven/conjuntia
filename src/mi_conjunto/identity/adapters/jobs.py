"""Identity on the `shared` queue: the invitation email and the two clean-ups
(failed logins, ended sessions).

Both are global jobs (no community; approved 2026-11-30). The invitation's email is sent by the
notifications module, which registers its handler for `INVITATION_EMAIL`; identity only queues
the job, carrying nothing but the invitation's id.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.postgres import PostgresLoginAttempts
from mi_conjunto.identity.adapters.refresh_tokens import PostgresRefreshTokens
from mi_conjunto.identity.application import purge_login_attempts, purge_refresh_tokens
from mi_conjunto.identity.application.purge_login_attempts import PurgeLoginAttempts
from mi_conjunto.identity.application.purge_refresh_tokens import PurgeRefreshTokens
from mi_conjunto.identity.domain.invitation import InvitationId
from mi_conjunto.shared.api import Clock, Job, enqueue_job

INVITATION_EMAIL: Final = "identity.invitation_email"
PURGE_LOGIN_ATTEMPTS: Final = "identity.purge_login_attempts"
PURGE_REFRESH_TOKENS: Final = "identity.purge_refresh_tokens"


class SharedInvitationEmailQueue:
    """`InvitationEmailQueue` on the caller's session. Global (no community) when the caller
    is outside any community; the community's own job when a community administrator invites
    from inside it (a global job cannot be written under a community context)."""

    def __init__(self, session: Session, community_id: UUID | None = None) -> None:
        self._session = session
        self._community_id = community_id

    def enqueue(self, invitation_id: InvitationId, now: datetime) -> None:
        enqueue_job(
            self._session,
            community_id=self._community_id,
            kind=INVITATION_EMAIL,
            payload={"invitation_id": str(invitation_id)},
            now=now,
        )


class PurgeLoginAttemptsHandler:
    """The `JobHandler` of `PURGE_LOGIN_ATTEMPTS`. Each run queues the next one first, in the
    same transaction: if the run fails, both roll back and the retry does the same."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        now = self._clock.now()
        enqueue_job(
            session,
            community_id=None,
            kind=PURGE_LOGIN_ATTEMPTS,
            payload={},
            now=now,
            run_after=now + purge_login_attempts.INTERVAL,
        )
        PurgeLoginAttempts(PostgresLoginAttempts(session), self._clock)()


class PurgeRefreshTokensHandler:
    """The `JobHandler` of `PURGE_REFRESH_TOKENS`; it chains its successor like the one above."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def __call__(self, session: Session, job: Job) -> None:
        now = self._clock.now()
        enqueue_job(
            session,
            community_id=None,
            kind=PURGE_REFRESH_TOKENS,
            payload={},
            now=now,
            run_after=now + purge_refresh_tokens.INTERVAL,
        )
        PurgeRefreshTokens(PostgresRefreshTokens(session), self._clock)()

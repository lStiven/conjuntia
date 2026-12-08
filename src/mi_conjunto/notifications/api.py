"""Public interface of notifications: the only thing other modules may import.

- `notify(session, clock, community_id=, recipients=, subject=, body=)`: queue a notification
  in the caller's transaction (the session is inside that community). The caller knows neither
  the channel nor the provider. Raises `InvalidMessage` (a `DomainError`).
- `NoticeOfLeaseEnding`, `NoticeOfNotRenewing`: the reactions to residents' `LeaseEnding` and
  `LeaseNotRenewing`, subscribed in `main.py`.
- `SEND_EMAIL`, `SendEmailHandler`: the job kind and its handler, for the composition root.
- `SendInvitationHandler`: the handler of identity's global `INVITATION_EMAIL` job, which
  emails an invitation's link.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.notifications.adapters.jobs import (
    SEND_EMAIL,
    SendEmailHandler,
    SendInvitationHandler,
    SharedEmailQueue,
)
from mi_conjunto.notifications.adapters.postgres_notifications import PostgresNotifications
from mi_conjunto.notifications.adapters.reactions import NoticeOfLeaseEnding, NoticeOfNotRenewing
from mi_conjunto.notifications.application.notify import Notify
from mi_conjunto.notifications.domain.notification import InvalidMessage, Message
from mi_conjunto.shared.api import Clock


def notify(
    session: Session,
    clock: Clock,
    *,
    community_id: UUID,
    recipients: Sequence[UUID],  # persons of the community (`residents.PersonId`)
    subject: str,
    body: str,
) -> UUID:
    """Queue one send per recipient, in the order given; returns the notification id."""
    return Notify(PostgresNotifications(session), SharedEmailQueue(session), clock)(
        community_id, recipients, Message(subject, body)
    )


__all__ = [
    "SEND_EMAIL",
    "InvalidMessage",
    "NoticeOfLeaseEnding",
    "NoticeOfNotRenewing",
    "SendEmailHandler",
    "SendInvitationHandler",
    "notify",
]

"""A notification: what is said, to whom, through which channel, and what came of it.

Whoever asks for a notification gives only the recipients and the message; the channel and
the provider are this module's business. A recipient is a person of the
community (M8, approved 2026-12-04); the person's account and address are resolved when the job
runs.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final
from uuid import UUID

from mi_conjunto.shared.api import DomainError

SUBJECT_MAX_LENGTH: Final = 200
BODY_MAX_LENGTH: Final = 10_000
# The delivery log forgets an entry after this long (DynamoDB TTL).
DELIVERY_LOG_RETENTION: Final = timedelta(days=90)


class InvalidMessage(DomainError):
    """A message breaks one of its invariants."""


class Channel(StrEnum):
    EMAIL = "email"


class DeliveryResult(StrEnum):
    SENT = "sent"  # the provider accepted it (it may still never deliver it)
    REJECTED = "rejected"  # permanently refused: no active account, invalid address...


@dataclass(frozen=True, slots=True)
class Message:
    subject: str
    body: str

    def __post_init__(self) -> None:
        if not self.subject.strip() or len(self.subject) > SUBJECT_MAX_LENGTH:
            raise InvalidMessage(
                f"The subject is required and has at most {SUBJECT_MAX_LENGTH} characters"
            )
        # Every line break Python knows (`splitlines`), so no header can be split.
        if len(self.subject.splitlines()) != 1 or not _printable(self.subject, allowed=""):
            raise InvalidMessage("The subject is a single line without control characters")
        if not self.body.strip() or len(self.body) > BODY_MAX_LENGTH:
            raise InvalidMessage(
                f"The body is required and has at most {BODY_MAX_LENGTH} characters"
            )
        if not _printable(self.body, allowed="\n\r\t"):
            raise InvalidMessage("The body has no control characters other than line breaks")


def _printable(text: str, *, allowed: str) -> bool:
    """No control character (NUL included, which PostgreSQL's jsonb rejects with an error that
    quotes the text) and no lone surrogate (not valid UTF-8), except those `allowed`."""
    return all(
        char in allowed
        or not (unicodedata.category(char) in {"Cc", "Cs", "Zl", "Zp"} or char == "\x85")
        for char in text
    )


@dataclass(frozen=True, slots=True)
class Delivery:
    """One line of the delivery log: never the address nor the text, only who and how."""

    community_id: UUID
    notification_id: UUID
    person_id: UUID
    channel: Channel
    result: DeliveryResult
    at: datetime
    job_id: UUID

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("A delivery time is timezone-aware")

    @property
    def expires_at(self) -> datetime:
        return self.at + DELIVERY_LOG_RETENTION


@dataclass(frozen=True, slots=True)
class InvitationDelivery:
    """The delivery log's line for an invitation email: no community, no account (the person
    has none yet), and never the address, the name or the link."""

    invitation_id: UUID
    result: DeliveryResult
    at: datetime
    job_id: UUID

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise ValueError("A delivery time is timezone-aware")

    @property
    def expires_at(self) -> datetime:
        return self.at + DELIVERY_LOG_RETENTION


class ProviderRejected(Exception):
    """The provider refused for good (e.g. an invalid address): retrying cannot help.

    The message is stored with the job, so it carries no address or personal data.
    """


class ProviderThrottled(Exception):
    """The provider asked to wait (`Retry-After`)."""

    def __init__(self, after: timedelta) -> None:
        super().__init__(f"provider throttled; retry after {after}")
        self.after = after


class ProviderUnavailable(Exception):
    """The provider is down or timed out: a transient failure, retried by the queue."""

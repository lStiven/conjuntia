"""Inviting from inside a community (M8.3): the community's administrators ask `residents`,
which registers the person and then asks identity to invite their address."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.jobs import SharedInvitationEmailQueue
from mi_conjunto.identity.adapters.postgres import PostgresAccountRepository, PostgresInvitations
from mi_conjunto.identity.application.invite import Invite, InviteCommand
from mi_conjunto.shared.api import Clock


def invite_account(
    session: Session, clock: Clock, *, email: str, full_name: str, community_id: UUID
) -> None:
    """Invites `email` to open an account; the email goes out as a job of that community.
    Raises `EmailAlreadyRegistered` (an account exists) or `InvalidAccount`. The caller holds
    `lock_address` and the community context, and commits."""
    Invite(
        PostgresAccountRepository(session),
        PostgresInvitations(session),
        SharedInvitationEmailQueue(session, community_id),
        clock,
    )(InviteCommand(email=email, full_name=full_name, origin=community_id))

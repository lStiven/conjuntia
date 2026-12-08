"""What residents does when other modules publish an event (wired in `main.py`)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from mi_conjunto.communities.api import community_ids
from mi_conjunto.identity.api import InvitationActivated
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresMembershipRepository,
    PostgresPersonRepository,
)
from mi_conjunto.residents.application.links import Links
from mi_conjunto.shared.api import in_community


def link_waiting_persons(session: Session, event: InvitationActivated) -> None:
    """The invitation opened an account: every person waiting at that address whom staff vouched
    for (`link_on_activation`) is linked to it, in any community, in the activation's
    transaction. An activation has no community, so this visits each one in turn and reads only
    the vouched persons waiting for that very address."""
    links = Links(PostgresPersonRepository(session), PostgresMembershipRepository(session))
    for community_id in community_ids(session):
        with in_community(session, community_id):
            links.link_waiting(community_id, str(event.email), event.account_id)

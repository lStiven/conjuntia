"""Activating an invitation over HTTP links the person that waited for the address (M8.2b)."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import INVITATION_TOKENS, PASSWORD

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context

from .support import ADMIN, new_community, people

ADDRESS = "bea@example.com"


def test_the_activation_route_links_the_waiting_person_and_writes_the_membership(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    session_factory: sessionmaker[Session],
) -> None:
    community = new_community(session_factory)
    with session_factory.begin() as session:
        set_community_context(session, community)
        waiting = people(session).register_person(
            community,
            ADMIN,
            full_name="Bea Ruiz",
            document_type=DocumentType.CC,
            document_number="1234567",
            is_minor=False,
            email=ADDRESS,
            link_account=True,
        )
    open_account(administrator=True)
    invited = client.post(
        "/identity/invitations",
        json={"email": ADDRESS, "full_name": "Bea Ruiz"},
        headers=auth_headers(),
    )
    token = INVITATION_TOKENS.issue(UUID(invited.json()["id"]))  # type: ignore[arg-type]

    activated = client.post(
        "/identity/invitations/activate", json={"token": token, "password": PASSWORD}
    )

    assert activated.status_code == 201
    account = UUID(activated.json()["id"])
    with session_factory() as session:
        set_community_context(session, community)
        row = session.execute(
            text("SELECT account_id, invited_email FROM residents.person WHERE id = :id"),
            {"id": waiting.id},
        ).one()
        members = session.execute(
            text("SELECT account_id, person_id FROM residents.membership")
        ).all()
    assert tuple(row) == (account, None)
    assert [tuple(m) for m in members] == [(account, waiting.id)]

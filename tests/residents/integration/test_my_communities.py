"""`GET /me/communities`: the communities of the signed-in account (M8.6)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.domain.person import DocumentType
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import ADMIN, BEA, member, new_community, people


def test_an_account_sees_only_its_own_communities_by_name(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    first = new_community(session_factory)
    second = new_community(session_factory, nit="900123457-5")
    elsewhere = new_community(session_factory, nit="900123458-2")
    _, bea_in_first = member(session_factory, open_account, clock, first)
    with session_factory.begin() as session:  # the same account, a second person elsewhere
        set_community_context(session, second)
        bea_in_second = (
            people(session, clock)
            .register_person(
                second,
                ADMIN,
                full_name="Bea Ruiz",
                document_type=DocumentType.CC,
                document_number="55512345",
                is_minor=False,
                email=BEA,
                link_account=True,
            )
            .id
        )
    member(session_factory, open_account, clock, elsewhere, email="otra@example.com")

    response = client.get("/me/communities", headers=auth_headers(BEA))

    assert response.status_code == 200
    found = {c["community_id"]: c for c in response.json()["communities"]}
    assert set(found) == {str(first), str(second)}
    assert found[str(first)]["person_id"] == str(bea_in_first)
    assert found[str(second)]["person_id"] == str(bea_in_second)
    assert found[str(first)]["name"] == "Torres"
    assert set(found[str(first)]) == {"community_id", "name", "person_id"}  # ids and names only


def test_an_account_with_no_community_gets_an_empty_list(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    open_account("sola@example.com")

    response = client.get("/me/communities", headers=auth_headers("sola@example.com"))

    assert response.status_code == 200
    assert response.json() == {"communities": []}


def test_it_needs_a_signed_in_account(client: TestClient) -> None:
    assert client.get("/me/communities").status_code == 401

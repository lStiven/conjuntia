"""What the web's phase 1 screens read and write (people of a unit, roles, coefficient history),
over HTTP against PostgreSQL, as the application role."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.residents.adapters.postgres_repositories import (
    PostgresGrantors,
    PostgresRoleChangeRepository,
    PostgresRoleRepository,
)
from mi_conjunto.residents.application.roles import RoleEditing
from mi_conjunto.residents.domain.permissions import Permission
from mi_conjunto.residents.domain.person import DocumentType, PersonId
from mi_conjunto.residents.domain.roles import Grantor, RoleId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .support import (
    ADMIN,
    GRANTOR,
    make_administrator,
    member,
    new_community,
    new_unit,
    people,
    roles,
)

ADMIN_EMAIL = "admin@example.com"
OWNER_EMAIL = "owner@example.com"
COUNCIL_EMAIL = "council@example.com"
Headers = Callable[..., dict[str, str]]


class World:
    """A community with a unit, an administrator, an owner and a second member."""

    def __init__(
        self,
        client: TestClient,
        session_factory: sessionmaker[Session],
        open_account: Callable[..., AccountId],
        auth_headers: Headers,
        clock: ManualClock,
    ) -> None:
        self.client = client
        self.headers = auth_headers
        self.session_factory = session_factory
        self.clock = clock
        self.community: CommunityId = new_community(session_factory)
        self.unit: UnitId = new_unit(session_factory, self.community)
        self.admin_account, self.admin = member(
            session_factory, open_account, clock, self.community, ADMIN_EMAIL, "Laura Pérez"
        )
        make_administrator(session_factory, clock, self.community, self.admin)
        self.owner_account, self.owner = member(
            session_factory, open_account, clock, self.community, OWNER_EMAIL, "Carlos Gómez"
        )
        self.council_account, self.council = member(
            session_factory, open_account, clock, self.community, COUNCIL_EMAIL, "Marta Quintero"
        )
        with session_factory.begin() as session:
            set_community_context(session, self.community)
            people(session, clock).register_owner(self.community, self.unit, self.owner, ADMIN)
        self.base = f"/communities/{self.community}"

    def get(self, who: str, path: str, **params: Any) -> Any:
        return self.client.get(f"{self.base}{path}", params=params, headers=self.headers(who))

    def post(self, who: str, path: str, body: dict[str, Any]) -> Any:
        return self.client.post(f"{self.base}{path}", json=body, headers=self.headers(who))

    def patch(self, who: str, path: str, body: dict[str, Any]) -> Any:
        return self.client.patch(f"{self.base}{path}", json=body, headers=self.headers(who))

    def role(self, name: str, *permissions: str) -> UUID:
        created = self.post(ADMIN_EMAIL, "/roles", {"name": name, "permissions": list(permissions)})
        assert created.status_code == 201, created.text
        return UUID(created.json()["id"])

    def assign(self, role: UUID, person: PersonId) -> Any:
        return self.post(
            ADMIN_EMAIL, "/role-assignments", {"person_id": str(person), "role_id": str(role)}
        )

    def register_minor(self, community: CommunityId, name: str) -> None:
        with self.session_factory.begin() as session:
            set_community_context(session, community)
            people(session, self.clock).register_person(
                community,
                ADMIN,
                full_name=name,
                document_type=None,
                document_number=None,
                is_minor=True,
                email=None,
                link_account=False,
            )

    def register_adult(self, community: CommunityId, name: str, number: int) -> None:
        """An adult waiting for an invitation: registered, no account yet."""
        with self.session_factory.begin() as session:
            set_community_context(session, community)
            people(session, self.clock).register_person(
                community,
                ADMIN,
                full_name=name,
                document_type=DocumentType.CC,
                document_number=str(40_000_000 + number),
                is_minor=False,
                email=f"wait{number}@example.com",
                link_account=False,
            )


@pytest.fixture
def world(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> World:
    return World(client, session_factory, open_account, auth_headers, clock)


def test_a_units_people_say_whether_they_have_an_account_and_whether_they_are_minors(
    world: World,
) -> None:
    minor = {"person": {"full_name": "Mateo Ortiz", "is_minor": True}}
    adult = {
        "person": {
            "full_name": "Rosa Díaz",
            "document_type": "CC",
            "document_number": "5.555.555",
            "email": "rosa@example.com",
        }
    }
    unit = f"/units/{world.unit}"
    assert world.post(OWNER_EMAIL, f"{unit}/household", minor).status_code == 201
    assert world.post(OWNER_EMAIL, f"{unit}/household", adult).status_code == 201

    listing = world.get(OWNER_EMAIL, f"{unit}/relations")

    assert listing.status_code == 200
    by_name = {row["full_name"]: row for row in listing.json()}
    owner = by_name["Carlos Gómez"]
    assert owner["has_account"] is True and owner["is_minor"] is False
    assert by_name["Mateo Ortiz"]["has_account"] is False
    assert by_name["Mateo Ortiz"]["is_minor"] is True
    # An adult a resident registered waits for an invitation: no account yet, and the
    # answer never reveals whether the address already had one.
    assert by_name["Rosa Díaz"]["has_account"] is False
    assert by_name["Rosa Díaz"]["is_minor"] is False
    assert all("email" not in row and "document_number" not in row for row in listing.json())


def test_the_people_list_is_for_community_configure_and_pages_and_filters(world: World) -> None:
    for number in range(3):
        world.register_adult(world.community, f"Zoila {number}", number)
    world.register_minor(world.community, "Mateo Ortiz")
    world.register_minor(world.community, "Sofía Ortiz")

    body = world.get(ADMIN_EMAIL, "/people").json()
    page = world.get(ADMIN_EMAIL, "/people", limit=2, offset=2).json()
    searched = world.get(ADMIN_EMAIL, "/people", q="zoila").json()
    with_account = world.get(ADMIN_EMAIL, "/people", with_account=True).json()
    without = world.get(ADMIN_EMAIL, "/people", with_account=False).json()

    assert body["total"] == 6  # the three with an account and the three waiting; no minors
    names = [p["full_name"] for p in body["items"]]
    assert names == sorted(names)
    assert all(set(p) == {"id", "full_name", "has_account"} for p in body["items"])
    assert (page["total"], len(page["items"])) == (6, 2)
    assert {p["full_name"] for p in searched["items"]} == {f"Zoila {n}" for n in range(3)}
    assert with_account["total"] == 3 and without["total"] == 3
    assert world.get(ADMIN_EMAIL, "/people", q="%").json()["total"] == 0  # a wildcard is text
    assert world.get(ADMIN_EMAIL, "/people", limit=101).status_code == 422
    assert world.get(OWNER_EMAIL, "/people").status_code == 403  # a resident, no permission


def test_the_people_list_counts_minors_without_naming_them_or_letting_a_search_find_them(
    world: World,
) -> None:
    world.register_minor(world.community, "Mateo Ortiz")
    world.register_minor(world.community, "Sofía Ortiz")

    everyone = world.get(ADMIN_EMAIL, "/people").json()
    by_name = world.get(ADMIN_EMAIL, "/people", q="Mateo").json()
    with_account = world.get(ADMIN_EMAIL, "/people", with_account=True).json()

    assert everyone["unlisted_household_members"] == 2
    assert "Mateo Ortiz" not in {p["full_name"] for p in everyone["items"]}
    # Searching for a minor's name finds nobody and the count does not move with the search,
    # so nothing tells whether that name belongs to a minor.
    assert by_name["items"] == [] and by_name["total"] == 0
    assert by_name["unlisted_household_members"] == 2
    assert with_account["unlisted_household_members"] == 2


def test_the_people_list_never_shows_another_community(
    world: World, session_factory: sessionmaker[Session]
) -> None:
    other = new_community(session_factory, nit="900123457-5")
    world.register_adult(other, "Persona Ajena", 99)
    world.register_minor(other, "Menor Ajeno")

    listing = world.get(ADMIN_EMAIL, "/people").json()

    assert "Persona Ajena" not in {p["full_name"] for p in listing["items"]}
    assert listing["unlisted_household_members"] == 0  # the other community's minor is not ours


def test_role_assignments_carry_names_and_say_when_the_platform_granted(world: World) -> None:
    council = world.role("Consejo", "reservations.approve")
    assert world.assign(council, world.council).status_code == 201

    rows = {r["person_id"]: r for r in world.get(ADMIN_EMAIL, "/role-assignments").json()}

    by_platform = rows[str(world.admin)]  # made administrator by an account with no person
    assert by_platform["person_full_name"] == "Laura Pérez"
    assert by_platform["granted_by_name"] is None
    by_admin = rows[str(world.council)]
    assert by_admin["person_full_name"] == "Marta Quintero"
    assert by_admin["granted_by_name"] == "Laura Pérez"
    assert by_admin["granted_by"] == str(world.admin_account)


def test_editing_a_role_replaces_its_permissions_and_keeps_every_edit(world: World) -> None:
    council = world.role("Consejo", "reservations.approve")
    assert world.assign(council, world.council).status_code == 201
    unit = f"/units/{world.unit}"
    assert world.get(COUNCIL_EMAIL, f"{unit}/coefficient-changes").status_code == 403

    first = world.patch(
        ADMIN_EMAIL, f"/roles/{council}", {"permissions": ["reservations.approve", "units.manage"]}
    )
    world.clock.advance(timedelta(minutes=5))
    second = world.patch(ADMIN_EMAIL, f"/roles/{council}", {"permissions": ["units.manage"]})
    history = world.get(ADMIN_EMAIL, f"/roles/{council}/changes")

    assert first.status_code == 200
    assert first.json()["permissions"] == ["reservations.approve", "units.manage"]
    assert second.json()["permissions"] == ["units.manage"]
    assert [(c["previous_permissions"], c["new_permissions"]) for c in history.json()] == [
        (["reservations.approve", "units.manage"], ["units.manage"]),
        (["reservations.approve"], ["reservations.approve", "units.manage"]),
    ]
    assert history.json()[0]["changed_by"] == str(world.admin_account)
    assert history.json()[0]["changed_by_name"] == "Laura Pérez"
    # At once for whoever holds the role, with the same token.
    assert world.get(COUNCIL_EMAIL, f"{unit}/coefficient-changes").status_code == 200


def test_editing_a_role_with_the_same_permissions_writes_nothing(world: World) -> None:
    council = world.role("Consejo", "reservations.approve", "units.manage")

    again = world.patch(
        ADMIN_EMAIL, f"/roles/{council}", {"permissions": ["units.manage", "reservations.approve"]}
    )

    assert again.status_code == 200
    assert world.get(ADMIN_EMAIL, f"/roles/{council}/changes").json() == []


def test_a_system_role_and_a_bad_edit_are_refused_and_leave_no_history(world: World) -> None:
    system = next(
        r for r in world.get(ADMIN_EMAIL, "/roles").json() if r["name"] == "administrator"
    )
    council = world.role("Consejo", "reservations.approve")

    on_system = world.patch(
        ADMIN_EMAIL, f"/roles/{system['id']}", {"permissions": ["units.manage"]}
    )
    empty = world.patch(ADMIN_EMAIL, f"/roles/{council}", {"permissions": []})
    unknown = world.patch(ADMIN_EMAIL, f"/roles/{council}", {"permissions": ["nope"]})
    missing = world.patch(ADMIN_EMAIL, f"/roles/{uuid4()}", {"permissions": ["units.manage"]})

    assert on_system.status_code == 422
    assert empty.status_code == 422 and unknown.status_code == 422
    assert missing.status_code == 404
    assert world.get(ADMIN_EMAIL, f"/roles/{system['id']}/changes").json() == []
    assert world.get(ADMIN_EMAIL, f"/roles/{uuid4()}/changes").status_code == 404


def test_nobody_edits_a_role_into_or_out_of_permissions_they_lack(world: World) -> None:
    editors = world.role("Configuradores", "community.configure")
    assert world.assign(editors, world.council).status_code == 201
    target = world.role("Consejo", "reservations.approve")
    wider = world.role("Amplio", "reservations.approve", "units.manage")

    adds_what_they_lack = world.patch(
        COUNCIL_EMAIL, f"/roles/{target}", {"permissions": ["units.manage"]}
    )
    holds_what_they_lack = world.patch(
        COUNCIL_EMAIL, f"/roles/{wider}", {"permissions": ["community.configure"]}
    )
    resident = world.patch(OWNER_EMAIL, f"/roles/{target}", {"permissions": ["units.manage"]})
    # A role the editor holds in full, raised past what they hold: only "what it will have"
    # refuses it.
    raises_past_theirs = world.patch(
        COUNCIL_EMAIL, f"/roles/{editors}", {"permissions": ["community.configure", "units.manage"]}
    )

    assert adds_what_they_lack.status_code == 403
    assert holds_what_they_lack.status_code == 403
    assert resident.status_code == 403
    assert raises_past_theirs.status_code == 403
    assert world.get(ADMIN_EMAIL, f"/roles/{target}/changes").json() == []
    assert world.get(ADMIN_EMAIL, f"/roles/{editors}/changes").json() == []


def test_another_communitys_role_and_unit_look_like_missing_ones(
    world: World, session_factory: sessionmaker[Session]
) -> None:
    # A role and a unit that exist, but in another community.
    other = new_community(session_factory, nit="900123457-5")
    foreign_unit = new_unit(session_factory, other, "909")
    with session_factory.begin() as session:
        set_community_context(session, other)
        foreign_role = roles(session).create_role(
            other, GRANTOR, "Ajeno", [Permission.RESERVATIONS_APPROVE]
        )
    missing = uuid4()
    body = {"permissions": ["units.manage"]}

    def same_answer(foreign: Any, absent: Any) -> None:
        assert foreign.status_code == absent.status_code == 404
        assert foreign.json() == absent.json()

    same_answer(
        world.patch(ADMIN_EMAIL, f"/roles/{foreign_role.id}", body),
        world.patch(ADMIN_EMAIL, f"/roles/{missing}", body),
    )
    same_answer(
        world.get(ADMIN_EMAIL, f"/roles/{foreign_role.id}/changes"),
        world.get(ADMIN_EMAIL, f"/roles/{missing}/changes"),
    )
    same_answer(
        world.get(ADMIN_EMAIL, f"/units/{foreign_unit}/coefficient-changes"),
        world.get(ADMIN_EMAIL, f"/units/{missing}/coefficient-changes"),
    )
    # And the other community's own path is closed to an account that is not a member there.
    outside = world.client.patch(
        f"/communities/{other}/roles/{foreign_role.id}",
        json=body,
        headers=world.headers(ADMIN_EMAIL),
    )
    assert outside.status_code == 404
    with session_factory() as session:
        set_community_context(session, other)
        stored = PostgresRoleRepository(session).get(other, foreign_role.id)
    assert stored is not None and stored.permissions == {Permission.RESERVATIONS_APPROVE}


def test_the_coefficient_history_names_who_changed_it_and_is_for_units_manage(
    world: World,
) -> None:
    unit = f"/units/{world.unit}"
    assert world.patch(ADMIN_EMAIL, unit, {"coefficient": "1.25"}).status_code == 200
    world.clock.advance(timedelta(minutes=5))
    assert world.patch(ADMIN_EMAIL, unit, {"coefficient": "1.3"}).status_code == 200

    history = world.get(ADMIN_EMAIL, f"{unit}/coefficient-changes")

    assert history.status_code == 200
    first, second = history.json()  # newest first
    assert (first["previous_coefficient"], first["new_coefficient"]) == ("1.250000", "1.300000")
    assert (second["previous_coefficient"], second["new_coefficient"]) == ("1.500000", "1.250000")
    assert first["changed_by"] == str(world.admin_account)
    assert first["changed_by_name"] == "Laura Pérez" and first["by_platform"] is False
    assert world.get(OWNER_EMAIL, f"{unit}/coefficient-changes").status_code == 403
    assert world.get(ADMIN_EMAIL, f"/units/{uuid4()}/coefficient-changes").status_code == 404


def test_the_database_keeps_system_roles_immutable_and_the_history_append_only(
    world: World,
) -> None:
    council = world.role("Consejo", "reservations.approve")
    world.patch(ADMIN_EMAIL, f"/roles/{council}", {"permissions": ["units.manage"]})

    def run(statement: str) -> None:
        with world.session_factory() as session:
            set_community_context(session, world.community)
            session.execute(text(statement))
            session.commit()

    with pytest.raises(DBAPIError):  # the trigger
        run("UPDATE residents.role SET permissions = ARRAY['units.manage'] WHERE system")
    with pytest.raises(DBAPIError):  # only `permissions` may change
        run(f"UPDATE residents.role SET name = 'Otro' WHERE id = '{council}'")
    with pytest.raises(DBAPIError):  # the history is never rewritten or erased
        run("UPDATE residents.role_change SET changed_by = gen_random_uuid()")
    with pytest.raises(DBAPIError):
        run("DELETE FROM residents.role_change")
    run(f"UPDATE residents.role SET permissions = ARRAY['units.manage'] WHERE id = '{council}'")


def test_a_platform_action_shows_no_name_even_when_its_account_is_a_person_here(
    world: World,
) -> None:
    """A platform administrator can also be a person of the community. What they do as the
    platform is recorded as the platform's, so the lists show no local name for it."""
    council = world.role("Consejo", "reservations.approve")
    as_platform = Grantor(world.admin_account, None, frozenset(Permission), True, True)
    with world.session_factory.begin() as session:
        set_community_context(session, world.community)
        roles(session, world.clock).assign(
            world.community, as_platform, world.council, RoleId(council), None
        )
        RoleEditing(
            PostgresRoleRepository(session),
            PostgresRoleChangeRepository(session),
            PostgresGrantors(session, world.clock),
            world.clock,
        ).edit(world.community, as_platform, RoleId(council), [Permission.UNITS_MANAGE])

    rows = {r["person_id"]: r for r in world.get(ADMIN_EMAIL, "/role-assignments").json()}
    [change] = world.get(ADMIN_EMAIL, f"/roles/{council}/changes").json()

    assert rows[str(world.council)]["granted_by"] == str(world.admin_account)
    assert rows[str(world.council)]["granted_by_name"] is None
    assert change["changed_by"] == str(world.admin_account)
    assert change["changed_by_name"] is None

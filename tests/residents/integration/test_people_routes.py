"""The people of a unit over HTTP, against PostgreSQL (M8.2c-3)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import INVITATION_TOKENS, PASSWORD

from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.identity.domain.invitation import InvitationId
from mi_conjunto.residents.domain.person import PersonId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock, local_date

from .support import ADMIN, BEA, make_administrator, member, new_community, new_unit, people

ADMIN_EMAIL = "admin@example.com"
OWNER_EMAIL = BEA
TENANT_EMAIL = "tenant@example.com"
STRANGER = "stranger@example.com"
RELATIVE = "relative@example.com"


class Setup:
    """A community with a unit, an administrator, an owner and a tenant's account."""

    def __init__(
        self,
        client: TestClient,
        session_factory: sessionmaker[Session],
        open_account: Callable[..., AccountId],
        auth_headers: Callable[..., dict[str, str]],
        clock: ManualClock,
    ) -> None:
        self.client, self.clock, self.headers = client, clock, auth_headers
        self.community = new_community(session_factory)
        self.unit = new_unit(session_factory, self.community)
        _, admin = member(session_factory, open_account, clock, self.community, ADMIN_EMAIL)
        make_administrator(session_factory, clock, self.community, admin)
        _, self.owner = member(session_factory, open_account, clock, self.community, OWNER_EMAIL)
        _, self.tenant = member(session_factory, open_account, clock, self.community, TENANT_EMAIL)
        _, self.stranger = member(session_factory, open_account, clock, self.community, STRANGER)
        # Related to another unit only: a member of the community, a stranger to this unit.
        elsewhere = new_unit(session_factory, self.community, "202")
        with session_factory.begin() as session:
            set_community_context(session, self.community)
            people(session, clock).register_owner(self.community, elsewhere, self.stranger, ADMIN)
        self.base = f"/communities/{self.community}/units/{self.unit}"
        self.today = local_date(clock.now())

    def post(self, who: str, path: str, body: dict[str, Any] | None = None) -> Any:
        return self.client.post(f"{self.base}{path}", json=body or {}, headers=self.headers(who))

    def get(self, who: str, path: str = "/relations") -> Any:
        return self.client.get(f"{self.base}{path}", headers=self.headers(who))

    def make_owner(self, person: PersonId | None = None) -> UUID:
        response = self.post(ADMIN_EMAIL, "/owners", {"person_id": str(person or self.owner)})
        assert response.status_code == 201, response.text
        return UUID(response.json()["relation"]["id"])

    def lease(self, days: int = 30, start_in: int = 0, document: str = "7777777") -> Any:
        return self.post(
            OWNER_EMAIL,
            "/tenants",
            {
                "person_id": None,
                "person": {
                    "full_name": "Inquilino Uno",
                    "document_type": "CC",
                    "document_number": document,
                    "email": f"t{document}@example.com",
                },
                "start": str(self.today + timedelta(days=start_in)),
                "end": str(self.today + timedelta(days=days)),
            },
        )


@pytest.fixture
def world(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> Setup:
    return Setup(client, session_factory, open_account, auth_headers, clock)


def test_only_units_manage_registers_owners_and_a_unit_has_at_most_two(world: Setup) -> None:
    assert world.post(STRANGER, "/owners", {"person_id": str(world.owner)}).status_code == 403
    world.make_owner()
    second = world.post(ADMIN_EMAIL, "/owners", {"person_id": str(world.tenant)})
    assert second.status_code == 201
    new_person = {
        "person": {
            "full_name": "Tercera Dueña",
            "document_type": "CC",
            "document_number": "3.333.333",
            "email": "third@example.com",
        }
    }

    third = world.post(ADMIN_EMAIL, "/owners", new_person)

    assert third.status_code == 409
    assert world.post(ADMIN_EMAIL, "/owners", {}).status_code == 422  # neither person nor id
    both = {"person_id": str(world.stranger), **new_person}
    assert world.post(ADMIN_EMAIL, "/owners", both).status_code == 422


def test_only_the_owner_registers_a_tenant_and_the_lease_is_read_back(world: Setup) -> None:
    world.make_owner()

    by_staff = world.post(
        ADMIN_EMAIL,
        "/tenants",
        {"person_id": str(world.tenant), "start": "2026-03-01", "end": "2026-04-01"},
    )
    registered = world.lease()

    assert by_staff.status_code == 403  # the administrator does not register tenants
    assert registered.status_code == 201
    relation = registered.json()["relation"]
    assert relation["kind"] == "tenant" and relation["not_renewing"] is False
    assert relation["valid_until"].startswith(f"{world.today + timedelta(days=31)}T05:00:00")
    listing = world.get(OWNER_EMAIL).json()
    assert sorted(r["kind"] for r in listing) == ["owner", "tenant"]
    assert {r["full_name"] for r in listing} == {"Bea Ruiz", "Inquilino Uno"}
    assert "document" not in str(listing) and "email" not in str(listing)


def test_a_person_unrelated_to_the_unit_cannot_read_or_change_it(world: Setup) -> None:
    world.make_owner()
    body = {"person": {"full_name": "Intruso", "is_minor": True}}

    assert world.get(STRANGER).status_code == 403
    assert world.post(STRANGER, "/household", body).status_code == 403
    assert (
        world.post(
            STRANGER, "/tenants", {**body, "start": "2026-03-01", "end": "2026-04-01"}
        ).status_code
        == 403
    )
    assert world.get(ADMIN_EMAIL).status_code == 200  # units.manage reads it


def test_household_is_registered_by_the_owner_until_the_unit_is_leased_then_by_the_tenant(
    world: Setup,
) -> None:
    world.make_owner()
    minor = {"person": {"full_name": "Hijo Menor", "is_minor": True}}

    by_owner = world.post(OWNER_EMAIL, "/household", minor)
    assert by_owner.status_code == 201
    assert by_owner.json()["relation"]["sponsor_person_id"] == str(world.owner)
    lease = world.lease()
    assert lease.status_code == 201
    leased_owner = world.post(
        OWNER_EMAIL, "/household", {"person": {"full_name": "Otro Menor", "is_minor": True}}
    )
    assert leased_owner.status_code == 422  # only the tenant registers while the unit is leased
    tenant = lease.json()["person_id"]
    named = world.post(
        ADMIN_EMAIL,
        "/household",
        {"person": {"full_name": "Hermana", "is_minor": True}, "sponsor_person_id": tenant},
    )
    assert named.status_code == 201
    assert named.json()["relation"]["sponsor_person_id"] == tenant
    assert world.post(ADMIN_EMAIL, "/household", minor).status_code == 422  # must name a sponsor
    other = {"person": {"full_name": "Primo", "is_minor": True}, "sponsor_person_id": str(uuid4())}
    assert world.post(OWNER_EMAIL, "/household", other).status_code == 403


def test_the_sponsor_closes_their_household_member_and_nobody_else_does(world: Setup) -> None:
    world.make_owner()
    member_ = world.post(
        OWNER_EMAIL, "/household", {"person": {"full_name": "Hijo Menor", "is_minor": True}}
    ).json()["relation"]["id"]
    owner_relation = next(r["id"] for r in world.get(ADMIN_EMAIL).json() if r["kind"] == "owner")

    assert world.post(STRANGER, f"/relations/{member_}/close").status_code == 403
    assert world.post(OWNER_EMAIL, f"/relations/{owner_relation}/close").status_code == 403
    closed = world.post(OWNER_EMAIL, f"/relations/{member_}/close")
    assert closed.status_code == 200 and closed.json()[0]["valid_until"] is not None
    assert world.post(OWNER_EMAIL, f"/relations/{member_}/close").status_code == 404  # ended
    assert world.post(ADMIN_EMAIL, f"/relations/{owner_relation}/close").status_code == 200


def test_leases_are_extended_by_the_owner_and_shortened_by_the_administrator(world: Setup) -> None:
    world.make_owner()
    tenancy = world.lease(days=30).json()["relation"]["id"]
    longer, shorter = str(world.today + timedelta(days=60)), str(world.today + timedelta(days=10))

    assert (
        world.post(STRANGER, f"/relations/{tenancy}/lease-end", {"end": longer}).status_code == 403
    )
    assert (
        world.post(OWNER_EMAIL, f"/relations/{tenancy}/lease-end", {"end": shorter}).status_code
        == 422
    )
    extended = world.post(OWNER_EMAIL, f"/relations/{tenancy}/lease-end", {"end": longer})
    assert extended.status_code == 200
    assert extended.json()[0]["valid_until"].startswith(f"{world.today + timedelta(days=61)}T05:00")
    assert (
        world.post(ADMIN_EMAIL, f"/relations/{tenancy}/lease-end", {"end": shorter}).status_code
        == 200
    )


def test_a_lease_marked_not_renewing_is_never_extended_and_allows_a_successor(world: Setup) -> None:
    world.make_owner()
    tenancy = world.lease(days=30).json()["relation"]["id"]

    marked = world.post(OWNER_EMAIL, f"/relations/{tenancy}/not-renewing")

    assert marked.status_code == 200 and marked.json()["not_renewing"] is True
    assert world.post(ADMIN_EMAIL, f"/relations/{tenancy}/not-renewing").status_code == 403
    again = world.post(OWNER_EMAIL, f"/relations/{tenancy}/not-renewing")
    assert again.status_code == 422
    late = {"end": str(world.today + timedelta(days=90))}
    assert world.post(OWNER_EMAIL, f"/relations/{tenancy}/lease-end", late).status_code == 422


def test_an_owner_moves_a_tenancy_that_has_not_started(world: Setup) -> None:
    world.make_owner()
    future = world.lease(days=60, start_in=20).json()["relation"]["id"]
    new_start = str(world.today + timedelta(days=30))

    moved = world.post(
        OWNER_EMAIL,
        f"/relations/{future}/lease-dates",
        {"start": new_start, "end": str(world.today + timedelta(days=90))},
    )

    assert moved.status_code == 200
    assert moved.json()[0]["valid_from"].startswith(f"{new_start}T05:00:00")
    started = world.lease(days=40, start_in=0, document="8888888").json()["relation"]["id"]
    refused = world.post(OWNER_EMAIL, f"/relations/{started}/lease-dates", {"start": new_start})
    assert refused.status_code == 422  # one that has started is not moved


def test_another_communitys_unit_or_relation_is_a_plain_404(world: Setup) -> None:
    world.make_owner()
    unknown_unit = f"/communities/{world.community}/units/{uuid4()}"

    for call in (
        world.client.get(f"{unknown_unit}/relations", headers=world.headers(ADMIN_EMAIL)),
        world.client.post(
            f"{unknown_unit}/owners",
            json={"person_id": str(world.tenant)},
            headers=world.headers(ADMIN_EMAIL),
        ),
    ):
        assert call.status_code == 404
    assert world.post(ADMIN_EMAIL, f"/relations/{uuid4()}/close").status_code == 404


def rows(session_factory: sessionmaker[Session], community: UUID, table: str) -> int:
    with session_factory() as session:
        set_community_context(session, community)
        return session.execute(text(f"SELECT count(*) FROM residents.{table}")).scalar_one()


def test_a_refused_registration_writes_nothing(
    world: Setup, session_factory: sessionmaker[Session]
) -> None:
    world.make_owner()
    world.post(ADMIN_EMAIL, "/owners", {"person_id": str(world.tenant)})
    before = {t: rows(session_factory, world.community, t) for t in ("person", "change_log")}
    third = {
        "person": {
            "full_name": "Tercero",
            "document_type": "CC",
            "document_number": "3.333.333",
            "email": "third@example.com",
        }
    }

    assert world.post(ADMIN_EMAIL, "/owners", third).status_code == 409  # at most 2 owners

    after = {t: rows(session_factory, world.community, t) for t in ("person", "change_log")}
    assert after == before


def test_a_resident_registering_someone_never_learns_whether_their_address_has_an_account(
    world: Setup, session_factory: sessionmaker[Session]
) -> None:
    world.make_owner()
    with_account = {
        "person": {
            "full_name": "Con Cuenta",
            "document_type": "CC",
            "document_number": "4444444",
            "email": STRANGER,
        }
    }
    without = {
        "person": {
            "full_name": "Sin Cuenta",
            "document_type": "CC",
            "document_number": "5555555",
            "email": "nobody@example.com",
        }
    }

    first = world.post(OWNER_EMAIL, "/household", with_account)
    second = world.post(OWNER_EMAIL, "/household", without)

    assert first.status_code == second.status_code == 201  # the same answer
    assert rows(session_factory, world.community, "membership") == 4  # no account was linked
    with session_factory() as session:
        set_community_context(session, world.community)
        linked = session.execute(
            text("SELECT count(*) FROM residents.person WHERE id = :id AND account_id IS NOT NULL"),
            {"id": first.json()["person_id"]},
        ).scalar_one()
    assert linked == 0


def test_a_tenant_registers_household_and_neither_they_nor_the_household_manage_the_lease(
    world: Setup,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
) -> None:
    world.make_owner()
    _, relative = member(session_factory, open_account, world.clock, world.community, RELATIVE)
    with session_factory.begin() as session:
        set_community_context(session, world.community)
        use = people(session, world.clock)
        tenancy = use.register_tenant(
            world.community,
            world.unit,
            world.tenant,
            owner_id=world.owner,
            start=world.today,
            end=world.today + timedelta(days=30),
            by=ADMIN,
        )
        use.register_household(
            world.community, world.unit, relative, sponsor_id=world.tenant, by=ADMIN
        )
    minor = {"person": {"full_name": "Hija", "is_minor": True}}
    lease = f"/relations/{tenancy.id}"
    dates = {"start": str(world.today), "end": str(world.today + timedelta(days=40))}

    own = world.post(TENANT_EMAIL, "/household", minor)

    assert own.status_code == 201
    assert own.json()["relation"]["sponsor_person_id"] == str(world.tenant)
    for who in (TENANT_EMAIL, RELATIVE):  # the lease is the owner's
        assert world.post(who, f"{lease}/lease-end", {"end": dates["end"]}).status_code == 403
        assert world.post(who, f"{lease}/not-renewing").status_code == 403
        assert world.post(who, f"{lease}/lease-dates", dates).status_code == 403
        assert world.post(who, "/tenants", {**minor, **dates}).status_code == 403
    assert world.post(RELATIVE, "/household", minor).status_code == 403  # a member does not sponsor
    assert world.post(RELATIVE, f"{lease}/close").status_code == 403
    assert world.get(TENANT_EMAIL).status_code == 200
    assert world.get(RELATIVE).status_code == 200  # related to the unit: may read it


def test_another_communitys_real_unit_looks_like_a_missing_one(
    world: Setup, session_factory: sessionmaker[Session]
) -> None:
    world.make_owner()
    foreign = new_unit(session_factory, new_community(session_factory, "800197268-4"))
    path = f"/communities/{world.community}/units/{foreign}"

    listing = world.client.get(f"{path}/relations", headers=world.headers(ADMIN_EMAIL))
    owner = world.client.post(
        f"{path}/owners", json={"person_id": str(world.tenant)}, headers=world.headers(ADMIN_EMAIL)
    )

    assert listing.status_code == owner.status_code == 404
    assert listing.json() == {"detail": "Unit not found"}


def test_a_residents_waiting_person_is_not_linked_to_the_address_owner_on_activation(
    world: Setup,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
) -> None:
    """A resident registers someone at the address of a neighbour with no account. When that
    neighbour activates an invitation they are NOT attached to the person the resident made up
    (author, 2026-12-08, option A): only persons staff vouched for are linked. Staff can then
    register the neighbour properly."""
    victim = "victim@example.com"
    world.make_owner()
    made_up = world.post(
        OWNER_EMAIL,
        "/household",
        {
            "person": {
                "full_name": "Nombre Inventado",
                "document_type": "CC",
                "document_number": "9999999",
                "email": victim,
            }
        },
    )
    assert made_up.status_code == 201  # a resident's registration: the person only waits
    open_account("root@example.com", administrator=True)
    invited = world.client.post(
        "/identity/invitations",
        json={"email": victim, "full_name": "Vecino Real"},
        headers=world.headers("root@example.com"),
    )
    token = INVITATION_TOKENS.issue(InvitationId(UUID(invited.json()["id"])))

    activated = world.client.post(
        "/identity/invitations/activate", json={"token": token, "password": PASSWORD}
    )

    assert activated.status_code == 201
    with session_factory() as session:
        set_community_context(session, world.community)
        account = session.execute(
            text("SELECT account_id FROM residents.person WHERE id = :id"),
            {"id": made_up.json()["person_id"]},
        ).scalar_one()
    assert account is None  # the real neighbour is not the invented person
    registered_properly = world.post(
        ADMIN_EMAIL,
        "/owners",
        {
            "person": {
                "full_name": "Vecino Real",
                "document_type": "CC",
                "document_number": "1010101",
                "email": victim,
            }
        },
    )
    assert registered_properly.status_code == 201  # linked at once: the account exists now
    with session_factory() as session:
        set_community_context(session, world.community)
        members = session.execute(text("SELECT account_id FROM residents.membership")).all()
    assert UUID(activated.json()["id"]) in {m[0] for m in members}

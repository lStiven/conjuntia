"""What a person and whoever convenes read of an assembly, against PostgreSQL (B1, B4 to B6): the
queries behind `my-units`, `quorum`, `attendance/not-voting` and `units`, and the boundary between
communities. The rules themselves are in `unit/test_reading.py` and `unit/test_convener_view.py`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from tests.assemblies.integration.test_attendance import scan, screen_code
from tests.assemblies.integration.test_convene import Headers, community_with_admin
from tests.assemblies.integration.test_opening import open_it, opened_ready, units
from tests.assemblies.integration.test_proxies import grant, person_of
from tests.residents.integration.support import ADMIN, member, new_unit, people

from mi_conjunto.communities.api import UnitId
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock


def read(client: TestClient, who: dict[str, str], community: UUID, path: str) -> Any:
    return client.get(f"/communities/{community}/assemblies/{path}", headers=who)


def test_my_units_come_from_the_community_until_the_opening_and_from_its_copy_afterwards(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community, ("40", "30", "20", "10"))
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    holder = auth_headers("o1@example.com")
    grantee = person_of(session_factory, community, ids[1])
    given = grant(client, auth_headers("o0@example.com"), community, assembly, ids[0], grantee)
    assert given.status_code == 201

    waiting = read(client, holder, community, f"{assembly}/my-units").json()
    bystander = read(
        client, auth_headers("o2@example.com"), community, f"{assembly}/my-units"
    ).json()
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    with session_factory.begin() as session:  # changed once the assembly is open
        set_community_context(session, community)
        session.execute(text("UPDATE communities.unit SET coefficient = 1"))
    code = screen_code(client, admin, community, assembly)
    assert scan(client, holder, community, assembly, ids[0], code).status_code == 201
    opened = read(client, holder, community, f"{assembly}/my-units").json()

    own, represented = waiting
    assert own == {
        "unit_id": str(ids[1]),
        "tower": "A",
        "number": "2",
        "relation": "owner",
        "grantor_name": None,
        "coefficient": "30.000000",
        "may_vote": None,
        "attendance": None,
    }
    assert (represented["unit_id"], represented["relation"]) == (str(ids[0]), "proxy")
    assert (represented["grantor_name"], represented["coefficient"]) == ("Owner 0", "40.000000")
    assert [u["unit_id"] for u in bystander] == [str(ids[2])]  # nothing of the others' proxy
    assert [(u["coefficient"], u["may_vote"]) for u in opened] == [
        ("30.000000", True),
        ("40.000000", True),
    ]
    # Only the unit that was registered, not the other one of the same person.
    assert opened[0]["attendance"] is None
    assert opened[1]["attendance"]["method"] == "qr"


def test_the_convener_reads_the_units_present_from_what_the_opening_copied(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
) -> None:
    """Two owners of one unit arrive and count once, a unit that owes counts but does not vote,
    and a unit loaded after the opening is not one of the assembly."""
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    ids = units(session_factory, open_account, clock, community, ("40", "10.000001", "29.999999"))
    ids.append(new_unit(session_factory, community, "0", coefficient="20"))
    _, second = member(session_factory, open_account, clock, community, "second@example.com")
    with session_factory.begin() as session:
        set_community_context(session, community)
        people(session, clock).register_owner(community, UnitId(ids[0]), second, ADMIN)
    owes = client.post(
        f"/communities/{community}/account-status/units/{ids[1]}/items",
        json={"kind": "fine", "reason": "Multa"},
        headers=admin,
    )
    assert owes.status_code == 201, owes.text
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    new_unit(session_factory, community, "3B", coefficient="5")
    code = screen_code(client, admin, community, assembly)

    for who, unit in (("o0", ids[0]), ("second", ids[0])):
        arrived = scan(client, auth_headers(f"{who}@example.com"), community, assembly, unit, code)
        assert arrived.status_code in (200, 201)
    one_unit = read(client, admin, community, f"{assembly}/quorum").json()
    scan(client, auth_headers("o1@example.com"), community, assembly, ids[1], code)
    two_units = read(client, admin, community, f"{assembly}/quorum").json()

    assert one_unit == {
        "present_coefficient": "40.000000",
        "total_coefficient": "100.000000",
        "reached": False,
        "units_present": 1,
        "units_total": 4,
        "units_not_voting": 0,
    }
    assert (two_units["present_coefficient"], two_units["reached"]) == ("50.000001", True)
    assert (two_units["units_present"], two_units["units_not_voting"]) == (2, 1)
    not_voting = read(client, admin, community, f"{assembly}/attendance/not-voting").json()
    assert not_voting == [{"unit_id": str(ids[1]), "tower": "A", "number": "2"}]
    listed = read(client, admin, community, f"{assembly}/units").json()
    assert [(unit["unit_id"], unit["number"]) for unit in listed] == [
        (str(ids[3]), "0"),
        (str(ids[0]), "1"),
        (str(ids[1]), "2"),
        (str(ids[2]), "3"),
    ]


@pytest.mark.parametrize("path", ["my-units", "quorum", "attendance/not-voting", "units"])
def test_another_communitys_assembly_reads_like_a_missing_one(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Headers,
    clock: ManualClock,
    path: str,
) -> None:
    community, admin = community_with_admin(session_factory, open_account, clock, auth_headers)
    units(session_factory, open_account, clock, community)
    other, _ = community_with_admin(
        session_factory, open_account, clock, auth_headers, "900123457-5", "other@example.com"
    )
    assembly, admin = opened_ready(client, auth_headers, community, clock, admin)
    assert open_it(client, admin, community, assembly, 4).status_code == 200
    stranger = auth_headers("other@example.com")

    assert read(client, admin, community, f"{assembly}/{path}").status_code == 200
    foreign = read(client, stranger, other, f"{assembly}/{path}")
    missing = read(client, stranger, other, f"{uuid4()}/{path}")

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()

"""M8.3: the endpoints of `communities` ask for community permissions.

A community's own administrator loads units and changes rules; a member holding only one of the two
permissions gets 403 on the other; an account outside the community gets 404; the audit rows name
the account that acted.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from tests.conftest import ManualClock

from mi_conjunto.communities.adapters.tables import CoefficientChangeRow, RuleChangeRow
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context

from .support import BEA, make_administrator, member, new_community

CAI = "cai@example.com"
DAN = "dan@example.com"
CSV = {"content-type": "text/csv"}
UNITS = "tower,number,coefficient\nA,1,50\nA,2,50\n"


def give_role(
    client: TestClient, headers: dict[str, str], community: UUID, person: UUID, *permissions: str
) -> None:
    role = client.post(
        f"/communities/{community}/roles",
        json={"name": "+".join(permissions), "permissions": list(permissions)},
        headers=headers,
    )
    assert role.status_code == 201
    assignment = client.post(
        f"/communities/{community}/role-assignments",
        json={"person_id": str(person), "role_id": role.json()["id"]},
        headers=headers,
    )
    assert assignment.status_code == 201


def test_community_permissions_rule_the_units_and_rules_endpoints(
    client: TestClient,
    session_factory: sessionmaker[Session],
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    clock: ManualClock,
) -> None:
    community = new_community(session_factory)
    bea_account, bea = member(session_factory, open_account, clock, community)
    _, cai = member(session_factory, open_account, clock, community, CAI)
    _, dan = member(session_factory, open_account, clock, community, DAN)
    make_administrator(session_factory, clock, community, bea)
    open_account("eve@example.com")
    boss = auth_headers(BEA)
    give_role(client, boss, community, cai, "units.manage")
    give_role(client, boss, community, dan, "community.configure")
    units, rules = f"/communities/{community}/units", f"/communities/{community}/rules"

    # The community's administrator: every staff permission, no platform administrator needed.
    assert client.post(units, content=UNITS, headers={**boss, **CSV}).status_code == 201
    assert client.get(units, headers=boss).status_code == 200
    changed = client.patch(rules, json={"min_notice_days": 20}, headers=boss)
    assert changed.status_code == 200

    # Each permission opens only its own endpoints.
    treasurer, secretary = auth_headers(CAI), auth_headers(DAN)
    assert client.get(units, headers=treasurer).status_code == 200
    assert client.get(rules, headers=treasurer).status_code == 403
    assert client.patch(rules, json={"min_notice_days": 30}, headers=treasurer).status_code == 403
    assert client.get(rules, headers=secretary).status_code == 200
    assert client.get(units, headers=secretary).status_code == 403
    assert client.post(units, content=UNITS, headers={**secretary, **CSV}).status_code == 403
    # Any member reads the community itself.
    assert client.get(f"/communities/{community}", headers=secretary).status_code == 200

    # Someone with an account but no place in the community cannot tell it exists.
    stranger = auth_headers("eve@example.com")
    for response in (
        client.get(units, headers=stranger),
        client.get(rules, headers=stranger),
        client.get(f"/communities/{community}", headers=stranger),
    ):
        assert response.status_code == 404

    # The audit names the account that acted.
    with session_factory() as session:
        set_community_context(session, community)
        by = session.scalars(select(RuleChangeRow.changed_by)).all()
    assert by == [bea_account]

    # A platform administrator's changes are marked, the community's own are not.
    open_account("root@example.com", administrator=True)
    root = auth_headers("root@example.com")
    assert client.patch(rules, json={"min_notice_days": 25}, headers=root).status_code == 200
    audit = client.get(f"{rules}/changes", headers=boss).json()
    assert {(c["new_value"], c["by_platform"]) for c in audit} == {("20", False), ("25", True)}

    # The coefficient audit marks it too.
    unit = client.get(units, headers=boss).json()[0]["id"]
    for headers, value in ((boss, "10"), (root, "11")):
        changed = client.patch(f"{units}/{unit}", json={"coefficient": value}, headers=headers)
        assert changed.status_code == 200
    with session_factory() as session:
        set_community_context(session, community)
        marks = session.execute(
            select(CoefficientChangeRow.new_coefficient, CoefficientChangeRow.by_platform)
        ).all()
    assert {(str(c), flag) for c, flag in marks} == {("10.000000", False), ("11.000000", True)}

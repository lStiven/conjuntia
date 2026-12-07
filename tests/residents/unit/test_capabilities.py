"""The fixed matrix of what each kind of relation lets a person do with their unit (M8.2c;
"strict" matrix approved by the author, 2026-12-07)."""

from __future__ import annotations

import pytest

from mi_conjunto.residents.domain.capabilities import Capability, capabilities
from mi_conjunto.residents.domain.relations import RelationKind

OWNER, TENANT, HOUSEHOLD = RelationKind.OWNER, RelationKind.TENANT, RelationKind.HOUSEHOLD
OWNER_CAPABILITIES = {  # approved explicitly: a new capability is not an owner's by default
    Capability.VOTE,
    Capability.ENROL_LOTTERY,
    Capability.ADMINISTER_HOUSEHOLD,
    Capability.AUTHORISE_VISITORS,
    Capability.REQUEST_RESERVATIONS,
    Capability.CREATE_SERVICE_REQUESTS,
}


def held(kind: RelationKind, *, leased: bool = False, lottery: bool = False) -> set[Capability]:
    return set(capabilities(kind, leased=leased, tenant_may_enter_lottery=lottery))


def test_an_owner_of_a_unit_nobody_rents_does_everything_a_resident_does() -> None:
    assert held(OWNER) == OWNER_CAPABILITIES


def test_while_the_unit_is_leased_the_owner_does_not_reserve_and_keeps_the_rest() -> None:
    assert held(OWNER, leased=True) == OWNER_CAPABILITIES - {Capability.REQUEST_RESERVATIONS}


def test_a_tenant_never_votes_and_the_lottery_depends_on_the_community_rule() -> None:
    without = held(TENANT)
    assert Capability.VOTE not in without and Capability.ENROL_LOTTERY not in without
    assert without == {
        Capability.ADMINISTER_HOUSEHOLD,
        Capability.AUTHORISE_VISITORS,
        Capability.REQUEST_RESERVATIONS,
        Capability.CREATE_SERVICE_REQUESTS,
    }
    assert held(TENANT, lottery=True) == without | {Capability.ENROL_LOTTERY}


def test_a_household_member_only_authorises_visitors_and_creates_requests() -> None:
    assert held(HOUSEHOLD) == {Capability.AUTHORISE_VISITORS, Capability.CREATE_SERVICE_REQUESTS}


@pytest.mark.parametrize("kind", list(RelationKind))
def test_the_lease_does_not_change_what_a_tenant_or_a_member_may_do(kind: RelationKind) -> None:
    if kind is not OWNER:
        assert held(kind, leased=True) == held(kind, leased=False)


def test_an_actor_can_only_on_the_units_they_have_a_relation_with() -> None:
    from uuid import uuid4

    from mi_conjunto.communities.api import CommunityId, UnitId
    from mi_conjunto.residents.domain.actor import Actor, Standing, UnitRelation
    from mi_conjunto.residents.domain.person import PersonId

    mine, other = UnitId(uuid4()), UnitId(uuid4())
    standing = Standing(
        PersonId(uuid4()), frozenset(), (UnitRelation(mine, RelationKind.TENANT, leased=True),)
    )
    actor = Actor.member(uuid4(), CommunityId(uuid4()), standing)

    assert standing.is_member
    assert actor.can(Capability.REQUEST_RESERVATIONS, mine)
    assert not actor.can(Capability.REQUEST_RESERVATIONS, other)
    assert not actor.can(Capability.VOTE, mine)
    assert not actor.can(Capability.ENROL_LOTTERY, mine)
    assert actor.can(Capability.ENROL_LOTTERY, mine, tenant_may_enter_lottery=True)


def test_nobody_with_no_role_and_no_relation_is_a_member() -> None:
    from uuid import uuid4

    from mi_conjunto.residents.domain.actor import Standing
    from mi_conjunto.residents.domain.person import PersonId

    assert not Standing(PersonId(uuid4()), frozenset(), ()).is_member


def test_a_platform_administrator_holds_every_permission_and_no_unit_capability() -> None:
    from uuid import uuid4

    from mi_conjunto.communities.api import CommunityId, UnitId
    from mi_conjunto.residents.domain.actor import Actor
    from mi_conjunto.residents.domain.permissions import Permission

    actor = Actor.platform(uuid4(), CommunityId(uuid4()))

    assert all(actor.has(permission) for permission in Permission)
    assert actor.is_platform and actor.person_id is None
    assert not actor.can(Capability.AUTHORISE_VISITORS, UnitId(uuid4()))

"""What a person may do with their unit, from the kind of their relation with it (M8.2c).

Unit capabilities are not granted by roles: one fixed matrix says what an owner, a tenant and a
household member do (the "strict" matrix, approved by the author 2026-12-07; widening it is a
business decision). Votes stay one per unit and a tenant never votes (rule 9 gives the vote to
the owner or their proxy). One actor makes the unit's reservations: the tenant while a tenancy
exists, the owner only when there is none (author, 2026-12-07).
"""

from __future__ import annotations

from enum import StrEnum

from mi_conjunto.residents.domain.relations import RelationKind


class Capability(StrEnum):
    ADMINISTER_HOUSEHOLD = "unit.administer"
    AUTHORISE_VISITORS = "access.authorize"
    VOTE = "assembly.vote"
    REQUEST_RESERVATIONS = "reservations.request"
    CREATE_SERVICE_REQUESTS = "service_requests.create"
    ENROL_LOTTERY = "lottery.enrol"


def capabilities(
    kind: RelationKind, *, leased: bool, tenant_may_enter_lottery: bool
) -> frozenset[Capability]:
    """What one relation of `kind` allows on its unit. `leased`: the unit has a tenancy in
    force. `tenant_may_enter_lottery`: the community's rule of that name (read by the module
    that asks, so a request does not load rules it does not need)."""
    match kind:
        case RelationKind.OWNER:
            held = set(Capability)
            if leased:
                held.discard(Capability.REQUEST_RESERVATIONS)
            return frozenset(held)
        case RelationKind.TENANT:
            held = {
                Capability.ADMINISTER_HOUSEHOLD,
                Capability.AUTHORISE_VISITORS,
                Capability.REQUEST_RESERVATIONS,
                Capability.CREATE_SERVICE_REQUESTS,
            }
            if tenant_may_enter_lottery:
                held.add(Capability.ENROL_LOTTERY)
            return frozenset(held)
        case RelationKind.HOUSEHOLD:
            return frozenset({Capability.AUTHORISE_VISITORS, Capability.CREATE_SERVICE_REQUESTS})

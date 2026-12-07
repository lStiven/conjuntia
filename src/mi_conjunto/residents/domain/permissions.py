"""The catalogue of staff permissions (M8.2).

Roles carry these and nothing else. What a resident may do with their unit (vote, reserve,
authorise visitors) is not here: it follows from the kind of their relation with the unit.
The test that fails when a module's `CLAUDE.md` lists a permission missing here comes with
the routes (M8.2c), where it can tell staff permissions from unit capabilities.
"""

from __future__ import annotations

from enum import StrEnum


class Permission(StrEnum):
    """A new permission needs a migration of the `role` check and an entry in its module's
    `CLAUDE.md` (`announcements.publish` comes with the announcements)."""

    COMMUNITY_CONFIGURE = "community.configure"  # rules, roles and assignments
    UNITS_MANAGE = "units.manage"  # units, people and their relations
    EVENTS_CONVENE = "events.convene"  # assemblies
    RESERVATIONS_APPROVE = "reservations.approve"
    SERVICE_REQUESTS_HANDLE = "service_requests.handle"
    GATEHOUSE_OPERATE = "gatehouse.operate"

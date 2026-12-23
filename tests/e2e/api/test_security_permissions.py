"""Phase 3, S8: every kind of caller against the community's read routes, over the real server.

The expected answer comes from the permission each route requires (the route's own
`CommunityAccess`): no session 401, a stranger to the community 404, a member without the
permission 403, with it 200; the platform holds every staff permission.
"""

from __future__ import annotations

from collections.abc import Callable

from httpx2 import Client
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, Platform, register_guard

Builder = Callable[..., Community]

MEMBER = None  # any member of the community
UNITS, CONFIGURE, GATE = "units.manage", "community.configure", "gatehouse.operate"

ROUTES: list[tuple[str, str | None]] = [
    ("", MEMBER),
    ("/units", UNITS),
    ("/units/{unit}", UNITS),
    ("/account-status/units/{unit}/items", UNITS),
    ("/rules", CONFIGURE),
    ("/rules/changes", CONFIGURE),
    ("/roles", CONFIGURE),
    ("/role-assignments", CONFIGURE),
    ("/gates", GATE),
    ("/gate/packages", GATE),
    ("/gate/units", GATE),
    ("/units/{unit}/residents", GATE),
]


def test_s8_each_caller_gets_401_404_403_or_200_exactly_as_the_route_requires(
    api: Client, server: Server, platform: Platform, community: Builder
) -> None:
    built, other = community(units=1, owners=1), community(units=1, owners=0)
    owner = built.owners[built.units[0]]
    guard = register_guard(api, server.invitation_secret, platform, built)
    every = {UNITS, CONFIGURE, GATE}
    callers: dict[str, tuple[dict[str, str] | None, set[str] | None]] = {
        # name: (headers, staff permissions held; None = not a member)
        "anonymous": ({}, None),
        "stranger (another community's administrator)": (other.admin.headers, None),
        "owner": (owner.headers, set()),
        "guard": (guard.headers, {GATE}),
        "administrator": (built.admin.headers, every),
        "platform": (platform.headers, every),
    }
    mismatches = []

    for name, (headers, held) in callers.items():
        for path, required in ROUTES:
            url = f"{built.base}{path.format(unit=built.units[0])}"
            if name == "anonymous":
                expected = 401
            elif held is None:
                expected = 404
            elif required is None or required in held:
                expected = 200
            else:
                expected = 403
            got = api.get(url, headers=headers).status_code
            if got != expected:
                mismatches.append((name, path, expected, got))

    assert mismatches == []

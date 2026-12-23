"""Phase 3, S1, S2, S13: another community is indistinguishable from one that does not exist,
over the real server and its connection pool.

Each probe is compared with the same request against a random id: same status, same body, same
headers (except `date`). A write aimed at the other community must also leave it unchanged.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

from httpx2 import Client, Response
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, expect, person_data, unique_email

Builder = Callable[..., Community]

# (method, path under /communities/{c}, JSON body or None); `{unit}` is a unit of the target.
PROBES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "", None),
    ("GET", "/units", None),
    ("GET", "/units/{unit}", None),
    ("GET", "/rules", None),
    ("GET", "/rules/changes", None),
    ("GET", "/roles", None),
    ("GET", "/role-assignments", None),
    ("GET", "/units/{unit}/relations", None),
    ("GET", "/units/{unit}/residents", None),
    ("GET", "/units/{unit}/movements", None),
    ("GET", "/units/{unit}/visitor-qrs", None),
    ("GET", "/units/{unit}/passes", None),
    ("GET", "/units/{unit}/packages", None),
    ("GET", "/gate/units", None),
    ("GET", "/account-status/units/{unit}/items", None),
    ("GET", "/account-status/units/{unit}/standing", None),
    ("PATCH", "/rules", {"max_tenants_per_unit": 3}),
    ("PATCH", "/units/{unit}", {"coefficient": "1"}),
    ("POST", "/roles", {"name": "intrusa", "permissions": ["units.manage"]}),
    ("POST", "/account-status/units/{unit}/items", {"kind": "fine", "reason": "x"}),
]


def _comparable(response: Response) -> tuple[int, str, dict[str, str]]:
    headers = {k: v for k, v in response.headers.items() if k.lower() != "date"}
    return response.status_code, response.text, headers


def _call(
    api: Client, headers: dict[str, str], community: UUID, unit: UUID, probe: Any
) -> Response:
    method, path, body = probe
    url = f"/communities/{community}{path.format(unit=unit)}"
    if body is None:
        return api.request(method, url, headers=headers)
    return api.request(method, url, headers=headers, json=body)


def test_s1_every_route_of_another_community_answers_exactly_like_a_missing_one(
    api: Client, community: Builder
) -> None:
    a, b = community(units=1, owners=1), community(units=1, owners=0)
    rules_before = expect(api.get(f"{b.base}/rules", headers=b.admin.headers), 200).json()
    unit_before = expect(api.get(f"{b.base}/units/{b.units[0]}", headers=b.admin.headers), 200)
    missing = uuid4()

    for probe in PROBES:
        other = _call(api, a.admin.headers, b.id, b.units[0], probe)
        nowhere = _call(api, a.admin.headers, missing, b.units[0], probe)
        assert other.status_code == 404, (probe, other.text)
        assert _comparable(other) == _comparable(nowhere), probe

    # The writes reached nothing.
    assert expect(api.get(f"{b.base}/rules", headers=b.admin.headers), 200).json() == rules_before
    unit_after = expect(api.get(f"{b.base}/units/{b.units[0]}", headers=b.admin.headers), 200)
    assert unit_after.json() == unit_before.json()
    roles = expect(api.get(f"{b.base}/roles", headers=b.admin.headers), 200).json()
    assert "intrusa" not in {role["name"] for role in roles}
    items = api.get(f"{b.base}/account-status/units/{b.units[0]}/items", headers=b.admin.headers)
    assert expect(items, 200).json() == []


def test_s2_a_unit_of_another_community_inside_ones_own_looks_like_a_missing_unit(
    api: Client, community: Builder
) -> None:
    a, b = community(units=1, owners=0), community(units=1, owners=0)
    unit_probes = [p for p in PROBES if "{unit}" in p[1]]

    for probe in unit_probes:
        foreign = _call(api, a.admin.headers, a.id, b.units[0], probe)
        missing = _call(api, a.admin.headers, a.id, uuid4(), probe)
        assert foreign.status_code == 404, (probe, foreign.text)
        assert _comparable(foreign) == _comparable(missing), probe
    owner = api.post(
        f"{a.base}/units/{b.units[0]}/owners",
        headers=a.admin.headers,
        json={"person": person_data(unique_email("cross"), "Cruzada")},
    )
    assert owner.status_code == 404, owner.text


def test_s13_a_burst_of_interleaved_requests_never_sees_the_other_communitys_rows(
    server: Server, community: Builder
) -> None:
    a, b = community(units=3, owners=0), community(units=2, owners=0)
    expected = {a.id: set(a.units), b.id: set(b.units)}
    calls = [a, b] * 100  # 200 requests alternating over the same pooled connections

    def one(built: Community) -> tuple[UUID, set[UUID]]:
        with Client(base_url=server.base_url, timeout=30) as client:
            listed = expect(client.get(f"{built.base}/units", headers=built.admin.headers), 200)
            return built.id, {UUID(unit["id"]) for unit in listed.json()}

    with ThreadPoolExecutor(max_workers=16) as pool:
        seen = list(pool.map(one, calls))

    assert len(seen) == 200
    for community_id, units in seen:
        assert units == expected[community_id]

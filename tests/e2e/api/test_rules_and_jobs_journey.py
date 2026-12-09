"""Phase 2, J11-J12: a community's rules change only what is sent and audit each change; the job
queue runs only for the holder of its secret."""

from __future__ import annotations

from collections.abc import Callable

from httpx2 import Client
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, bearer, expect

Builder = Callable[..., Community]


def test_j11_a_rules_change_touches_only_what_was_sent_and_each_change_is_listed(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=0)
    headers = built.admin.headers
    url = f"{built.base}/rules"
    me = expect(api.get("/identity/me", headers=headers), 200).json()

    defaults = expect(api.get(url, headers=headers), 200).json()
    changed = expect(api.patch(url, headers=headers, json={"max_tenants_per_unit": 3}), 200)
    unchanged = expect(api.patch(url, headers=headers, json={"max_tenants_per_unit": 3}), 200)
    now = expect(api.get(url, headers=headers), 200).json()
    changes = expect(api.get(f"{url}/changes", headers=headers), 200).json()

    assert defaults["max_tenants_per_unit"] == 2
    assert changed.json()["changed"] == ["max_tenants_per_unit"]
    assert unchanged.json()["changed"] == []  # the same value again writes nothing
    assert now == {**defaults, "max_tenants_per_unit": 3}
    assert len(changes) == 1
    change = changes[0]
    assert (change["rule"], change["previous_value"], change["new_value"]) == (
        "max_tenants_per_unit",
        "2",
        "3",
    )
    assert (change["changed_by"], change["by_platform"]) == (me["id"], False)


def test_j12_the_job_queue_runs_only_with_its_own_secret(api: Client, server: Server) -> None:
    url = "/internal/jobs/run"

    anonymous = api.post(url)
    wrong = api.post(url, headers=bearer("x" * 40))
    as_a_user_token = api.post(url, headers=bearer(server.invitation_secret))  # another secret
    ran = api.post(url, headers=bearer(server.job_runner_secret))

    assert anonymous.status_code == wrong.status_code == as_a_user_token.status_code == 401
    assert ran.status_code == 200, ran.text
    assert all(isinstance(count, int) for count in ran.json().values())

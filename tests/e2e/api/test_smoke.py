"""The e2e harness itself: a real server answers, and the seed builds a community through HTTP
with a community administrator who is not a platform one, and an owner with an account."""

from __future__ import annotations

from collections.abc import Callable

from httpx2 import Client
from tests.e2e.helpers import Community, expect


def test_the_real_server_answers_health(api: Client) -> None:
    assert api.get("/health").status_code == 200


def test_the_seed_builds_a_community_with_its_own_administrator_and_an_owner(
    api: Client, community: Callable[..., Community]
) -> None:
    built = community(units=3, owners=1)

    listed = expect(api.get(f"{built.base}/units", headers=built.admin.headers), 200)
    mine = expect(api.get("/me/communities", headers=built.admin.headers), 200)
    owner = built.owners[built.units[0]]
    owners_view = expect(api.get("/me/communities", headers=owner.headers), 200)

    assert len(listed.json()) == 3
    assert [e["community_id"] for e in mine.json()["communities"]] == [str(built.id)]
    assert [e["community_id"] for e in owners_view.json()["communities"]] == [str(built.id)]
    assert owners_view.json()["communities"][0]["person_id"] == str(owner.person_id)

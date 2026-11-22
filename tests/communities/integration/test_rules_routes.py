"""Configurable rules over HTTP: GET and PATCH .../rules, GET .../rules/changes (rule 16)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.tables import CommunityRulesRow
from mi_conjunto.communities.api import CommunityId, LotteryFrequency, community_rules
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_units_routes import community


@contextmanager
def patch_lock_timeout(ms: int) -> Iterator[None]:
    """The route builds its repository with the module's default lock timeout; shorten it."""
    with pytest.MonkeyPatch.context() as monkey:
        monkey.setattr(PostgresRulesRepository.__init__, "__defaults__", (ms,))
        yield


DEFAULTS = {
    "unit_with_outstanding_items_may_vote": False,
    "max_proxies_per_person": 2,
    "min_notice_days": 15,
    "temporary_pass_days": 1,
    "tenant_may_enter_lottery": False,
    "max_people_per_tenant": 4,
    "lottery_frequency": "yearly",
}


@pytest.fixture
def admin_id(open_account: Callable[..., AccountId]) -> AccountId:
    return open_account(administrator=True)


@pytest.fixture
def admin(admin_id: AccountId, auth_headers: Callable[..., dict[str, str]]) -> dict[str, str]:
    return auth_headers()


def get_rules(client: TestClient, headers: dict[str, str], community_id: UUID) -> tuple[int, Any]:
    response = client.get(f"/communities/{community_id}/rules", headers=headers)
    return response.status_code, response.json()


def patch(
    client: TestClient, headers: dict[str, str], community_id: UUID, body: object
) -> tuple[int, Any]:
    response = client.patch(f"/communities/{community_id}/rules", json=body, headers=headers)
    return response.status_code, response.json()


def changes(client: TestClient, headers: dict[str, str], community_id: UUID) -> list[Any]:
    response = client.get(f"/communities/{community_id}/rules/changes", headers=headers)
    assert response.status_code == 200
    answer: list[Any] = response.json()
    return answer


def test_a_new_community_has_every_default(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    assert get_rules(client, admin, a) == (200, DEFAULTS)
    assert changes(client, admin, a) == []


def test_a_change_is_stored_reported_and_audited(
    client: TestClient, admin: dict[str, str], admin_id: AccountId, clock: ManualClock
) -> None:
    a = community(client, admin, "900123456-8")
    status, answer = patch(
        client, admin, a, {"max_proxies_per_person": 3, "lottery_frequency": "quarterly"}
    )
    expected = {**DEFAULTS, "max_proxies_per_person": 3, "lottery_frequency": "quarterly"}
    assert status == 200
    assert answer == {
        "rules": expected,
        "changed": ["max_proxies_per_person", "lottery_frequency"],
    }
    assert get_rules(client, admin, a) == (200, expected)
    audit = changes(client, admin, a)
    assert [(c["rule"], c["previous_value"], c["new_value"]) for c in audit] == [
        ("lottery_frequency", "yearly", "quarterly"),
        ("max_proxies_per_person", "2", "3"),
    ]
    assert {c["changed_by"] for c in audit} == {str(admin_id)}
    assert {c["changed_at"] for c in audit} == {clock.now().isoformat().replace("+00:00", "Z")}


def test_later_changes_audit_the_value_in_force_newest_first(
    client: TestClient, admin: dict[str, str], clock: ManualClock
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, {"min_notice_days": 30})[0] == 200
    clock.advance(timedelta(minutes=5))
    status, answer = patch(client, admin, a, {"min_notice_days": 20, "temporary_pass_days": 1})
    assert status == 200 and answer["changed"] == ["min_notice_days"]
    audit = changes(client, admin, a)
    assert [(c["previous_value"], c["new_value"]) for c in audit] == [("30", "20"), ("15", "30")]


def stored_row(session_factory: sessionmaker[Session], community_id: UUID) -> bool:
    with session_factory() as session:
        set_community_context(session, community_id)
        count = select(func.count()).select_from(CommunityRulesRow)
        return session.scalar(count) == 1


def test_sending_the_current_values_changes_nothing(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, {"min_notice_days": 15}) == (
        200,
        {"rules": DEFAULTS, "changed": []},
    )
    assert changes(client, admin, a) == []
    # A no-op never stores the row: the community keeps following the defaults.
    assert not stored_row(session_factory, a)
    assert patch(client, admin, a, {"min_notice_days": 16})[0] == 200
    assert stored_row(session_factory, a)


def test_a_change_while_another_holds_the_rules_answers_409(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    with session_factory() as holder:
        set_community_context(holder, a)
        PostgresRulesRepository(holder).lock(CommunityId(a))
        with patch_lock_timeout(50):
            answer = patch(client, admin, a, {"min_notice_days": 20})
    assert answer == (409, {"detail": "Another change to this community's rules is in progress"})
    assert get_rules(client, admin, a) == (200, DEFAULTS)
    assert changes(client, admin, a) == []


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({}, "Send at least one rule"),
        ({"min_notice_days": 61}, "min_notice_days must be between 15 and 60"),
        ({"max_proxies_per_person": 6}, "max_proxies_per_person must be between 0 and 5"),
    ],
)
def test_domain_rejections_name_the_rule_and_its_range(
    client: TestClient, admin: dict[str, str], body: dict[str, object], detail: str
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, body) == (422, {"detail": detail})


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"min_notice_days": 14},
        {"min_notice_days": 61},
        {"max_proxies_per_person": 6},
        {"max_proxies_per_person": -1},
        {"max_people_per_tenant": 5},
        {"temporary_pass_days": 3},
        {"temporary_pass_days": 0},
        {"lottery_frequency": "monthly"},
        {"max_proxies_per_person": "3"},
        {"max_proxies_per_person": 3.0},
        {"max_proxies_per_person": True},
        {"tenant_may_enter_lottery": 1},
        {"tenant_may_enter_lottery": "true"},
        {"tenant_may_enter_lottery": None},
        {"unknown_rule": 1},
        {"max_proxies_per_person": 3, "max_people_per_tenant": 5},
    ],
)
def test_invalid_changes_answer_422_and_change_nothing(
    client: TestClient, admin: dict[str, str], body: dict[str, object]
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, body)[0] == 422
    assert get_rules(client, admin, a) == (200, DEFAULTS)
    assert changes(client, admin, a) == []


def test_another_community_is_never_touched(client: TestClient, admin: dict[str, str]) -> None:
    a = community(client, admin, "900123456-8")
    b = community(client, admin, "800197268-4")
    assert patch(client, admin, a, {"tenant_may_enter_lottery": True})[0] == 200
    assert get_rules(client, admin, b) == (200, DEFAULTS)
    assert changes(client, admin, b) == []


def test_an_unknown_community_answers_404(client: TestClient, admin: dict[str, str]) -> None:
    missing = uuid4()
    not_found = {"detail": "Community not found"}
    assert get_rules(client, admin, missing) == (404, not_found)
    assert patch(client, admin, missing, {"min_notice_days": 20}) == (404, not_found)
    response = client.get(f"/communities/{missing}/rules/changes", headers=admin)
    assert (response.status_code, response.json()) == (404, not_found)


def test_non_administrators_get_403_and_anonymous_401(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    admin: dict[str, str],
) -> None:
    a = community(client, admin, "900123456-8")
    open_account("bob@example.com")
    bob = auth_headers("bob@example.com")
    for headers, expected in ((bob, 403), ({}, 401)):
        assert get_rules(client, headers, a)[0] == expected
        assert patch(client, headers, a, {"min_notice_days": 20})[0] == expected
        response = client.get(f"/communities/{a}/rules/changes", headers=headers)
        assert response.status_code == expected
    assert get_rules(client, admin, a) == (200, DEFAULTS)


def test_other_modules_read_the_rules_in_force_through_the_api(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    with session_factory() as session:
        set_community_context(session, a)
        assert community_rules(session, CommunityId(a)).lottery_frequency is LotteryFrequency.YEARLY
    assert patch(client, admin, a, {"lottery_frequency": "semiannual"})[0] == 200
    with session_factory() as session:
        set_community_context(session, a)
        rules = community_rules(session, CommunityId(a))
    assert rules.lottery_frequency is LotteryFrequency.SEMIANNUAL

"""Configurable rules over HTTP: GET and PATCH .../rules, GET .../rules/changes (rule 16)."""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.postgres_repository import PostgresCommunityRepository
from mi_conjunto.communities.adapters.postgres_rules_repository import PostgresRulesRepository
from mi_conjunto.communities.adapters.tables import CommunityRulesRow
from mi_conjunto.communities.api import CommunityId, LotteryFrequency, community_rules
from mi_conjunto.identity.domain.account import AccountId
from mi_conjunto.shared.adapters.community_context import set_community_context
from mi_conjunto.shared.api import ManualClock

from .test_units_routes import community


@contextmanager
def patch_lock_timeout(ms: int) -> Generator[None]:
    """The route builds its repository with the module's default lock timeout; shorten it."""
    with pytest.MonkeyPatch.context() as monkey:
        monkey.setattr(PostgresRulesRepository.__init__, "__defaults__", (ms,))
        yield


@contextmanager
def patch_community_lock_timeout(ms: int) -> Generator[None]:
    """Same for the community row lock of loads, coefficient updates and tolerance changes."""
    with pytest.MonkeyPatch.context() as monkey:
        monkey.setattr(PostgresCommunityRepository.__init__, "__defaults__", (ms,))
        yield


DEFAULTS = {
    "unit_with_outstanding_items_may_vote": False,
    "max_proxies_per_person": 2,
    "min_notice_days": 15,
    "temporary_pass_days": 1,
    "tenant_may_enter_lottery": False,
    "max_people_per_tenant": 4,
    "max_tenants_per_unit": 2,
    "lottery_frequency": "yearly",
    "coefficient_tolerance": "0.050",
    "max_active_visitor_qr_per_unit": 10,
    "max_active_passes_per_unit": 3,
    "outstanding_items_deadline_days": 0,
    "assembly_entry_limit_minutes": 0,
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


def test_the_tolerance_is_a_string_stored_and_audited_with_three_decimals(
    client: TestClient, admin: dict[str, str], admin_id: AccountId
) -> None:
    a = community(client, admin, "900123456-8")
    status, answer = patch(client, admin, a, {"coefficient_tolerance": "0.1"})
    assert status == 200
    assert answer == {
        "rules": {**DEFAULTS, "coefficient_tolerance": "0.100"},
        "changed": ["coefficient_tolerance"],
    }
    assert get_rules(client, admin, a) == (200, {**DEFAULTS, "coefficient_tolerance": "0.100"})
    audit = changes(client, admin, a)
    assert [(c["rule"], c["previous_value"], c["new_value"]) for c in audit] == [
        ("coefficient_tolerance", "0.050", "0.100")
    ]
    assert {c["changed_by"] for c in audit} == {str(admin_id)}
    # The same value written differently is no change.
    assert patch(client, admin, a, {"coefficient_tolerance": "0.10"})[1]["changed"] == []
    assert len(changes(client, admin, a)) == 1


@pytest.mark.parametrize("value", ["0", "0.000", "1", "1.000", "0.001", "0.05"])
def test_the_edges_of_the_tolerance_range_are_accepted(
    client: TestClient, admin: dict[str, str], value: str
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, {"coefficient_tolerance": value})[0] == 200


def test_other_modules_read_the_tolerance_through_the_api(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, {"coefficient_tolerance": "0.5"})[0] == 200
    with session_factory() as session:
        set_community_context(session, a)
        rules = community_rules(session, CommunityId(a))
    assert rules.coefficient_tolerance == Decimal("0.5")


def test_lowering_the_tolerance_below_the_loaded_total_is_409_and_changes_nothing(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = community(client, admin, "900123456-8")
    loaded = client.post(
        f"/communities/{a}/units",
        content="tower,number,coefficient\nA,1,50\nA,2,50.04\n",
        headers={**admin, "Content-Type": "text/csv"},
    )
    assert loaded.status_code == 201  # 100.04, within the default 0.05
    status, answer = patch(client, admin, a, {"coefficient_tolerance": "0.03"})
    assert status == 409
    assert answer == {
        "detail": "The community's coefficients add up to 100.040000, above 100.030: "
        "correct the coefficients before lowering the tolerance"
    }
    assert get_rules(client, admin, a) == (200, DEFAULTS)
    assert changes(client, admin, a) == []
    # Down to exactly the total is fine, and so is any raise.
    assert patch(client, admin, a, {"coefficient_tolerance": "0.04"})[0] == 200
    assert patch(client, admin, a, {"coefficient_tolerance": "1"})[0] == 200


def test_a_tolerance_change_while_the_units_are_locked_answers_409(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    # With the rules row stored: the first insert of the row would wait on the community row
    # through its foreign key (a limit that predates the tolerance).
    assert patch(client, admin, a, {"min_notice_days": 16})[0] == 200
    with session_factory() as holder:
        set_community_context(holder, a)
        assert PostgresCommunityRepository(holder).lock(CommunityId(a))
        with patch_community_lock_timeout(50):
            status, answer = patch(client, admin, a, {"coefficient_tolerance": "0.5"})
        # Every audited change takes the community row first, so any rule waits for the load
        # too. It answers 409 once the wait ends, never a 500.
        with patch_community_lock_timeout(50):
            other_status, other_answer = patch(client, admin, a, {"min_notice_days": 20})
    assert status == 409
    assert "in progress" in answer["detail"]
    assert other_status == 409
    assert "in progress" in other_answer["detail"]
    rules = get_rules(client, admin, a)[1]
    assert rules["coefficient_tolerance"] == "0.050"
    assert rules["min_notice_days"] == 16  # nothing was changed or audited
    assert len(changes(client, admin, a)) == 1
    # Once the load ends, the same changes go through.
    assert patch(client, admin, a, {"coefficient_tolerance": "0.5"})[0] == 200
    assert patch(client, admin, a, {"min_notice_days": 20})[0] == 200


def test_the_database_rejects_a_tolerance_out_of_range(
    client: TestClient, admin: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    a = community(client, admin, "900123456-8")
    assert patch(client, admin, a, {"min_notice_days": 16})[0] == 200  # stores the row
    for bad in ("1.001", "-0.001"):
        with session_factory() as session, pytest.raises(IntegrityError):
            set_community_context(session, a)
            session.execute(update(CommunityRulesRow).values(coefficient_tolerance=Decimal(bad)))
            session.flush()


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
    # With the rules row stored, so the wait is for its `FOR UPDATE` and not, earlier, for the
    # community row that a first change's insert of the row holds (`KEY SHARE`).
    assert patch(client, admin, a, {"min_notice_days": 16})[0] == 200
    with session_factory() as holder:
        set_community_context(holder, a)
        PostgresRulesRepository(holder).lock(CommunityId(a))
        with patch_lock_timeout(50):
            answer = patch(client, admin, a, {"min_notice_days": 20})
    assert answer == (409, {"detail": "Another change to this community's rules is in progress"})
    assert get_rules(client, admin, a)[1]["min_notice_days"] == 16
    assert len(changes(client, admin, a)) == 1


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
        {"max_tenants_per_unit": 0},
        {"max_tenants_per_unit": 7},
        {"temporary_pass_days": 3},
        {"temporary_pass_days": 0},
        {"max_active_visitor_qr_per_unit": 0},
        {"max_active_visitor_qr_per_unit": 51},
        {"max_active_passes_per_unit": 0},
        {"max_active_passes_per_unit": 11},
        {"outstanding_items_deadline_days": -1},
        {"outstanding_items_deadline_days": 31},
        {"assembly_entry_limit_minutes": -1},
        {"assembly_entry_limit_minutes": 1441},
        {"lottery_frequency": "monthly"},
        {"max_proxies_per_person": "3"},
        {"max_proxies_per_person": 3.0},
        {"max_proxies_per_person": True},
        {"tenant_may_enter_lottery": 1},
        {"tenant_may_enter_lottery": "true"},
        {"tenant_may_enter_lottery": None},
        {"unknown_rule": 1},
        {"max_proxies_per_person": 3, "max_people_per_tenant": 5},
        {"coefficient_tolerance": 0.05},
        {"coefficient_tolerance": 1},
        {"coefficient_tolerance": None},
        {"coefficient_tolerance": "1.001"},
        {"coefficient_tolerance": "2"},
        {"coefficient_tolerance": "-0.1"},
        {"coefficient_tolerance": "0,05"},
        {"coefficient_tolerance": "0.0501"},
        {"coefficient_tolerance": "abc"},
        {"coefficient_tolerance": "NaN"},
        {"coefficient_tolerance": "1e-1"},
        # Arabic-Indic digits: ASCII only, like every coefficient in the API
        {"coefficient_tolerance": f"{chr(0x660)}.{chr(0x661)}"},
        {"coefficient_tolerance": ""},
        {"coefficient_tolerance": "0" * 21},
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


def test_accounts_outside_the_community_get_404_and_anonymous_401(
    client: TestClient,
    open_account: Callable[..., AccountId],
    auth_headers: Callable[..., dict[str, str]],
    admin: dict[str, str],
) -> None:
    a = community(client, admin, "900123456-8")
    open_account("bob@example.com")
    bob = auth_headers("bob@example.com")
    for headers, expected in ((bob, 404), ({}, 401)):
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

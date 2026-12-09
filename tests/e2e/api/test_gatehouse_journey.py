"""Phase G: the gatehouse (M10) driven over real HTTP, with PostgreSQL and DynamoDB checked after
each journey. Integration tests prove each rule in-process; these prove the whole pipeline (the
request, the pending log, the job queue through `/internal/jobs/run`, DynamoDB) and the `(C)`
rules with requests that really arrive together over the network.

Every test shares one client IP, and issuing is limited to 60 codes and 60 passes an hour per
address: keep the number of codes each test issues small.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from httpx2 import Client, Response
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import (
    Community,
    Platform,
    Resident,
    bogota_day,
    expect,
    fire_together,
    register_guard,
    run_jobs,
    statuses,
)

Builder = Callable[..., Community]


def _gate(api: Client, built: Community, name: str = "Principal") -> UUID:
    created = expect(
        api.post(f"{built.base}/gates", headers=built.admin.headers, json={"name": name}), 201
    )
    return UUID(created.json()["id"])


def _issue_qr(api: Client, built: Community, unit: UUID, owner: Resident) -> dict[str, Any]:
    issued = expect(
        api.post(
            f"{built.base}/units/{unit}/visitor-qrs",
            headers=owner.headers,
            json={"visitor_name": "Visitante E2E", "valid_on": bogota_day()},
        ),
        201,
    )
    body: dict[str, Any] = issued.json()
    return body


def _scalar(server: Server, sql: str, **params: object) -> Any:
    with server.owner_engine.connect() as connection:
        return connection.execute(text(sql), params).scalar_one()


def _emails(server: Server, built: Community) -> int:
    count: int = _scalar(
        server,
        "SELECT count(*) FROM shared.job WHERE community_id = :c "
        "AND kind = 'notifications.send_email'",
        c=str(built.id),
    )
    return count


def _gate_log_items(server: Server, partition: str) -> list[dict[str, Any]]:
    found = server.dynamodb.query(
        TableName=server.gate_log_table,
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": partition}},
    )
    return list(found["Items"])


def test_a_visitor_qr_enters_once_and_its_log_reaches_dynamodb_through_the_queue(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=2, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    gate = _gate(api, built)
    qr = _issue_qr(api, built, unit, owner)

    entered = expect(
        api.post(
            f"{built.base}/gate/entries",
            headers=built.admin.headers,
            json={"gate_id": str(gate), "token": qr["token"], "document": "CC1020304050"},
        ),
        200,
    )
    again = api.post(
        f"{built.base}/gate/entries",
        headers=built.admin.headers,
        json={"gate_id": str(gate), "token": qr["token"]},
    )

    assert entered.json() == {"tower": "A", "number": "100", "visitor_name": "Visitante E2E"}
    assert again.status_code == 409
    assert again.json() == {"detail": {"reason": "used"}}
    # The pending log and its job were written with the entry, and only once.
    community_id = str(built.id)
    assert (
        _scalar(
            server,
            "SELECT count(*) FROM gatehouse.qr_entry WHERE community_id = :c",
            c=community_id,
        )
        == 1
    )
    assert (
        _scalar(
            server,
            "SELECT count(*) FROM gatehouse.gate_event "
            "WHERE community_id = :c AND delivered_at IS NULL",
            c=community_id,
        )
        == 1
    )

    run_jobs(api, server.job_runner_secret)

    # Delivered: Postgres drops its copy of the document's HMAC; DynamoDB holds the three keys.
    delivered = _scalar(
        server,
        "SELECT count(*) FROM gatehouse.gate_event WHERE community_id = :c "
        "AND delivered_at IS NOT NULL AND document_hmac IS NULL",
        c=community_id,
    )
    assert delivered == 1
    unit_items = _gate_log_items(server, f"COMMUNITY#{community_id}#UNIT#{unit}")
    gate_items = _gate_log_items(server, f"COMMUNITY#{community_id}#GATE#{gate}#{bogota_day()}")
    assert len(unit_items) == 1
    assert len(gate_items) == 1
    # The owner reads it, with opaque ids only: no name, no document.
    movements = expect(
        api.get(f"{built.base}/units/{unit}/movements", headers=owner.headers), 200
    ).json()
    assert [(m["kind"], m["via"]) for m in movements] == [("entry", "qr")]
    assert "Visitante" not in str(movements)
    assert "1020304050" not in str(movements)
    by_document = expect(
        api.post(
            f"{built.base}/gate/movements/by-document",
            headers=built.admin.headers,
            json={"document": "CC1020304050"},
        ),
        200,
    ).json()
    assert len(by_document) == 1


def test_one_qr_scanned_at_two_gates_at_the_same_instant_lets_one_person_in(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    gates = [_gate(api, built, "Norte"), _gate(api, built, "Sur")]
    token = _issue_qr(api, built, unit, owner)["token"]

    def scan_at(gate: UUID) -> Callable[[Client], Response]:
        return lambda client: client.post(
            f"{built.base}/gate/entries",
            headers=built.admin.headers,
            json={"gate_id": str(gate), "token": token},
        )

    answers = fire_together(server.base_url, [scan_at(gates[0]), scan_at(gates[1])] * 3)

    assert statuses(answers) == [200, 409, 409, 409, 409, 409]
    assert (
        _scalar(
            server,
            "SELECT count(*) FROM gatehouse.qr_entry WHERE community_id = :c",
            c=str(built.id),
        )
        == 1
    )
    assert (
        _scalar(
            server,
            "SELECT count(*) FROM gatehouse.gate_event WHERE community_id = :c",
            c=str(built.id),
        )
        == 1
    )


def test_simultaneous_issues_never_pass_the_units_cap_of_visitor_codes(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    expect(
        api.patch(
            f"{built.base}/rules",
            headers=built.admin.headers,
            json={"max_active_visitor_qr_per_unit": 2},
        ),
        200,
    )

    def issue(client: Client) -> Response:
        return client.post(
            f"{built.base}/units/{unit}/visitor-qrs",
            headers=owner.headers,
            json={"visitor_name": "Visitante E2E", "valid_on": bogota_day()},
        )

    answers = fire_together(server.base_url, [issue] * 6)

    assert statuses(answers) == [201, 201, 409, 409, 409, 409]
    assert (
        _scalar(
            server,
            "SELECT count(*) FROM gatehouse.visit_qr WHERE community_id = :c AND status = 'active'",
            c=str(built.id),
        )
        == 2
    )


def test_a_temporary_pass_admits_many_entries_until_voided_and_the_visitor_can_always_leave(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    gate = str(_gate(api, built))
    issued = expect(
        api.post(
            f"{built.base}/units/{unit}/passes",
            headers=owner.headers,
            json={"visitor_name": "Pase E2E", "first_day": bogota_day()},
        ),
        201,
    ).json()
    entry = {"gate_id": gate, "token": issued["token"]}

    first = api.post(f"{built.base}/gate/entries", headers=built.admin.headers, json=entry)
    second = api.post(f"{built.base}/gate/entries", headers=built.admin.headers, json=entry)
    expect(
        api.post(f"{built.base}/units/{unit}/passes/{issued['id']}/void", headers=owner.headers),
        200,
    )
    after_void = api.post(f"{built.base}/gate/entries", headers=built.admin.headers, json=entry)
    leaving = api.post(f"{built.base}/gate/exits", headers=built.admin.headers, json=entry)

    assert (first.status_code, second.status_code) == (200, 200)
    assert after_void.status_code == 409
    assert after_void.json() == {"detail": {"reason": "void"}}
    assert leaving.status_code == 200


def test_a_package_queues_its_notice_and_two_simultaneous_deliveries_have_one_winner(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    gate = str(_gate(api, built))
    emails_before = _emails(server, built)
    package = expect(
        api.post(
            f"{built.base}/gate/packages",
            headers=built.admin.headers,
            json={"gate_id": gate, "unit_id": str(unit), "description": "Caja mediana"},
        ),
        201,
    ).json()
    # The notice is a job in the same transaction, never sent inside the request.
    queued = _emails(server, built) - emails_before

    def deliver(client: Client) -> Response:
        return client.post(
            f"{built.base}/gate/packages/{package['id']}/deliver",
            headers=built.admin.headers,
            json={"person_id": str(owner.person_id)},
        )

    answers = fire_together(server.base_url, [deliver] * 4)

    assert queued == 1  # one notice for the unit's single owner
    assert statuses(answers) == [200, 409, 409, 409]
    kinds = _scalar(
        server,
        "SELECT array_agg(kind ORDER BY occurred_at) FROM gatehouse.gate_event "
        "WHERE community_id = :c",
        c=str(built.id),
    )
    assert kinds == ["package", "handover"]
    seen_by_owner = expect(
        api.get(f"{built.base}/units/{unit}/packages", headers=owner.headers), 200
    ).json()
    assert [p["delivered_to"] for p in seen_by_owner] == [str(owner.person_id)]


def test_a_code_or_unit_of_another_community_answers_404_like_one_that_does_not_exist(
    api: Client, community: Builder
) -> None:
    a, b = community(units=1, owners=1), community(units=1, owners=0)
    gate_b = str(_gate(api, b))
    token_a = _issue_qr(api, a, a.units[0], a.owners[a.units[0]])["token"]

    foreign_token = api.post(
        f"{b.base}/gate/entries",
        headers=b.admin.headers,
        json={"gate_id": gate_b, "token": token_a},
    )
    foreign_unit = api.get(f"{b.base}/units/{a.units[0]}/movements", headers=b.admin.headers)
    missing_unit = api.get(
        f"{b.base}/units/00000000-0000-4000-8000-000000000000/movements", headers=b.admin.headers
    )
    other_community = api.get(f"{a.base}/gates", headers=b.admin.headers)

    assert foreign_token.status_code == 404
    assert foreign_unit.status_code == missing_unit.status_code
    assert foreign_unit.json() == missing_unit.json()
    assert other_community.status_code == 404


def test_erasing_a_visitor_found_through_the_api_clears_them_and_leaves_the_log_untouched(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    gate = str(_gate(api, built))
    entered_qr = _issue_qr(api, built, unit, owner)
    expect(
        api.post(
            f"{built.base}/gate/entries",
            headers=built.admin.headers,
            json={"gate_id": gate, "token": entered_qr["token"], "document": "CC555666777"},
        ),
        200,
    )
    run_jobs(api, server.job_runner_secret)
    # F2 (fixed 2026-12-09): the administration finds the visitor's id in the unit's list.
    listed = expect(
        api.get(f"{built.base}/units/{unit}/visitor-qrs", headers=built.admin.headers), 200
    ).json()
    visitor = next(qr["visitor_id"] for qr in listed if qr["id"] == entered_qr["id"])
    assert visitor == _scalar(
        server, "SELECT visitor_id::text FROM gatehouse.visit_qr WHERE id = :q", q=entered_qr["id"]
    )
    log_before = _gate_log_items(server, f"COMMUNITY#{built.id}#UNIT#{unit}")

    erased = expect(
        api.post(f"{built.base}/visitors/{visitor}/erase", headers=built.admin.headers), 200
    )
    repeated = expect(
        api.post(f"{built.base}/visitors/{visitor}/erase", headers=built.admin.headers), 200
    )
    by_owner = api.post(f"{built.base}/visitors/{visitor}/erase", headers=owner.headers)

    assert repeated.json()["erased_at"] == erased.json()["erased_at"]
    assert by_owner.status_code == 403  # a member without units.manage
    left = _scalar(
        server,
        "SELECT (name IS NULL AND document IS NULL AND document_hmac IS NULL "
        "AND erased_at IS NOT NULL) FROM gatehouse.visitor WHERE id = :v",
        v=visitor,
    )
    assert left is True
    assert _gate_log_items(server, f"COMMUNITY#{built.id}#UNIT#{unit}") == log_before
    printed = server.log_path.read_text(encoding="utf-8")
    assert "/erase" in printed  # the server's lines did reach the file: the check means something
    assert "555666777" not in printed


def test_a_guard_registered_as_staff_runs_the_gate_and_loses_it_the_moment_the_role_ends(
    api: Client, server: Server, platform: Platform, community: Builder
) -> None:
    built = community(units=1, owners=1)
    unit, owner = built.units[0], built.owners[built.units[0]]
    guard = register_guard(api, server.invitation_secret, platform, built)
    gate = expect(
        api.post(f"{built.base}/gates", headers=guard.headers, json={"name": "Garita"}), 201
    ).json()["id"]
    qr = _issue_qr(api, built, unit, owner)

    entered = api.post(
        f"{built.base}/gate/entries",
        headers=guard.headers,
        json={"gate_id": gate, "token": qr["token"]},
    )
    # Staff, not a resident: no unit capability and no other staff permission.
    issues = api.post(
        f"{built.base}/units/{unit}/visitor-qrs",
        headers=guard.headers,
        json={"visitor_name": "Otro", "valid_on": bogota_day()},
    )
    configures = api.get(f"{built.base}/rules", headers=guard.headers)
    [assignment] = [
        a
        for a in expect(
            api.get(f"{built.base}/role-assignments", headers=built.admin.headers), 200
        ).json()
        if a["person_id"] == str(guard.person_id)
    ]
    expect(
        api.post(
            f"{built.base}/role-assignments/{assignment['id']}/end", headers=built.admin.headers
        ),
        200,
    )
    after_end = api.get(f"{built.base}/gates", headers=guard.headers)

    assert entered.status_code == 200
    assert issues.status_code == 403
    assert configures.status_code == 403
    assert after_end.status_code == 404  # same token, no longer a member (rule 6)

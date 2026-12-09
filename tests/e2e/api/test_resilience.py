"""Resilience (R1-R4): the system keeps its promises when a dependency fails, a connection dies,
the process restarts or two job runners overlap. Faults are injected from outside the API
(another server with a broken setting, `pg_terminate_backend` with the owner role); nothing is
written to the data with the owner role.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any
from uuid import uuid4

from httpx2 import Client, Response
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import (
    Community,
    bogota_day,
    expect,
    fire_together,
    login,
    run_jobs,
    session_headers,
)

Builder = Callable[..., Community]
Starter = Callable[..., AbstractContextManager[Server]]


def _rows(server: Server, sql: str, **params: object) -> list[Any]:
    with server.owner_engine.connect() as connection:
        return list(connection.execute(text(sql), params).all())


def _pass_token(api: Client, built: Community) -> tuple[str, str]:
    unit = built.units[0]
    gate = expect(
        api.post(f"{built.base}/gates", headers=built.admin.headers, json={"name": "Principal"}),
        201,
    ).json()["id"]
    issued = expect(
        api.post(
            f"{built.base}/units/{unit}/passes",
            headers=built.owners[unit].headers,
            json={"visitor_name": "Pase E2E", "first_day": bogota_day()},
        ),
        201,
    ).json()
    return str(gate), str(issued["token"])


def test_r1_an_entry_is_accepted_while_dynamodb_fails_and_its_job_waits_to_retry(
    community: Builder, start_server: Starter
) -> None:
    built = community(units=1, owners=1)
    # A server whose gate log table does not exist: every write to DynamoDB fails.
    with (
        start_server(GATE_LOG_TABLE=f"e2e_missing_{uuid4().hex[:8]}") as broken,
        Client(base_url=broken.base_url, timeout=30) as api,
    ):
        gate, token = _pass_token(api, built)
        entered = api.post(
            f"{built.base}/gate/entries",
            headers=built.admin.headers,
            json={"gate_id": gate, "token": token},
        )
        report = run_jobs(api, broken.job_runner_secret)

    assert entered.status_code == 200  # the door never waits for the log store
    assert report["failed"] >= 1
    jobs = _rows(
        broken,
        "SELECT status, attempts, run_after > now() FROM shared.job "
        "WHERE community_id = :c AND kind = 'gatehouse.ship_gate_event'",
        c=str(built.id),
    )
    # Kept for a later attempt, not lost and not marked failed for good.
    assert jobs == [("pending", 1, True)]
    pending = _rows(
        broken,
        "SELECT count(*) FROM gatehouse.gate_event WHERE community_id = :c "
        "AND delivered_at IS NULL",
        c=str(built.id),
    )
    assert pending == [(1,)]


def test_r2_the_api_recovers_when_postgres_kills_every_pooled_connection(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=2, owners=0)
    for _ in range(5):  # warm the pool with several connections
        expect(api.get(f"{built.base}/units", headers=built.admin.headers), 200)

    killed = _rows(
        server,
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = :d AND pid <> pg_backend_pid() AND usename <> current_user",
        d=server.database,
    )
    after = [api.get(f"{built.base}/units", headers=built.admin.headers) for _ in range(10)]

    assert killed, "no pooled connection was found to kill"
    assert [r.status_code for r in after] == [200] * 10


def test_r3_sessions_survive_a_restart_of_the_api(
    platform_email: str, start_server: Starter
) -> None:
    with start_server() as first, Client(base_url=first.base_url, timeout=30) as api:
        logged = expect(login(api, platform_email), 200)
        access = logged.json()["access_token"]
        refresh = logged.cookies.get("mc_refresh")
        origin = first.web_origin
    assert refresh, "the login set no refresh cookie"

    with start_server() as second, Client(base_url=second.base_url, timeout=30) as api:
        me = api.get("/identity/me", headers={"Authorization": f"Bearer {access}"})
        renewed = api.post(
            "/identity/refresh",
            headers={
                "Cookie": f"mc_refresh={refresh}",
                "Origin": origin,
                "X-Requested-With": "mi-conjunto",
            },
        )

    assert me.status_code == 200
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["access_token"]


def test_r4_overlapping_job_runners_ship_each_gate_event_exactly_once(
    api: Client, server: Server, community: Builder
) -> None:
    built = community(units=1, owners=1)
    gate, token = _pass_token(api, built)
    for _ in range(5):
        expect(
            api.post(
                f"{built.base}/gate/entries",
                headers=built.admin.headers,
                json={"gate_id": gate, "token": token},
            ),
            200,
        )

    def run(client: Client) -> Response:
        return client.post(
            "/internal/jobs/run", headers={"Authorization": f"Bearer {server.job_runner_secret}"}
        )

    answers = fire_together(server.base_url, [run] * 4)

    # `processed` counts every due job (seed emails, clean-ups too), so the check is per event.
    assert [a.status_code for a in answers] == [200] * 4
    jobs = _rows(
        server,
        "SELECT status, attempts FROM shared.job WHERE community_id = :c "
        "AND kind = 'gatehouse.ship_gate_event'",
        c=str(built.id),
    )
    assert sorted(jobs) == [("done", 1)] * 5
    items = server.dynamodb.query(
        TableName=server.gate_log_table,
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": f"COMMUNITY#{built.id}#UNIT#{built.units[0]}"}},
    )["Items"]
    assert len(items) == 5
    # The owner still reads exactly what happened.
    owner = built.owners[built.units[0]]
    movements = api.get(
        f"{built.base}/units/{built.units[0]}/movements",
        headers=session_headers(api, owner.email),
    ).json()
    assert len(movements) == 5

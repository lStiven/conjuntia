"""Streaming of the units body through a direct ASGI call: several `http.request` messages."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, MutableMapping
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.communities.adapters.csv_body import MAX_LINE_LENGTH
from mi_conjunto.communities.adapters.tables import CommunityRow
from mi_conjunto.identity.domain.account import AccountId

Message = MutableMapping[str, Any]
HEADER = b"tower,number,coefficient\n"


@pytest.fixture
def admin(
    open_account: Callable[..., AccountId], auth_headers: Callable[..., dict[str, str]]
) -> dict[str, str]:
    open_account(administrator=True)
    return auth_headers()


def new_community(client: TestClient, admin: dict[str, str]) -> UUID:
    body = {"name": "Torres", "nit": "900123456-8", "city": "Bogotá", "address": "Calle 1"}
    response = client.post("/communities", json=body, headers=admin)
    assert response.status_code == 201
    return UUID(response.json()["id"])


def asgi_load(
    client: TestClient,
    admin: dict[str, str],
    community_id: UUID,
    chunks: list[bytes],
    *,
    disconnect: bool = False,
    stall: tuple[threading.Event, threading.Event] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Send `chunks` as separate request messages; optionally the client then vanishes.

    `stall = (reached, release)`: after the chunks, `reached` is set and the body waits
    for `release` before ending, like a stalled upload.
    """
    path = f"/communities/{community_id}/units"
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"content-type", b"text/csv"),
            *((k.lower().encode(), v.encode()) for k, v in admin.items()),
        ],
        "client": ("testclient", 5000),
        "server": ("testserver", 80),
    }
    pending: list[Message] = [
        {"type": "http.request", "body": chunk, "more_body": True} for chunk in chunks
    ]
    if not disconnect:
        pending.append({"type": "http.request", "body": b"", "more_body": False})
    sent: list[Message] = []
    stall_after: list[Message] = []

    async def receive() -> Message:
        if pending:
            message = pending.pop(0)
            if not pending and stall is not None:
                message["more_body"] = True
                pending.append({"type": "http.request", "body": b"", "more_body": False})
                stall_after.append(message)
            return message
        if stall_after:
            stall_after.clear()
            stall[0].set()  # type: ignore[index]
            await asyncio.get_running_loop().run_in_executor(None, stall[1].wait)  # type: ignore[index]
            return pending.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    asyncio.run(client.app(scope, receive, send))  # type: ignore[arg-type]  # ASGI callable
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, json.loads(body)


def units(client: TestClient, admin: dict[str, str], community_id: UUID) -> list[Any]:
    result: list[Any] = client.get(f"/communities/{community_id}/units", headers=admin).json()
    return result


def test_a_load_split_across_many_chunks_succeeds(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = new_community(client, admin)
    data = HEADER + "Á,1,50\r\nB,2,50\n".encode()
    chunks = [data[i : i + 4] for i in range(0, len(data), 4)]
    status, body = asgi_load(client, admin, a, chunks)
    assert (status, body) == (201, {"units_created": 2})
    assert sorted(u["tower"] for u in units(client, admin, a)) == ["B", "Á"]


def test_invalid_utf8_in_a_later_chunk_leaves_no_unit(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = new_community(client, admin)
    status, body = asgi_load(client, admin, a, [HEADER + b"A,1,50\n", b"B,2,\xff\xfe\n"])
    assert status == 422
    assert body["detail"]["message"] == "The file is not valid UTF-8"
    assert units(client, admin, a) == []


def test_a_very_long_line_after_valid_rows_leaves_no_unit(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = new_community(client, admin)
    chunks = [HEADER + b"A,1,50\n", b"B" * (MAX_LINE_LENGTH + 1), b"B,2,50\n"]
    status, _ = asgi_load(client, admin, a, chunks)
    assert status == 422
    assert units(client, admin, a) == []


def test_a_disconnect_mid_body_creates_nothing_and_releases_the_lock(
    client: TestClient, admin: dict[str, str]
) -> None:
    a = new_community(client, admin)
    status, _ = asgi_load(client, admin, a, [HEADER + b"A,1,50\n"], disconnect=True)
    assert status == 400
    assert units(client, admin, a) == []
    # Would hang on the community row lock if the aborted transaction were still open.
    status, body = asgi_load(client, admin, a, [HEADER + b"A,1,100\n"])
    assert (status, body) == (201, {"units_created": 1})


def test_a_stalled_upload_holds_no_lock_and_no_connection(
    client: TestClient,
    admin: dict[str, str],
    session_factory: sessionmaker[Session],
) -> None:
    a = new_community(client, admin)
    reached, release = threading.Event(), threading.Event()
    result: list[tuple[int, dict[str, Any]]] = []
    slow = threading.Thread(
        target=lambda: result.append(
            asgi_load(client, admin, a, [HEADER + b"A,1,100\n"], stall=(reached, release))
        )
    )
    slow.start()
    try:
        assert reached.wait(10), "the upload never reached the stall"
        assert session_factory.kw["bind"].pool.checkedout() == 0
        with session_factory() as session:  # would fail at once if the row were locked
            session.execute(
                select(CommunityRow.id).where(CommunityRow.id == a).with_for_update(nowait=True)
            )
        # Another load of the same community is not blocked by the stalled one.
        status, body = asgi_load(client, admin, a, [HEADER + b"B,1,100\n"])
        assert (status, body) == (201, {"units_created": 1})
        assert len(units(client, admin, a)) == 1
    finally:
        release.set()
        slow.join(10)
    assert result[0][0] == 409  # the stalled one finds the community already loaded
    assert [u["tower"] for u in units(client, admin, a)] == ["B"]

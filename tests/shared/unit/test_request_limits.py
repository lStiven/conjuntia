"""Request size and time limits: a pure ASGI middleware, before FastAPI reads any body."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import pytest

from mi_conjunto.shared.adapters.request_limits import RequestLimits

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]

pytestmark = pytest.mark.anyio

LIMIT = 10


async def echo_length(scope: Scope, receive: Callable[[], Awaitable[Message]], send: Any) -> None:
    """Reads the whole body and answers its size."""
    size = 0
    while True:
        message = await receive()
        size += len(message.get("body", b""))
        if not message.get("more_body", False):
            break
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": str(size).encode()})


def scope(method: str = "POST", path: str = "/x", length: int | None = None) -> Scope:
    headers = [] if length is None else [(b"content-length", str(length).encode())]
    return {"type": "http", "method": method, "path": path, "headers": headers}


async def call(
    chunks: list[bytes],
    *,
    length: int | None = None,
    timeout: float = 5,
    delay: float = 0,
    path: str = "/x",
) -> tuple[int, bytes, bool]:
    """Returns (status, body, app_was_reached)."""
    app = RequestLimits(
        echo_length, limit_for=lambda method, p: 4 if p == "/small" else LIMIT, read_timeout=timeout
    )
    pending = list(chunks)
    sent: list[Message] = []

    async def receive() -> Message:
        if delay:
            await asyncio.sleep(delay)
        if not pending:
            await asyncio.sleep(3600)  # the client went quiet
        body = pending.pop(0)
        return {"type": "http.request", "body": body, "more_body": bool(pending)}

    async def send(message: Message) -> None:
        sent.append(message)

    await app(scope(path=path, length=length), receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], body, start["status"] == 200


async def test_a_body_within_the_limit_passes_untouched() -> None:
    assert await call([b"12345", b"12345"], length=10) == (200, b"10", True)


async def test_a_declared_length_over_the_limit_is_refused_without_reading() -> None:
    status, body, reached = await call([b"x"], length=LIMIT + 1)
    assert (status, reached) == (413, False)
    assert b"too large" in body


async def test_a_streamed_body_over_the_limit_is_refused_as_it_grows() -> None:
    status, _, reached = await call([b"123456", b"123456"])  # no content-length
    assert (status, reached) == (413, False)


async def test_a_lying_content_length_cannot_slip_a_big_body() -> None:
    assert (await call([b"123456", b"123456"], length=3))[0] == 413


async def test_the_limit_depends_on_the_route() -> None:
    assert (await call([b"12345"], path="/small"))[0] == 413
    assert (await call([b"12345"], path="/big"))[0] == 200


async def test_a_body_that_takes_too_long_answers_408() -> None:
    status, _, _ = await call([b"1", b"2"], timeout=0.05, delay=0.04)
    assert status == 408


async def test_other_scopes_and_bodiless_requests_pass() -> None:
    assert await call([b""], length=0) == (200, b"0", True)
    seen: list[str] = []

    async def inner(s: Scope, r: Any, w: Any) -> None:
        seen.append(s["type"])

    async def unused_receive() -> Message:
        raise AssertionError("a lifespan scope is not read")

    async def unused_send(message: Message) -> None:
        raise AssertionError("a lifespan scope is not answered")

    await RequestLimits(inner, limit_for=lambda m, p: 1, read_timeout=1)(
        {"type": "lifespan"}, unused_receive, unused_send
    )
    assert seen == ["lifespan"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"

"""Request size and time limits (M8.4), as a pure ASGI middleware.

FastAPI reads a JSON body whole before anything checks who sent it, and a CSV upload streams in
for as long as the client likes. This sits in front of both: it refuses a request whose declared
`Content-Length` is over the limit before reading a byte, counts what really arrives (a client may
lie or send chunked), and gives a body a fixed time to arrive. Independent of the host: it does
not rely on a reverse proxy being configured. Answers: 413 over the size, 408 too slow.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import anyio
from fastapi import HTTPException

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type App = Callable[[Scope, Receive, Send], Awaitable[None]]

_METHODS_WITH_BODY = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class _Refused(HTTPException):
    """An `HTTPException` on purpose: FastAPI re-raises it while reading a body (any other
    exception becomes a 400) and runs the teardown of the route's dependencies (the session,
    the community context) before Starlette answers it."""


class RequestLimits:
    def __init__(
        self, app: App, *, limit_for: Callable[[str, str], int], read_timeout: float
    ) -> None:
        """`limit_for(method, path)`: the most bytes that route's body may have."""
        self._app = app
        self._limit_for = limit_for
        self._timeout = read_timeout

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in _METHODS_WITH_BODY:
            await self._app(scope, receive, send)
            return
        limit = self._limit_for(scope["method"], scope["path"])
        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            declared = _declared_length(scope)
            if declared is not None and declared > limit:
                raise _Refused(413, "Request body too large")
            await self._app(scope, self._limited(receive, limit), tracked_send)
        except _Refused as refused:
            if started:  # the answer is already on its way; nothing honest is left to say
                raise
            await _answer(send, refused)

    def _limited(self, receive: Receive, limit: int) -> Receive:
        deadline = time.monotonic() + self._timeout
        received = 0
        complete = False

        async def limited() -> Message:
            nonlocal received, complete
            if complete:  # the body is in; what follows is the client's disconnect
                return await receive()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _Refused(408, "The request body took too long to arrive")
            message: Message | None = None
            with anyio.move_on_after(remaining) as scope:
                message = await receive()
            if message is None or scope.cancelled_caught:
                raise _Refused(408, "The request body took too long to arrive")
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _Refused(413, "Request body too large")
                complete = not message.get("more_body", False)
            return message

        return limited


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope["headers"]:
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None  # the server's own parser rejects it
    return None


async def _answer(send: Send, refused: _Refused) -> None:
    body = json.dumps({"detail": refused.detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": refused.status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})

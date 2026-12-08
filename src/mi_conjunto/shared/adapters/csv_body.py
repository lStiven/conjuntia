"""Reading a CSV request body: the content type, the chunks and the lines (approved 2026-11-22).

Shared by every endpoint that takes a `text/csv` body (units, outstanding items), so the rules
for the charset, the BOM and the longest line are written once. The route is a sync `def`, so
the chunks are pulled from the worker thread.
"""

from __future__ import annotations

import codecs
from collections.abc import AsyncIterator, Callable, Iterable, Iterator
from typing import Final

from anyio import from_thread
from fastapi import HTTPException, Request, status

# A technical guard against a body with no line breaks, which would grow the buffer
# without bound. It is not a business limit: a real row is a few dozen characters.
MAX_LINE_LENGTH: Final = 1_000


async def _next_chunk(chunks: AsyncIterator[bytes]) -> bytes | None:
    return await anext(chunks, None)


def body_chunks(request: Request) -> Iterator[bytes]:
    """The request body chunk by chunk, from this worker thread (the route is a sync `def`)."""
    chunks = request.stream().__aiter__()
    while (chunk := from_thread.run(_next_chunk, chunks)) is not None:
        yield chunk


def require_csv(request: Request) -> None:
    """`text/csv`, with no charset or `charset=utf-8`: a body announced in another charset
    (Excel on Windows exports windows-1252) is rejected before it is read, instead of failing
    later as invalid UTF-8 or loading a pure-ASCII file by luck."""
    media_type, *parameters = request.headers.get("content-type", "").split(";")
    charsets = [
        value.strip().strip('"').lower()
        for name, _, value in (parameter.partition("=") for parameter in parameters)
        if name.strip().lower() == "charset"
    ]
    if media_type.strip().lower() != "text/csv" or any(c != "utf-8" for c in charsets):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Send text/csv in UTF-8")


def decode_lines(chunks: Iterable[bytes], reject: Callable[[str], Exception]) -> Iterator[str]:
    """UTF-8 (a leading BOM is ignored); lines come without their `\\n` or `\\r\\n`. A body that
    cannot be read raises `reject(message)`, the caller's own error."""
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    pending = ""
    try:
        for chunk in chunks:
            pending += decoder.decode(chunk)
            *complete, pending = pending.split("\n")
            for line in complete:
                yield _checked(line, reject)
            if len(pending) > MAX_LINE_LENGTH:
                raise _too_long(reject)
        pending += decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise reject("The file is not valid UTF-8") from None
    if pending:
        yield _checked(pending, reject)


def _checked(line: str, reject: Callable[[str], Exception]) -> str:
    if "\x00" in line:  # PostgreSQL text cannot hold it: refuse it here, not as a 500 later
        raise reject("The file contains a NUL character")
    line = line.removesuffix("\r")
    if len(line) > MAX_LINE_LENGTH:
        raise _too_long(reject)
    return line


def _too_long(reject: Callable[[str], Exception]) -> Exception:
    return reject(f"A line is longer than {MAX_LINE_LENGTH} characters")

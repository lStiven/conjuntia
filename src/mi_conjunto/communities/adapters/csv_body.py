"""Turns a request body, arriving as byte chunks, into text lines without buffering it whole."""

from __future__ import annotations

import codecs
from collections.abc import Iterable, Iterator
from typing import Final

from mi_conjunto.communities.application.load_units import InvalidUnitsLoad

# A technical guard against a body with no line breaks, which would grow the buffer
# without bound. It is not a business limit: a real row is a few dozen characters.
MAX_LINE_LENGTH: Final = 1_000


def decode_lines(chunks: Iterable[bytes]) -> Iterator[str]:
    """UTF-8 (a leading BOM is ignored); lines come without their `\\n` or `\\r\\n`."""
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    pending = ""
    try:
        for chunk in chunks:
            pending += decoder.decode(chunk)
            *complete, pending = pending.split("\n")
            for line in complete:
                yield _checked(line)
            if len(pending) > MAX_LINE_LENGTH:
                raise _too_long()
        pending += decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise InvalidUnitsLoad("The file is not valid UTF-8") from None
    if pending:
        yield _checked(pending)


def _checked(line: str) -> str:
    line = line.removesuffix("\r")
    if len(line) > MAX_LINE_LENGTH:
        raise _too_long()
    return line


def _too_long() -> InvalidUnitsLoad:
    return InvalidUnitsLoad(f"A line is longer than {MAX_LINE_LENGTH} characters")

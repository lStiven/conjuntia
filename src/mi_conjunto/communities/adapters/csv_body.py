"""Turns a request body, arriving as byte chunks, into text lines without buffering it whole.

The reading itself is shared (`shared.adapters.csv_body`); here it answers with this module's
own rejection."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from mi_conjunto.communities.application.load_units import InvalidUnitsLoad
from mi_conjunto.shared.api import MAX_LINE_LENGTH
from mi_conjunto.shared.api import decode_lines as _decode_lines

__all__ = ["MAX_LINE_LENGTH", "decode_lines"]


def decode_lines(chunks: Iterable[bytes]) -> Iterator[str]:
    return _decode_lines(chunks, InvalidUnitsLoad)

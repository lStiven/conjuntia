"""The Clock port: the only source of time for every module's domain."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """`now()` is always timezone-aware and in UTC."""

    def now(self) -> datetime: ...

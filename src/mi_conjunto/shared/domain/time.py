"""Calendar dates typed by people, turned into UTC instants (approved 2026-12-04).

Every validity is the half-open range `[from, until)`. A date a person types (a lease end)
means the whole of that day in Colombia, so its closing instant is the next local midnight.
Pure: `zoneinfo` only, never the system clock.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

# The residents are in Colombia (no daylight saving). One zone for every community until a
# community has its own (approved 2026-11-30, confirmed 2026-12-04). `tzdata` ships it.
LOCAL_ZONE: Final = ZoneInfo("America/Bogota")


def end_of_local_day(day: date) -> datetime:
    """The UTC instant at which `day` ends in `LOCAL_ZONE`: the next local midnight."""
    next_midnight = datetime.combine(day + timedelta(days=1), time.min, tzinfo=LOCAL_ZONE)
    return next_midnight.astimezone(UTC)

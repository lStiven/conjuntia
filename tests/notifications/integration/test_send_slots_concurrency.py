"""(C) A notice to 3,000 people without exceeding the email per-second limit.

The limit is held by `notifications.send_slot`: every send reserves its slot with one
`INSERT ... ON CONFLICT DO UPDATE ... RETURNING` as the application role. 3,000 reservations
from competing workers, each on its own connection, must get 3,000 distinct slots, one
interval apart, so no one-second window holds more than the limit. Checked against the
mechanism: reading the row and writing it back in two statements (without the upsert's row
lock) hands the same slot to two workers and this test fails.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

from sqlalchemy.orm import Session, sessionmaker

from mi_conjunto.notifications.adapters.postgres_send_slots import PostgresSendSlots
from mi_conjunto.notifications.domain.send_rate import SendRate
from mi_conjunto.shared.api import ManualClock

PEOPLE = 3_000
WORKERS = 8
LIMIT = SendRate(10)


def test_slots_follow_one_another_and_restart_after_a_quiet_spell(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    slots = PostgresSendSlots(session_factory)
    now = clock.now()
    assert slots.reserve("email", LIMIT, now) == now
    assert slots.reserve("email", LIMIT, now) == now + LIMIT.interval
    assert slots.reserve("other", LIMIT, now) == now  # each provider has its own limit
    later = now + timedelta(minutes=5)
    assert slots.reserve("email", LIMIT, later) == later  # no debt from the past


def test_a_notice_to_3000_people_never_exceeds_the_per_second_limit(
    session_factory: sessionmaker[Session], clock: ManualClock
) -> None:
    slots = PostgresSendSlots(session_factory)
    start = Barrier(WORKERS)
    now = clock.now()

    def worker(share: int) -> list[datetime]:
        start.wait()
        return [slots.reserve("email", LIMIT, now) for _ in range(share)]

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        taken = [
            slot for batch in pool.map(worker, [PEOPLE // WORKERS] * WORKERS) for slot in batch
        ]

    assert len(taken) == PEOPLE
    ordered = sorted(taken)
    assert len(set(ordered)) == PEOPLE  # nobody shares a slot
    assert ordered == [now + n * LIMIT.interval for n in range(PEOPLE)]  # none skipped either
    # Any `limit + 1` consecutive sends span at least a full second.
    per_second = LIMIT.per_second
    assert all(
        ordered[n + per_second] - ordered[n] >= timedelta(seconds=1)
        for n in range(PEOPLE - per_second)
    )

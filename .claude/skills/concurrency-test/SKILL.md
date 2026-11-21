---
name: concurrency-test
description: Use when writing or reviewing a test for a rule marked (C) in a Mi Conjunto module's "Tests (C)" section, such as one vote per unit, the proxy limit, the owner and household limits, one entry per QR, the lottery cutoff, overlapping reservations, simultaneous loads or two queue workers. Gives the pattern that proves the database constraint or lock holds under truly simultaneous requests, and the traps that make such a test pass without proving anything.
---

# Concurrency test for a (C) rule

A (C) test proves that the database mechanism holds when requests arrive at the same time, as they would from two instances. Fakes cannot prove a lock or a constraint, so these tests always run against real PostgreSQL, as the application role.

## Where and what

- `tests/<module>/integration/test_<rule>_concurrency.py`, one test per scenario in the module's "Tests (C)" section, with its names and numbers (3 voters, limit 2...).
- Working reference: `tests/communities/integration/test_units_load_concurrency.py`.
- Fixtures from `tests/conftest.py`: `session_factory` (sessions as the application role, tables truncated after the test) and `clock` (`ManualClock`).

## Pattern

```python
def test_two_simultaneous_loads_of_one_community(session_factory: sessionmaker[Session]) -> None:
    community_id = new_community(session_factory, "900123456-8")
    competitors = 2
    start = Barrier(competitors)

    def load(lines: list[str]) -> str:
        with session_factory() as session:  # own connection per competitor
            set_community_context(session, community_id)  # or RLS hides every row
            start.wait()  # release every competitor at once
            try:
                load_lines(session, community_id, lines)
            except UnitsAlreadyLoaded:  # the expected rejection, nothing else
                session.rollback()
                return "rejected"
            session.commit()
            return "created"

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = sorted(pool.map(load, loads))

    assert outcomes == ["created", "rejected"]  # 1. what each caller saw
    with session_factory() as session:  # 2. the final state, fresh session
        set_community_context(session, community_id)
        stored = ...
    assert stored in (expected_a, expected_b)
```

## Traps that make the test pass without proving anything

- **Shared session or connection.** It serialises the competitors. Each one needs its own session from `session_factory`.
- **No community context.** Under RLS a session without `set_community_context` sees and writes nothing, so "zero duplicates" passes for the wrong reason. Set it in every competitor and in the final read, and also assert that the expected rows exist.
- **Owner role.** `owner_engine` may be a superuser, and superusers ignore RLS even with `FORCE`. Competitors and the final read use `session_factory` (the application role), as the API does; the owner is only for setup DDL and `TRUNCATE`.
- **`FOR UPDATE` under RLS** locks only visible rows; lock a parent row that every competitor can see.
- **Catching everything.** Catch only the domain rejection you expect. A deadlock, a serialization error or a 500 must fail the test.
- **Sleeping instead of synchronising.** Use a `Barrier` (or an explicit order for edge cases); time comes from `ManualClock`, never `sleep`.
- **Checking only one side.** Always assert both the outcomes and the final stored state.

## Variants

| Scenario | How to build it |
| --- | --- |
| Retry (same request N times) | Same payload from N threads; N identical responses and 1 row. |
| Counting limit (proxies, owners, household) | Limit + 1 competitors; exactly `limit` accepted. It must fail if `FOR UPDATE` is removed. |
| Edge (vote vs closing, cutoff time) | Explicit order: close first, then act; 0 rows inserted. |
| Queue workers | Two workers take jobs at once; no job twice, and neither waits (`SKIP LOCKED`). |
| Stampede (many units) | Many threads; the counted total equals the stored rows exactly. |

Before trusting a new (C) test, check that it fails when the mechanism is removed (drop the constraint or the `FOR UPDATE` locally); if it still passes, it proves nothing.

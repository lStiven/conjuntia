---
name: concurrency-test
description: Use when writing or reviewing a test for a rule marked (C) in a Mi Conjunto module's "Tests (C)" section, such as one vote per unit, the proxy limit, the owner and household limits, one entry per QR, the lottery cutoff, overlapping reservations or two queue workers. Gives the pattern that proves the database constraint or lock holds under truly simultaneous requests.
---

# Concurrency test for a (C) rule

A (C) test proves that the integrity mechanism holds when requests arrive at the same
time, as they would from two instances. Fakes cannot prove a lock or a constraint, so
these tests always run against real Postgres.

## Where and what

- `tests/<module>/integration/test_<rule>_concurrency.py`, one test per scenario listed
  in the module's `CLAUDE.md`, using the scenario's name and numbers (3 voters, limit 2...).
- Each competing request uses its **own connection and transaction**, as separate
  instances would. A shared session serialises everything and proves nothing.
- Time comes from the test `Clock` in `shared`, never from `sleep`.

## Pattern

```python
# Sketch: names are illustrative, adapt them to the module's real use case.
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_triple_vote_counts_once(new_session: SessionFactory, question: Question) -> None:
    voters = [first_owner, second_owner, proxy_holder]
    start = Barrier(len(voters))

    def cast(voter: PersonId) -> VoteOutcome:
        with new_session() as session:  # own connection per competitor
            use_case = CastVote(VoteRepository(session), ...)
            start.wait()  # release every competitor at once
            return use_case(question.id, unit.id, voter, Option.YES)

    with ThreadPoolExecutor(max_workers=len(voters)) as pool:
        outcomes = list(pool.map(cast, voters))

    # 1. What each caller saw: one success and clear rejections, never an exception.
    assert sorted(o.status for o in outcomes) == [VoteStatus.CREATED, *[VoteStatus.CONFLICT] * 2]
    # 2. What the database holds: the final state, read in a fresh session.
    assert count_votes(new_session, question.id, unit.id) == 1
```

## Always assert both

1. **The outcomes**: how many succeeded and how each loser was rejected (status or domain
   error). A loser must get a clear rejection, not a 500 or a deadlock error.
2. **The final state**: rows counted in a fresh session after every competitor finished.

## Variants

| Scenario | How to build it |
| --- | --- |
| Retry (same request N times) | Same payload from N threads; N identical responses and 1 row. |
| Counting limit (proxies, owners, household) | Limit + 1 competitors; exactly `limit` accepted. Fails without `FOR UPDATE`. |
| Edge (vote vs closing, cutoff time) | Two barriers or an explicit order: close first, then vote; the vote inserts 0 rows. |
| Queue workers | Two workers take jobs at once; no job twice, and neither waits (`SKIP LOCKED`). |
| Stampede (many units) | Many threads, then compare the counted total with the stored rows exactly. |

## Before the first one

The stack names SQLAlchemy and Postgres, but `pyproject.toml` does not include them yet,
and there is no database fixture. Propose the dependencies and a `new_session` fixture
(Postgres from `compose.yaml`) to the user before writing it.

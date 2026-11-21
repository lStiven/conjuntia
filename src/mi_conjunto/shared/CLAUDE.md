# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** in production the `Clock` port returns the real time in UTC; in tests, a time the test moves forward.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. At most 5 attempts with Fibonacci backoff (1, 1, 2, 3 and 5 minutes); after that the job stays as failed with its error saved.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.

## Community context (`shared.api.CommunityContext`)

- A route dependency for `/communities/{community_id}/...`. Declare it after `CurrentAccountId` in the route signature (`community_id: CommunityContext`). It parses the id as `UUID` (422 before any SQL) and sets the transaction-local setting with a bound parameter. It decides no permissions; that is M8.
- The id is kept in `session.info`, and `make_session_factory` installs an `after_begin` listener that re-applies it to every later transaction of the session, so a mid-request `commit()` keeps the context. The dependency clears it on exit.
- Callers outside HTTP (workers, M5) use `set_community_context(session, id)` inside each job's transaction.
- The policy and the RLS limits are in `communities/CLAUDE.md`.

## Tests

- The test clock lets a test simulate months in milliseconds.
- Two workers never take the same job from the queue and never wait on each other.
- Community context, against PostgreSQL as the application role with a probe table (`ENABLE`+`FORCE` RLS, the approved policy): no context, no rows and no writes; context A never sees B; `WITH CHECK` rejects inserts and updates for B; a pool of size 1 never leaks a community after commit or rollback; the context survives a mid-request commit.

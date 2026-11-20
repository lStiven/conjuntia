# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** the `Clock` port. In production it returns the real time in UTC; in tests, a time the test moves forward. It is the only source of time for every module's domain.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. At most 5 attempts with Fibonacci backoff (1, 1, 2, 3 and 5 minutes); after that the job stays as failed with its error saved.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.
- **Community context (implemented, M4.2):** `adapters/community_context.py`, exposed by `shared.api` as `CommunityContext` and `install_community_context`. `CommunityContext` is a route dependency for `/communities/{community_id}/...`: it parses the id as `UUID` (invalid values get 422 before any SQL) and runs `set_config('app.community_id', :community_id, true)` with a bound parameter, transaction-local, never session-level. Use: declare it after `CurrentAccountId` in the route signature (`community_id: CommunityContext`); it decides no permissions (M8) and is not applied to any route yet. The id is kept in `session.info`; `make_session_factory` installs an `after_begin` listener that re-applies it to every later transaction of the session, so a mid-request `commit()` keeps the context (re-applied, not fail-closed). The dependency clears it on exit. Without it the setting is unset and the policies (`NULLIF(current_setting('app.community_id', true), '')::uuid`) give no rows and no writes. Non-HTTP callers (workers, M5) use `set_community_context(session, id)` inside each job's transaction (not public yet).
- Row-level security is deployed only on `communities.unit` (M4.4); no other table has a policy yet, and the RLS meta-test fails for any new table with `community_id` that lacks one.

## Tests

- The test clock lets a test simulate months in milliseconds.
- Two workers never take the same job from the queue and never wait on each other.
- Community context, against PostgreSQL as the application role with a probe table (`ENABLE`+`FORCE` RLS, the approved policy): no context, no rows and no writes; context A never sees B; `WITH CHECK` rejects inserts and updates for B; a pool of size 1 never leaks a community after commit or rollback; the context survives a mid-request commit.

# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** in production the `Clock` port returns the real time in UTC; in tests, a time the test moves forward.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. Each job has a `run_after` instant (from `Clock`); the worker only takes jobs whose `run_after` has passed.
- **Retries (approved 2026-11-22, supersedes the Fibonacci backoff):** at most 5 attempts with capped exponential backoff: base 1 minute, factor 2, cap 30 minutes, jitter ±20 % (about 1, 2, 4 and 8 minutes between attempts). A `Retry-After` from the provider is respected instead of the formula. A permanent error (e.g. an invalid address) fails the job at once, without retries. After the last attempt the job stays as failed with its error saved.
- **How the worker runs (approved 2026-11-22):** an external cron calls `POST /internal/jobs/run` every minute. The endpoint is protected by its own secret (`SecretStr` setting, constant-time comparison; never the users' JWT), processes jobs one per short transaction for at most about 20 seconds, and answers only counts (`processed`, `failed`, `remaining`), never job contents. Overlapping calls are safe: `SKIP LOCKED` never gives the same job to two of them, and a job being processed stays locked until it commits or rolls back. Each external call has its own timeout, so an attempt never hangs. The cron provider is chosen with the hosting (M15); a permanent worker process may run the same function later.
- An attempt that succeeded at the provider but died before the commit is retried, so external effects carry the job id as an idempotency key.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.

## Error answers (`shared.api`)

- `ErrorResponse` (`{detail: str}`) is the body of every `HTTPException` with a text detail; `UnprocessableResponse` is a 422 that is either FastAPI's list of `ValidationIssue`s or a domain rule's text. Routes name them in `responses=`; a structured `detail` gets its own model in the owning module, and the route builds the detail from that model so the contract cannot drift.
- `install_validation_errors(app)` (called by `main.py`) answers every request validation error with only `loc`, `msg` and `type` per issue: FastAPI's default echoes the rejected `input`, so a login body without its email would send the password back.

## Community context (`shared.api.CommunityContext`)

- A route dependency for `/communities/{community_id}/...`. Declare it after `CurrentAccountId` in the route signature (`community_id: CommunityContext`). It parses the id as `UUID` (422 before any SQL) and sets the transaction-local setting with a bound parameter. It decides no permissions; that is M8.
- The id is kept in `session.info`, and `make_session_factory` installs an `after_begin` listener that re-applies it to every later transaction of the session, so a mid-request `commit()` keeps the context. The dependency clears it on exit.
- Callers outside HTTP (workers, M5) use `set_community_context(session, id)` inside each job's transaction.
- The policy and the RLS limits are in `communities/CLAUDE.md`.

## Tests

- The test clock lets a test simulate months in milliseconds.
- Two workers never take the same job from the queue and never wait on each other.
- Community context, against PostgreSQL as the application role with a probe table (`ENABLE`+`FORCE` RLS, the approved policy): no context, no rows and no writes; context A never sees B; `WITH CHECK` rejects inserts and updates for B; a pool of size 1 never leaks a community after commit or rollback; the context survives a mid-request commit.

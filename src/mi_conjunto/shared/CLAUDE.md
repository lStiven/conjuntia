# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** in production the `Clock` port returns the real time in UTC; in tests, a time the test moves forward.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. Each job has a `run_after` instant (from `Clock`); the worker only takes jobs whose `run_after` has passed.
- **Retries (approved 2026-11-22, supersedes the Fibonacci backoff):** at most 5 attempts with capped exponential backoff: base 1 minute, factor 2, cap 30 minutes, jitter ±20 % (about 1, 2, 4 and 8 minutes between attempts). A `Retry-After` from the provider is respected, but never sooner than the formula's delay nor later than its 30-minute cap (approved 2026-11-22), so a provider can neither burn the attempts nor park a job for days. A permanent error (e.g. an invalid address) fails the job at once, without retries. After the last attempt the job stays as failed with its error saved.
- **How the worker runs (approved 2026-11-22):** an external cron calls `POST /internal/jobs/run` every minute. The endpoint is protected by its own secret (`SecretStr` setting, constant-time comparison; never the users' JWT), processes jobs one per short transaction for at most about 20 seconds, and answers only counts (`processed`, `failed`, `remaining`), never job contents. Overlapping calls are safe: `SKIP LOCKED` never gives the same job to two of them, and a job being processed stays locked until it commits or rolls back. Each external call has its own timeout, so an attempt never hangs. The cron provider is chosen with the hosting (M15); a permanent worker process may run the same function later.
- **Who claims and who runs (approved 2026-11-22, option "worker role with BYPASSRLS"):** a due job must be found before its community is known, which RLS forbids to the application role. So a third role, the job worker (`WORKER_POSTGRES_*`), claims jobs: it has `BYPASSRLS`, but its only privileges are `SELECT (id, community_id, status, run_after, attempts)` and `UPDATE (status, run_after, attempts, finished_at, last_error)` on `shared.job`, granted by the table's migration to the fixed group role `mi_conjunto_job_worker`, which it joins. It never reads `kind`, `payload` or any other table. The job itself runs as the application role, one session per job, inside the job's community (`set_community_context`), so RLS applies to everything a handler touches. The meta-test stays without exceptions. Trade-off accepted: the worker's isolation rests on its grants alone, and creating a `BYPASSRLS` role needs a superuser (or, from PostgreSQL 16, a `CREATEROLE` role that has `BYPASSRLS`); check the hosting provider allows it (M15).
- **Claim, lease and run:** a claim (worker role, its own committed transaction) takes the next due pending job with `FOR UPDATE SKIP LOCKED`, counts the attempt and moves `run_after` to the end of a 5-minute lease, so no other claim takes it meanwhile. The run (application role) locks the row with `SKIP LOCKED`, runs the handler and marks the job `done` in that same transaction: the handler's writes and `done` commit together or not at all. If the handler raises, its transaction rolls back and the worker role records the retry or the failure. If the process dies, the job reappears when the lease ends; a job whose fifth attempt died that way is failed (`LOST_ATTEMPT`) without running again. `attempts` counts claims: a handler never runs more than 5 times, but a job failed as `LOST_ATTEMPT` shows 6. Stale bookkeeping cannot overwrite a newer attempt: `retry` and `fail` only apply while `attempts` still equals the claimed attempt, and the run re-checks it after locking the row (otherwise it is skipped and not counted).
- **Handlers (`shared.api.JobHandler`):** `(session, job) -> None`, registered by kind in `main.JOB_HANDLERS` (modules export theirs from `api.py`). A handler never commits; it raises `PermanentJobError` when retrying cannot help, `RetryJobLater(after)` for a provider's `Retry-After`, and anything else for a transient failure. A job of unknown kind fails for good.
- **Stored errors:** only `PermanentJobError` and `RetryJobLater` keep their message (the handler writes it for this purpose, without secrets or personal data); any other exception is stored as its type name only, because its message may quote data. At most 500 characters.
- **Global jobs (approved 2026-11-30, M7):** a job with no community (an invitation's email, the clean-up of `identity.login_attempt`) has `community_id` NULL. Enqueue it with `enqueue_job(..., community_id=None, ...)` from a session outside any community; it runs outside any community (no context is set), as the application role. Its policy is `community_id IS NOT DISTINCT FROM <context>`: inside a community a session sees only that community's jobs, as before; outside any community it sees only global jobs and never a community's. This is the single approved exception to the textual RLS meta-test (`EXCEPTIONS` in `tests/shared/integration/test_rls_meta.py`). Trade-off accepted: any request without a community context can read the payload of a global job, so a global payload carries ids only, never a secret or an address.
- An attempt that succeeded at the provider but died before the commit is retried, so external effects carry the job id as an idempotency key.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.
- **The endpoint:** `POST /internal/jobs/run` with `Authorization: Bearer <JOB_RUNNER_SECRET>` (at least 32 characters; the app refuses to start without it). Wrong or missing secret: `401`, nothing runs. It is outside the public contract (`include_in_schema=False`) and answers `{processed, failed, remaining}`: attempts finished in the call (a skipped run is not counted), how many of them failed, and due jobs still pending. Time budget: 20 seconds per call. The app also refuses to start when `JOB_RUNNER_SECRET` equals `JWT_SECRET`: whoever runs the cron would hold the key that signs every token.
- **Pagination (approved 2026-11-22: cursor/keyset):** a list route takes `page: Pagination` (`?limit=` 1–100, default 50, and `?cursor=`) and answers `CursorPage[Item]` (`items`, `next_cursor`) built with `paginate(session, select(Row), keys, page, key_of)`. Keys are ascending and never NULL, and the last one makes the order unique (normally the id). The cursor is the last row's key values, base64url-encoded; it is not signed, because every query is still filtered by community, and one that does not decode or fit the keys answers `422` (that includes NUL characters, lone surrogates, integers outside `bigint` and non-finite or huge decimals, which PostgreSQL would reject with a 500). Supported key types: `str`, `int`, `Decimal`, `UUID`, `datetime`, `date`; any other fails with `TypeError` on the first page, so in its first test. No total count and no jumping to page N.

## Tables (schema `shared`)

- `job`: `id`, `community_id` (NULL for a global job), `kind`, `payload` (`jsonb`), `status` (`pending`, `done`, `failed`; terminal states are never deleted), `attempts`, `run_after`, `created_at`, `finished_at` (set exactly when not pending), `last_error`. Partial index on `run_after` for pending jobs. `ENABLE`+`FORCE` RLS with the approved policy; column grants to `mi_conjunto_job_worker` as above.

## Exports (`shared.api`) for the queue, events and pagination

- `enqueue_job(session, community_id=, kind=, payload=, now=, run_after=None)`: in the caller's transaction; the session must already be inside that community, or outside any when `community_id` is `None` (a global job).
- `Job`, `JobHandler`, `PermanentJobError`, `RetryJobLater`.
- `EventPublisher` (the port a use case publishes through) and `Events` (the route dependency that binds it to the request's session). Subscribers are registered in `main.subscribe_reactions` with `EventBus.subscribe(EventType, reaction)`; `reaction(session, event)` runs synchronously in the publisher's transaction, in subscription order, for that exact event type; if it raises, the fact rolls back too.
- `Pagination`, `PageRequest`, `CursorPage`, `paginate`.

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
- (C) Two workers never take the same job from the queue and never wait on each other (`tests/shared/integration/test_job_queue_concurrency.py`, as the worker role).
- The worker role reads no `kind`, `payload` or other table; a rolled-back fact leaves no job; a failed attempt undoes its writes; 1, 2, 4 and 8 minutes between attempts, then failed; `Retry-After` and permanent errors; a lost attempt reappears after its lease.
- Community context, against PostgreSQL as the application role with a probe table (`ENABLE`+`FORCE` RLS, the approved policy): no context, no rows and no writes; context A never sees B; `WITH CHECK` rejects inserts and updates for B; a pool of size 1 never leaks a community after commit or rollback; the context survives a mid-request commit.

# shared

Generic utilities with no business rules: clock, internal events, job queue, errors and pagination.

- **May import from:** no other module.
- **Used by:** everyone.

## Rules

- If something has a business rule, it does not belong here. This module is not a junk drawer.
- **Clock:** in production the `Clock` port returns the real time in UTC; in tests, a time the test moves forward.
- **Time (approved 2026-12-04; applies to every module):** every instant is `timestamptz` in UTC, from `Clock`. Every validity is the half-open range `[from, until)`, so a closing instant is the next opening one. A calendar date typed by a person (a lease end) means the end of that day in `America/Bogota`: `shared.domain.time.end_of_local_day(date) -> datetime`, which uses `zoneinfo` and no system clock, so the domain stays pure. One constant zone, no per-community column (Colombia has no daylight saving). `residents`, `account_status`, `lottery` and `reservations` use this helper and this convention.
- **Internal events:** the publisher does not know who reacts. A reaction that must be consistent right now runs in the same transaction as the fact; one that can take a while goes through the queue.
- **Queue:** a Postgres table read with `FOR UPDATE SKIP LOCKED`. Each job has a `run_after` instant (from `Clock`); the worker only takes jobs whose `run_after` has passed.
- **Retries (approved 2026-11-22, supersedes the Fibonacci backoff):** at most 5 attempts with capped exponential backoff: base 1 minute, factor 2, cap 30 minutes, jitter ±20 % (about 1, 2, 4 and 8 minutes between attempts). A `Retry-After` from the provider is respected, but never sooner than the formula's delay nor later than its 30-minute cap (approved 2026-11-22), so a provider can neither burn the attempts nor park a job for days. A permanent error (e.g. an invalid address) fails the job at once, without retries. After the last attempt the job stays as failed with its error saved.
- **How the worker runs (approved 2026-11-22):** an external cron calls `POST /internal/jobs/run` every minute. The endpoint is protected by its own secret (`SecretStr` setting, constant-time comparison; never the users' JWT), processes jobs one per short transaction for at most about 20 seconds, and answers only counts (`processed`, `failed`, `remaining`), never job contents. Overlapping calls are safe: `SKIP LOCKED` never gives the same job to two of them, and a job being processed stays locked until it commits or rolls back. Each external call has its own timeout, so an attempt never hangs. The cron provider is chosen with the hosting (M15); a permanent worker process may run the same function later.
- **Who claims and who runs (approved 2026-11-22, option "worker role with BYPASSRLS"):** a due job must be found before its community is known, which RLS forbids to the application role. So a third role, the job worker (`WORKER_POSTGRES_*`), claims jobs: it has `BYPASSRLS`, but its only privileges are `SELECT (id, community_id, status, run_after, attempts)` and `UPDATE (status, run_after, attempts, finished_at, last_error)` on `shared.job`, granted by the table's migration to the fixed group role `mi_conjunto_job_worker`, which it joins. It never reads `kind`, `payload` or any other table. The job itself runs as the application role, one session per job, inside the job's community (`set_community_context`), so RLS applies to everything a handler touches. The meta-test has a single exception, `shared.job` (see "Global jobs"). Trade-off accepted: the worker's isolation rests on its grants alone, and creating a `BYPASSRLS` role needs a superuser (or, from PostgreSQL 16, a `CREATEROLE` role that has `BYPASSRLS`); check the hosting provider allows it (M15).
- **Claim, lease and run:** a claim (worker role, its own committed transaction) takes the next due pending job with `FOR UPDATE SKIP LOCKED`, counts the attempt and moves `run_after` to the end of a 5-minute lease, so no other claim takes it meanwhile. The run (application role) locks the row with `SKIP LOCKED`, runs the handler and marks the job `done` in that same transaction: the handler's writes and `done` commit together or not at all. If the handler raises, its transaction rolls back and the worker role records the retry or the failure. If the process dies, the job reappears when the lease ends; a job whose fifth attempt died that way is failed (`LOST_ATTEMPT`) without running again. `attempts` counts claims: a handler never runs more than 5 times, but a job failed as `LOST_ATTEMPT` shows 6. Stale bookkeeping cannot overwrite a newer attempt: `retry` and `fail` only apply while `attempts` still equals the claimed attempt, and the run re-checks it after locking the row (otherwise it is skipped and not counted).
- **Handlers (`shared.api.JobHandler`):** `(session, job) -> None`, registered by kind in `main.JOB_HANDLERS` (modules export theirs from `api.py`). A handler never commits; it raises `PermanentJobError` when retrying cannot help, `RetryJobLater(after)` for a provider's `Retry-After`, and anything else for a transient failure. A job of unknown kind fails for good.
- **Stored errors:** only `PermanentJobError` and `RetryJobLater` keep their message (the handler writes it for this purpose, without secrets or personal data); any other exception is stored as its type name only, because its message may quote data. At most 500 characters.
- **Global jobs (approved 2026-11-30, M7; replaces the 2026-11-23 decision of a maintenance task of the job runner and no global jobs):** a job with no community (an invitation's email, the clean-up of `identity.login_attempt`) has `community_id` NULL. Enqueue it with `enqueue_job(..., community_id=None, ...)` from a session outside any community; it runs outside any community (no context is set), as the application role. Its policy is `community_id IS NOT DISTINCT FROM <context>`: inside a community a session sees only that community's jobs, as before; outside any community it sees only global jobs and never a community's. This is the single approved exception to the textual RLS meta-test (`EXCEPTIONS` in `tests/shared/integration/test_rls_meta.py`). Trade-off accepted: any request without a community context can read the payload of a global job, so a global payload carries ids only, never a secret or an address.
- **Recurring global jobs (approved 2026-11-30, M7):** a global job whose handler queues its successor in its own transaction. `JobRunner.build(..., recurring=(kind, ...))` makes every call of `POST /internal/jobs/run`, after running the due jobs, run `ensure_pending` for each kind (after, so a failing restart answers 500 without keeping the queue from running): under a transaction-level advisory lock per kind, it queues a job due now only if none of that kind is pending, so simultaneous calls never start two chains and a broken chain (failed for good, `LOST_ATTEMPT`, or a deploy of code without the handler) restarts on the next call, within two minutes. `build` refuses a recurring kind without a handler, which would otherwise fail and be queued again on every call. A run in progress keeps its job pending until it commits with its successor. A handler that keeps failing leaves one failed job per chain, which is the anomaly to act on. (C) test: `tests/shared/integration/test_recurring_jobs.py`.
- An attempt that succeeded at the provider but died before the commit is retried, so external effects carry the job id as an idempotency key.
- Pending work is saved in the same transaction as the fact that caused it.
- The instance may be asleep: nothing correct depends on a process being awake. Jobs live in the database.
- **The endpoint:** `POST /internal/jobs/run` with `Authorization: Bearer <JOB_RUNNER_SECRET>` (at least 32 characters; the app refuses to start without it). Wrong or missing secret: `401`, nothing runs. It is outside the public contract (`include_in_schema=False`) and answers `{processed, failed, remaining}`: attempts finished in the call (a skipped run is not counted), how many of them failed, and due jobs still pending. Time budget: 20 seconds per call. The app also refuses to start when `JOB_RUNNER_SECRET` equals `JWT_SECRET`: whoever runs the cron would hold the key that signs every token.
- **Pagination (approved 2026-11-22: cursor/keyset):** a list route takes `page: Pagination` (`?limit=` 1–100, default 50, and `?cursor=`) and answers `CursorPage[Item]` (`items`, `next_cursor`) built with `paginate(session, select(Row), keys, page, key_of)`. Keys are ascending and never NULL, and the last one makes the order unique (normally the id). The cursor is the last row's key values, base64url-encoded; it is not signed, because every query is still filtered by community, and one that does not decode or fit the keys answers `422` (that includes NUL characters, lone surrogates, integers outside `bigint` and non-finite or huge decimals, which PostgreSQL would reject with a 500). Supported key types: `str`, `int`, `Decimal`, `UUID`, `datetime`, `date`; any other fails with `TypeError` on the first page, so in its first test. No total count and no jumping to page N.

## Proposed, not approved: two lanes and a permanent worker (2026-12-24)

Nothing in this section is built, and the rules above stay in force until the author approves it. The explanation for a person, in Spanish, is in `docs/jobs.md`.

**Problem:** every community shares one queue, claimed in `run_after` order, and emails leave at 90 % of the provider's limit (9 per second with the default). A notice of 1,200 emails in one community makes a gate movement of another wait more than 2 minutes with a continuous consumer, and about 7 with one 20-second call per minute.

**Lanes (needed with any way of running the worker):**

- A `lane` column on `shared.job`, `urgent` or `bulk`, with a `CHECK` and the server default `bulk`, so the previous version of the code can still insert. The partial index becomes `(lane, run_after)` for pending jobs.
- `urgent`: `gatehouse.ship_gate_event` and `identity.invitation_email`. `bulk`: every other kind. The lane belongs to the kind and is declared where the kind is registered, never chosen by each caller.
- A claim takes jobs of one lane. The job worker role needs `SELECT (lane)`, one more column than its approved grants; it says nothing about the job's contents. It still never reads `kind` or `payload`.
- Order inside a lane stays `run_after, id`. Taking turns between communities inside `bulk` is left out until one community is seen holding it up.

**Permanent worker (replaces the external cron in production):**

- A process of its own, with the same code and image as the API and another start command. One loop per lane: claim, run, repeat; with nothing due, wait 1 to 2 seconds. It reuses `RunJobs`, the handlers and both roles unchanged in meaning.
- It also runs `ensure_pending` for the recurring kinds about once a minute, which today only a call of the endpoint does.
- On `SIGTERM` it stops claiming and finishes the job in progress before it exits, within the host's stop timeout. A database that does not answer makes it wait longer between tries, never exit.
- Several workers may run at once: claiming already allows it.
- `POST /internal/jobs/run` stays as a manual fallback, with no cron.
- Development: `just api-dev` starts this worker instead of `scripts/run_jobs.py`.

**Alerts:** an urgent job due for more than 1 minute, any job in `failed`, and a worker that stopped.

**Tests it needs:** (C) two workers on the same lane never take the same job; a full `bulk` lane does not delay an `urgent` job; a stop signal finishes the job in progress; the loop survives a database outage; the worker role still cannot read `kind` or `payload`.

**Questions for the author:** approve the lanes; approve the worker (a cost decision: a process and a database always on, see `ROADMAP.md`, M15); whether the `urgent` lane gets a lease shorter than 5 minutes (proposed: keep 5 until the delay is measured); whether finished jobs are ever archived or deleted, which today's rule forbids (proposed: decide when the table's size matters).

## Tables (schema `shared`)

- `job`: `id`, `community_id` (NULL for a global job), `kind`, `payload` (`jsonb`), `status` (`pending`, `done`, `failed`; terminal states are never deleted), `attempts`, `run_after`, `created_at`, `finished_at` (set exactly when not pending), `last_error`. Partial index on `run_after` for pending jobs. `ENABLE`+`FORCE` RLS with the approved policy; column grants to `mi_conjunto_job_worker` as above.

## Exports (`shared.api`) for the queue, events and pagination

- `enqueue_job(session, community_id=, kind=, payload=, now=, run_after=None)`: in the caller's transaction; the session must already be inside that community, or outside any when `community_id` is `None` (a global job).
- `Job`, `JobHandler`, `PermanentJobError`, `RetryJobLater`.
- `EventPublisher` (the port a use case publishes through) and `Events` (the route dependency that binds it to the request's session). Subscribers are registered in `main.subscribe_reactions` with `EventBus.subscribe(EventType, reaction)`; `reaction(session, event)` runs synchronously in the publisher's transaction, in subscription order, for that exact event type; if it raises, the fact rolls back too.
- `Pagination`, `PageRequest`, `CursorPage`, `paginate`.

## Exports (`shared.api`) for time

- `LOCAL_ZONE` (`America/Bogota`, the one zone every deadline a person reads is written in) and `end_of_local_day(date)`: the UTC instant of the next local midnight, the `valid_until` of a date a person typed.
- `start_of_local_day(date)`: that day's local midnight in UTC, the `valid_from` of a typed start date. `local_date(instant)`: the local calendar day of an instant (to compare a typed date with "today"). `date.max` has no next day and raises `OverflowError`, so a request model that takes such a date bounds it first.

## Request limits (M8.4)

`shared/adapters/request_limits.py::RequestLimits`: a pure ASGI middleware added in `create_app`. Refuses with 413 a body whose declared `Content-Length` or counted bytes pass the limit of its route (`limit_for(method, path)`, from `main.body_limit`), and with 408 one that takes longer than the read timeout in total; both before the route runs, so FastAPI never buffers more than the limit. Its refusal is an `HTTPException`: FastAPI turns any other exception raised while reading a body into a 400, and a `BaseException` would skip the teardown of the route's dependencies (session and community context).

## Error answers (`shared.api`)

- `ErrorResponse` (`{detail: str}`) is the body of every `HTTPException` with a text detail; `UnprocessableResponse` is a 422 that is either FastAPI's list of `ValidationIssue`s or a domain rule's text. Routes name them in `responses=`; a structured `detail` gets its own model in the owning module, and the route builds the detail from that model so the contract cannot drift.
- `install_validation_errors(app)` (called by `main.py`) answers every request validation error with only `loc`, `msg` and `type` per issue: FastAPI's default echoes the rejected `input`, so a login body without its email would send the password back.
- **A NUL character in text (technical, 2026-12-09, found by the e2e suite):** PostgreSQL text cannot hold `\x00`. A JSON field carrying one (a community's name, for example) reached the database and answered 500, with the traceback in the log. `install_validation_errors` also registers a handler for SQLAlchemy's `DataError` that answers 422 (`UnprocessableResponse`, one issue of type `nul_character`). It does this only when psycopg refused the NUL on the client, before sending anything (a `psycopg.DataError` with no SQLSTATE and that message, `is_nul_refusal`). Every other data error re-raises and stays a 500. The session is rolled back by its teardown, so nothing is written. One handler covers every text field of every module, instead of a validator in each request model. The CSV readers and the pagination cursor already refuse NUL on their own.

## Community context (`shared.api.CommunityContext`)

- A route dependency for `/communities/{community_id}/...`. Declare it after `CurrentAccountId` in the route signature (`community_id: CommunityContext`). It parses the id as `UUID` (422 before any SQL) and sets the transaction-local setting with a bound parameter. It decides no permissions; that is M8.
- The id is kept in `session.info`, and `make_session_factory` installs an `after_begin` listener that re-applies it to every later transaction of the session, so a mid-request `commit()` keeps the context. The dependency clears it on exit.
- Callers outside HTTP (workers, M5) use `set_community_context(session, id)` inside each job's transaction.
- `set_account_context(session, account_id)` / `clear_account_context(session)` (M8.2c): the caller's account as `app.account_id`, transaction-local, kept in `session.info` and re-applied by the same listener; only `residents.CommunityAccess` sets it.
- `in_community(session, id)` (M8.2b) is a context manager that sets the context and, on exit, clears it and the transaction-local setting, so an event reaction with no community of its own can visit several in one transaction. Not nestable.
- `Caller(account_id, community_id, is_platform)`, `community_guard(permission | None)`, `wire_guards(app, factory)` (M8.3, decided 2026-12-07): the seam that lets a module below `residents` (today `communities`) require a community permission. A route declares the placeholder; `main.py` wires the real guard through `app.dependency_overrides` once the routers are included. A placeholder never wired raises, so a missing wire fails closed. A permission name unknown to `residents` fails at start-up.
- `body_chunks`, `require_csv`, `decode_lines(chunks, reject)` (M9.2, `adapters/csv_body.py`): reading a `text/csv` request body without holding it whole: the content type and charset check (415), the chunks from the worker thread and the UTF-8 lines (BOM ignored, 1,000-character line guard). The caller passes the error to raise for an unreadable body, so each module answers in its own terms (`communities`, `account_status`).
- The policy and the RLS limits are in `communities/CLAUDE.md`.

## Tests

- The test clock lets a test simulate months in milliseconds.
- (C) Two workers never take the same job from the queue and never wait on each other (`tests/shared/integration/test_job_queue_concurrency.py`, as the worker role).
- The worker role reads no `kind`, `payload` or other table; a rolled-back fact leaves no job; a failed attempt undoes its writes; 1, 2, 4 and 8 minutes between attempts, then failed; `Retry-After` and permanent errors; a lost attempt reappears after its lease.
- Community context, against PostgreSQL as the application role with a probe table (`ENABLE`+`FORCE` RLS, the approved policy): no context, no rows and no writes; context A never sees B; `WITH CHECK` rejects inserts and updates for B; a pool of size 1 never leaks a community after commit or rollback; the context survives a mid-request commit.

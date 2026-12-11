# notifications

Owns the notification port, the channel adapters and the delivery log.

- **Answers to others:** send a notification to a person or to a community.
- **May import from:** `residents`, `communities`, `identity`, `shared`.

## Rules

- A single notification port with one adapter per channel: email, WhatsApp, Telegram and push. SMS will be an optional channel paid for by the community.
- Whoever asks for a notification knows neither the channel nor the provider.
- No notification is sent inside the request. The pending job is saved in the same transaction as the fact, and a worker from the `shared` queue sends it.
- Retries follow the queue's approved policy in `shared/CLAUDE.md` (at most 5 attempts, capped exponential backoff; approved 2026-11-22, supersedes Fibonacci). After the last attempt it is not sent again: it stays as failed, with the error saved as an anomaly for review.
- Nobody receives the same notification twice, even if sending is interrupted and resumed.
- Sending respects each provider's per-second limit. A notice of meeting is sent in unit order.
- Email is the only exception to zero cost: there is no daily cap.
- A provider being down does not stop the main operation: with email down, the assembly goes on.
- Every external provider is simulated, including the ways it misbehaves.

## How each channel misbehaves

| Channel | Behaviour |
| --- | --- |
| Email | Limits sends per second. Sometimes accepts a send and never delivers it |
| WhatsApp | Goes down for a few hours a month. Does not confirm who read the message |
| Push | Limits sends per second and repeats deliveries |

## Decisions (approved 2026-11-22)

- **Email provider:** simulated now, real later. The port and everything around it are built against `SimulatedEmailProvider`; the real adapter is chosen before production (it must accept the job id as an idempotency key, ROADMAP).
- **Recipient (superseded by M8.6 below):** until M8 brings people and units, a notification is addressed to an identity account; the address comes from `identity.api.active_account_email` when the job runs (a missing or disabled account is rejected for good and logged).
- **One job per recipient and channel** in the `shared` queue (kind `notifications.send_email`). Recipients are queued 1 µs apart in the order given, so a notice of meeting goes out in unit order; a repeated recipient is queued once.
- **The text is stored once per notification** (`notification` table), in the same transaction as the jobs; each job's payload carries only `notification_id` and `person_id`. A job whose notification does not exist in its community fails for good without sending.
- **Recipients come from the server:** `notify` does not check that a person belongs to the community (a person of another one resolves to no account and is rejected), so a caller passes only person ids it derived itself, never ids taken from a request.
- **Per-second limit:** a send slot reserved in PostgreSQL (`send_slot`, one row per provider) with a single `INSERT ... ON CONFLICT DO UPDATE ... RETURNING`, in a short transaction of its own (never holding the lock while the provider is called). Slots use 90 % of the provider's limit, so a send that arrives a little late does not trip the provider's own count. A slot at most 2 seconds away is waited for inside the job; a later one gives the job back with `RetryJobLater` (it costs an attempt). The limit is `EMAIL_PER_SECOND` (default 10).
- **Approved values:** subject of one line up to 200 characters, body up to 10,000, `EMAIL_PER_SECOND` 10 by default, at most 2 seconds of waiting for a slot inside a job.
- **Never twice:** the job id travels to the provider as its idempotency key, then the delivery log is written (same key, so a rewrite is harmless), then the job commits. An attempt that died after sending runs again and the provider ignores the repeated key.
- **The delivery log is mandatory:** a failed write to it fails the attempt even after the provider accepted, so the log is always complete; the retry does not send again (same key). Trade-off accepted: while DynamoDB is down the sends stall and their jobs may end failed although the email arrived.
- **Delivery log client:** boto3 (with `types-boto3[dynamodb]`), each call with its own timeouts (`database.DYNAMODB_CONFIG`). The table is created with `just delivery-log-table` in development; production's comes with the hosting (M15).

- **Recipients are persons (M8, approved 2026-12-04):** `notify(recipients=...)` takes `PersonId`s (from `residents.api`). The send handler resolves person, then account, then `active_account_email`; a person without an active account (a minor, an uninvited owner) is recorded as `rejected` and not retried. The delivery-log keys become the event, unit and person announced below. Nothing is in production, so the job payload changes with no compatibility layer. The audience of a notice comes from `residents.api.audience`, ordered by tower and unit number (built with its first caller, M11).
- **Recipients are person ids (M8.6, 2026-12-08):** `notify(recipients=...)` takes person ids and the job payload is `{notification_id, person_id}`. `residents.api.account_of` gives the account and `identity.api.active_account_email` the address, when the job runs; a person with no account or a disabled one is `rejected` for good and logged. The delivery log is keyed by person: partition `COMMUNITY#<c>#NOTIFICATION#<n>`, sort `PERSON#<p>#EMAIL`, index `by_recipient` on `PERSON#<p>`, and `received_by(community_id, person_id)` still filters by community. The unit is not in the key: a notification is addressed to a person, who may hold several units. Items already written under `ACCOUNT#` expire by their TTL; nothing is in production, so there is no compatibility layer.
- **`NoticeOfNotRenewing`** reacts to `residents.api.LeaseNotRenewing`, published in the request where an owner marks a lease "not renewing": one email to the tenant, at once, with the last day (author, 2026-12-08). The 90-day notice of a lease already marked still goes out, as a reminder.
- **`NoticeOfLeaseEnding`** (`adapters/reactions.py`, subscribed in `main.subscribe_reactions`) reacts to `residents.api.LeaseEnding`: one notification to the owners asking them to confirm the renewal (not when the lease is already marked "not renewing") and one to the tenant with the last day of the lease. Fixed Spanish text, dates in `America/Bogota`. It runs in the expiry job's transaction, inside the community.

## Delivery log

It lives in DynamoDB: what was sent to whom, through which channel and with what result (`sent` or `rejected`). It deletes itself after 90 days (TTL attribute `expires_at`). An item never holds the address or the text. A transient failure is not logged: the job retries it, and a job that fails 5 times stays failed in `shared.job` as the anomaly.

| Question | Partition key | Sort key |
| --- | --- | --- |
| Who received a notification and who did not | `COMMUNITY#<c>#NOTIFICATION#<n>` | `PERSON#<p>#EMAIL` |
| Which notifications a person received (index `by_recipient`) | `PERSON#<p>` | `<at ISO>#<job id>` |

Since M8.6 the keys name the notification and the person (the original design's unit is not in the key, see above). No question is answered by scanning the whole table. DynamoDB has no row-level security, so `received_by(community_id, person_id)` always filters by community: there is no cross-community read of the log without an approved decision (M8).

- The subject is one line (no line break of any kind `str.splitlines` knows) and neither text has control characters other than line breaks and tabs in the body, nor lone surrogates: they are rejected as `InvalidMessage` before any SQL (PostgreSQL's jsonb would reject a NUL with an error that quotes the text).

## Tables (schema `notifications`)

- `send_slot`: `provider` (primary key), `next_at`. Global like the provider's own limit, so it carries no `community_id` and no RLS. The job worker role has no privilege on it.
- `notification`: `id`, `community_id`, `subject`, `body`, `created_at`. `UNIQUE (community_id, id)` for future composite foreign keys; lengths checked by the database too. `ENABLE`+`FORCE` RLS with the approved policy. Append-only: the application role has no `UPDATE` or `DELETE` (revoked by its migration and by `scripts/app-role-grants.sql`). No foreign key to `communities.community`, like `shared.job`. Its text is kept until the retention decision of M10/M11 (ROADMAP, "Retention and audit"; deferred by the author 2026-11-22); until then a deletion request (Ley 1581) is handled by hand by the owner role.

## For other modules (`notifications.api`)

- `notify(session, clock, community_id=, recipients=, subject=, body=)`: queue the notification in the caller's transaction (the session is inside that community); returns the notification id. Raises `InvalidMessage` (subject of one line up to 200 characters, body up to 10,000, at least one recipient).
- `SEND_EMAIL`, `SendEmailHandler`: the job kind and its handler, for the composition root.
- `NoticeOfLeaseEnding`: the reaction to residents' `LeaseEnding`, for `main.subscribe_reactions`.
- `SendInvitationHandler`: the handler of identity's global `INVITATION_EMAIL` job (approved 2026-11-30, M7). The address does not belong to an account yet, so it is not a notification: no `notification` row and no recipient account. It reads the address and the link from `identity.api.InvitationDirectory` at send time, sends with the job id as the idempotency key and a fixed Spanish text (its deadline written in Colombian time, `America/Bogota`, e.g. `4 de marzo de 2026 a las 10:00 (hora de Colombia)`, approved 2026-11-30 until a community has its own time zone; `tzdata` ships the zone so it does not depend on the host), under the same send slots and per-second limit as every email. It writes one delivery log item per attempt under `INVITATION#<id>` / `EMAIL#<job id>` (result only, never the address, name or link; no `recipient` attribute, so `by_recipient` never lists it). A replaced, used or expired invitation sends nothing: the item is `rejected` and the job fails for good.

## Tests (C)

- Interrupted notice: sending fails halfway and resumes; everyone gets 1 notification, nobody gets 2 (`tests/notifications/integration/test_notice_concurrency.py`, two workers at once, attempts that die after sending).
- A notice to 3,000 people without exceeding the email per-second limit (`test_send_slots_concurrency.py`: 3,000 slots reserved by 8 workers at once, all distinct and one interval apart; the provider at its own limit accepts every send even when each arrives up to 100 ms late, which is what the 90 % share buys).
- A job that fails 5 times stays as failed with its error and is not retried again (`test_notice_concurrency.py`).

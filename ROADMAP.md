# Mi Conjunto — Roadmap

The build order of Mi Conjunto: what is done, where we are and what comes next.

A module is built after the modules it depends on (the levels in `tests/test_architecture.py`). The five top-level modules follow the order in which the product describes itself: gatehouse, assemblies, lottery, reservations, service requests. Rule numbers and stories (rule 1, H1…) are the project document's. If the document's phases disagree with this order, the document wins and this file is updated.

## How to use this roadmap

- This is a **planning and status** document, not a substitute for the approved project document or the module's business specification.
- Preserve dependency order enforced by `tests/test_architecture.py`. The approved project document wins if its phases specify a different implementation sequence; reconcile this roadmap after approval.
- Work from the **next** milestone, M12, unless the author explicitly reprioritizes. **Reprioritized by the author (2026-12-22):** the web app's stage 1 (administrator's summary, merged 2026-12-23 in PR #62; its demo walkthrough is still to be done) and stage 2 (Mi unidad) come before M12 is built; the designs of M12 and M13 are written meanwhile (see `web/ROADMAP.md`). Do not start later-module implementation solely because its design is described here.
- Read only the active milestone, its dependencies, its module-level instructions and the relevant project-document rules; do not load all 16 milestones by default.
- Mark a checklist item as complete only after its code and tests have **merged** with `just check` and CI green. Record decisions in the owning module's `CLAUDE.md` and update the appropriate open-decision entry.
- Update `README.md` when a milestone lands, following the checklist below. Never confuse a plan with implemented behavior.

## Definition of ready (before a feature)

Before implementing a new milestone feature, confirm: actor and goal; main/alternate/error flows; roles and permissions; ownership of data; community isolation; allowed states and transitions; time/cutoff semantics; API contract; transaction and concurrency constraints; and concrete acceptance tests. Use existing rules when already approved.

If any decision is absent or contradictory, list options and impacts for the author. **Do not fill business gaps by assumption.** A small independently specified change may proceed while the blocked part remains pending. New agents must observe the same gate.

## Working method

1. Identify the active milestone and its actual prerequisite state.
2. Inspect the owning module's `CLAUDE.md` and the corresponding approved rules/stories in the project document.
3. Resolve blocking decisions before implementation; record the approved outcome.
4. Implement and test a small end-to-end feature slice, including security and concurrency where applicable.
5. Run targeted checks during work and `just check-changed` for the final gate (the tests the change can break and those that depend on them, as the PR runs them; master runs whole after the merge); report genuine results.
6. After merge and green CI, tick progress and synchronize module docs and `README.md`.

## Where we are (last documented: 2026-12-23)

| Milestone | Status |
| --- | --- |
| M0 Repository foundation | Done |
| M1 Persistence, configuration and wiring | Done |
| M2 identity: accounts and login | Done |
| M3 communities: register a community | Done |
| M4 communities: units, coefficients and configuration | Done |
| M5 shared: internal events and job queue | Done |
| M6 notifications: port, email and delivery log | Done |
| M7 identity: invitations and sessions | Done |
| M8 residents: people, units, roles and permissions | Done |
| M9 account_status: outstanding items | Done |
| M10 gatehouse | Done (the full test round of the whole app is tracked on its own, see M10) |
| M11 assemblies | Done (second call, quorum with arrears and C-522 await the lawyer; see the open decisions) |
| M12 lottery | Pending |
| M13 reservations | Pending |
| M14 service_requests | Pending |
| M15 Production readiness | Pending |

CI ran for the first time on GitHub, green, Postgres service included.

## Open decisions

Each one needs the author before its milestone starts.

| Milestone | Decision |
| --- | --- |
| M15 | The real email provider: the only paid service. It must accept an idempotency key (the job id), so a retried job never sends the same email twice (decision of 2026-11-22 on the M5 worker). M6 is built against a simulated provider (approved 2026-11-22); the real adapter is chosen before production. |
| M11 | Lawyer review (2026-11-30): owners in arrears and quorum, second-call meetings (art. 41) and sentence C-522 de 2002 on voting by coefficient (rule 7). Added 2026-12-28: what the simple majority and the 70 % are measured over (arts. 45 and 46), a proxy granted by the administrator, and the vote of someone with no account. Nothing legal in `assemblies/CLAUDE.md` is confirmed until then. |
| M8 | In-app announcements (approved direction, 2026-11-30): a **personal inbox** as one more channel next to email and WhatsApp, because an announcement can go to the whole community, a tower, specific units or specific people. Each recipient gets their own row with a read state. Decided 2026-11-30: only the administrators of each community publish (a new permission held by community administrators); residents only receive. Approved defaults (2026-12-04): visible until the administrator archives it; no email copy; the administrator sees aggregate read counts only; inbox rows kept 1 year. Still pending: the WhatsApp text. Needs M8 for the permission and `residents.api.audience`, which is built with its first caller (M11's notice of meeting, or these announcements if they come first); the announcements themselves are not part of M8. |
| M15 | Hosting: which free tiers run the API, Postgres and DynamoDB. The Postgres provider must let us create the job worker role with `BYPASSRLS` (decision of 2026-11-22 on the M5 queue). |

### Pending work

Postponed tasks and known bugs are tracked in the [GitHub issues](https://github.com/lStiven/conjuntia/issues), which hold their status. Each kind of information has one place:

| What | Where |
| --- | --- |
| A postponed task or a bug that is not fixed at once | An issue |
| Order and status of milestones and web stages | This file and `web/ROADMAP.md` |
| A business rule still undecided | "Open decisions", above |
| A rule or decision already taken | The module's `CLAUDE.md` |
| What each person can do and the test that proves it | `docs/flujos.md` |

How issues are kept:

- **New:** search for an existing one first. An issue is written in Spanish and says what is missing, why it was postponed and what unblocks it.
- **Before any development** (author, 2026-12-30): check whether it belongs to an open issue. If it does, follow that issue and add to it whatever the work grew into; if it does not and the work will not be finished at once, open one.
- **Status** (author, 2026-12-30): an open issue with no status label has not started. `en progreso` goes on when a branch starts on it, `en revisión` replaces it when its pull request opens, and the merge closes it. If the work stops, the label comes off.
- **Progress:** tick its checkboxes when the pull request that resolves them merges. If what unblocks it changes, edit the text.
- **Done:** the pull request that completes it says `Closes #N`, so the merge closes it. One that covers only a part says `Refs #N`.
- **Discarded:** close it as "not planned", with the reason in a comment.
- **Documents** link to the issue and do not repeat its status.
- The repository is public: an issue never holds a security weakness, a legal question, a secret or personal data. Those go to the project owner directly.

### Cross-cutting questions to validate (not approved decisions)

These are review items, **not changes to the accepted scope or milestone order**. Resolve them in the owning module/phase when relevant:

- **Business rules vs configurable policies (M4, M8, M13):** distinguish product invariants, applicable legal requirements and per-community settings before hardcoding limits or eligibility.
- **Tenant isolation (M4 onward):** strategy **approved** (PostgreSQL RLS with `FORCE`, separate owner and application roles, explicit repository filters as a second layer; see `communities/CLAUDE.md`). Still to be proven by tests as it lands: cross-community foreign-key/resource access, unscoped queries, denial responses and pool reuse. Cross-community reads: decided in M8.2b (`shared.api.in_community`, two listed callers; see `residents/CLAUDE.md`).
- **Atomicity and external delivery (M5, M6, M10):** PostgreSQL-to-DynamoDB projection and email delivery require idempotency and recovery. Evaluate which 'exactly once' claims can be guaranteed by the application versus an external provider.
- **Retention and audit (M10, M11):** reconcile immutable audit history with deletion/privacy requirements before choosing data lifecycle behavior. Includes the append-only text of `notifications.notification` (M6), kept until this is decided (author, 2026-11-22).
- **API contract/consumer readiness (each new module):** define permissions, response/errors, retry semantics and OpenAPI examples before integrating a UI. No frontend implementation is implied by this roadmap.
- **Sync database / ASGI execution (next API additions):** follow the established synchronous route pattern; check blocking behavior if introducing `async def` endpoints.
- **Voting eligibility and coefficient snapshots (M11):** validate legal and product-specific eligibility/cutoff rules. The coefficient-copying decision remains explicitly open above.

When the author resolves any item, record the decision where it belongs; do not treat this review list as authorization to alter requirements.

## Definition of done (every milestone)

- `just check` passes: lint, `mypy --strict`, per-module coverage of at least 90 %, `pip-audit`.
- Every rule marked (C) has its concurrency test.
- Relevant access-control, tenant-boundary, state-transition and failure/retry cases are covered with assertions, not coverage percentage alone.
- Every flow of the milestone is in [`docs/flujos.md`](docs/flujos.md) with the test that proves it, or the reason it has none; none says `FALTA`.
- Public endpoints changed by the milestone have documented request/response schemas, permissions and error contracts consistent with OpenAPI.
- Confirmed functional assumptions are traceable to the project document or a recorded approved module decision.
- Migrations are reversible and compatible with the previous version of the code; `tests/test_migrations.py` passes.
- The module's `CLAUDE.md` describes its tables and decisions, and this file is ticked.
- `README.md` tells the truth about the milestone: the module's status in "What it covers", its bullets in "What works today", its rows in "Each rule, held by the database", the "Roadmap" table, the milestone and test-count badges, and the figures in "Quality" with the date they were measured. Nothing planned is described as working.

## README.md synchronization

`README.md` is the repository's public face, so it only changes when something lands. Beyond the end of every milestone, update it when any of these happens:

| When… | Update in `README.md` |
| --- | --- |
| A milestone is done | Badges, "What it covers", "What works today", "Roadmap", "Quality" |
| A rule marked (C) gets its concurrency test | Its row in "Each rule, held by the database" |
| An endpoint is added, changed or removed | "What works today" |
| A dependency or tool enters or leaves the stack | "Stack", the technology badges (three on the first row, four on the second since DynamoDB joined with M6, approved 2026-11-22; the author approved landing the DynamoDB stack changes inside the M6 pull request) and, if it applies, "Running it locally" |
| A `just` recipe or a step of the local setup changes | "Running it locally" |
| An open decision changes the architecture (row-level security, queue worker, hosting) | "Architecture" and its "Why it is built this way" |
| A server to run the API is added | Replace the note in "Running it locally" with the command and the Swagger URL |

The public page (the `/` route of `web/`) repeats the milestone status in "Lo que ya funciona", with the date it was measured, and names the milestone that brings each feature. When a milestone is done, update it in the same change as `README.md`.

## Milestone checklists

The items below are the existing project commitments. New review questions above do not silently modify them.

### M0 Repository foundation (done)

- [x] Modular monolith: 11 modules, each with `api.py`, `domain/`, `application/`, `adapters/`, `routes.py` and its `CLAUDE.md`
- [x] Architecture test: import levels, layers pointing inwards, no system time in the domain
- [x] Tooling: uv with a lock file, ruff, `mypy --strict`, pytest with deprecations as errors, per-module coverage, pip-audit, `just`
- [x] Dev container with Postgres 17 and DynamoDB Local; pre-push hook running `just check`; GitHub Actions workflow
- [x] Claude Code configuration review: root and module `CLAUDE.md` without duplicates or contradictions, hooks completed (guard, ruff after edits, verification on start and stop), subagents `code-reviewer`, `security-reviewer` and `test-runner`, skills rewritten
- [x] Claude Code: hooks (ruff on every edit, verification when Claude stops, guard) and skills (`new-feature`, `concurrency-test`)

### M1 Persistence, configuration and wiring (done)

- [x] SQLAlchemy 2 (synchronous) with psycopg 3; one Postgres schema and one `MetaData` per module; constraint naming convention
- [x] Alembic with reversible migrations; `just migrate`, `just migration`, `just downgrade`
- [x] `DatabaseSettings` and `AuthSettings` with pydantic-settings; secrets as `SecretStr`
- [x] Test database recreated and migrated on every run; models and migrations checked against each other
- [x] `shared`: `Clock` port (`SystemClock`, `ManualClock`), `DomainError`, `DbSession`, `AppClock`
- [x] The app's lifespan builds sessions, clock and identity's services; one session per request
- [x] First CI run with its Postgres service

### M2 identity: accounts and login (done)

- [x] One account per person; unique email in lower case; argon2id; password policy
- [x] `POST /identity/token`: HS256 JWT valid for 15 minutes; `GET /identity/me`
- [x] Login rate limit: 5 failures per email, 20 per IP, 15-minute window, then 429
- [x] Every request reads the account: a disabled account stops at once
- [x] Platform administrator with a validity period; `just create-admin`
- [x] `identity.api`: `CurrentAccountId`, `PlatformAdministratorId`

### M3 communities: register a community (done)

- [x] `Community` with `Nit` (DIAN check digit); unique NIT written with `INSERT ... ON CONFLICT`
- [x] `POST /communities`, platform administrators only: 201, 409 or 422
- [x] Concurrency test: the same NIT registered twice at once

### M4 communities: units, coefficients and configuration (done)

Needs: M3.

- [x] M4.1 Database roles: owner/migration role and `NOSUPERUSER NOBYPASSRLS` application role; second database URL in settings, `.env.example`, compose and CI; the app engine and integration tests run as the application role, while Alembic and test DDL/`TRUNCATE` use the owner. Acceptance: a test proves the application role is neither superuser nor `BYPASSRLS`
- [x] M4.2 Community context in `shared`: per-transaction setting (`set_config(..., true)`, never session-level) set by the route dependency after authentication, re-applied after a mid-request commit. Acceptance: no setting means no rows and no writes; a pool of size 1 with two consecutive transactions never leaks the previous community
- [x] M4.3 RLS meta-test: fails if a table with `community_id` lacks `ENABLE` and `FORCE ROW LEVEL SECURITY` (`pg_class`), so new tables cannot forget the policy
- [x] M4.4 First table with `community_id` (unit) with its policy (`USING` and `WITH CHECK`), `UNIQUE (community_id, tower, number)` and reversible migration. Acceptance: an unfiltered query as community A returns nothing of B; an insert or update with another community's `community_id` is rejected
- [x] Unit (tower, number), unique within its community
- [x] H1: load units from a CSV (tower, number, coefficient), read with generators; coefficients as `Decimal`; any malformed row rejects the whole file
- [x] H1 revision (approved 2026-11-21, design in `communities/CLAUDE.md`): existing units are skipped and reported (with the coefficient difference, if any) instead of rejecting the load; the community's total may stay below 100 % but never exceed it; the answer is a report of created and skipped rows and the resulting total; the `(C)` test is rewritten for the new rule
- [x] Coefficient updates (approved 2026-11-21, design in `communities/CLAUDE.md`): `PATCH .../units` with a CSV (all or nothing, unknown units reject the file) and `PATCH .../units/{unit_id}`; only the coefficient changes; total never above 100 %; every change audited (who, when, previous, new) in a new RLS table; `(C)` tests for a load and an update at once and for two simultaneous raises
- [x] Asking for a unit of another community answers 404, with no hint that it exists; foreign keys to community-scoped tables are composite `(community_id, id)` and uniqueness is scoped by community (global entities carry no `community_id`)
- [x] `communities.api`: the coefficients of a list of units
- [x] Configurable rules with their defaults; every change audited with who, when, previous and new value (rule 16)
- [x] Coefficient tolerance (approved 2026-11-30, design in `communities/CLAUDE.md`): a configurable per-community rule, default 0.05 %, audited; the units load and the coefficient updates accept a total up to 100 % plus the tolerance; six decimals stay. Needs a new rule column, its `CHECK`, a reversible migration and the `(C)` tests of the loads and updates at the new cap
- [ ] Per-community feature switches behind a port — _postponed by the author (2026-11-22) until the project document names the features_
- [x] Reading endpoints: a community and its units
- [x] Tests: a query without a filter returns no data from another community; a rejected load (malformed row, or a total that would exceed 100 %) leaves no unit
- Since M8.3 these endpoints accept community permissions; platform administrators keep access.

### M5 shared: internal events and job queue (done)

Needs: M1. Notifications, invitations, the gate log and the minutes depend on it.

- [x] Jobs tied to a community carry its `community_id`, and the worker sets the community context inside each job's transaction (tenant isolation decision, M4). Claiming across communities (approved 2026-11-22): a job worker role with `BYPASSRLS` whose only privileges are a few columns of `shared.job`; the job runs as the application role inside its community. Global jobs (no community) came with their first use in M7 (approved 2026-11-30, see `shared/CLAUDE.md`; it supersedes the 2026-11-23 idea of a maintenance task of the job runner)
- [x] Internal events: the publisher does not know who reacts; reactions that must be consistent run in the same transaction
- [x] Job queue in a Postgres table, written in the same transaction as the fact
- [x] Worker with `FOR UPDATE SKIP LOCKED`; at most 5 attempts with capped exponential backoff (base 1 minute, factor 2, cap 30 minutes, jitter ±20 %), `Retry-After` respected, permanent errors not retried; then failed, with its error saved (approved 2026-11-22, supersedes Fibonacci)
- [x] The worker runs from an external cron that calls `POST /internal/jobs/run` every minute, protected by its own secret, with a time budget per call (approved 2026-11-22; details in `shared/CLAUDE.md`, cron provider chosen in M15)
- [x] Nothing correct depends on a process being awake (a claimed job reappears when its 5-minute lease ends)
- [x] (C) Two workers never take the same job and never wait on each other
- [x] Pagination helper for list endpoints (approved 2026-11-22: cursor/keyset, `?limit=&cursor=`, `{items, next_cursor}`)

### M6 notifications: port, email and delivery log (done)

Needs: M5. Notifications address persons since M8.6; `residents.api.audience` (a whole community, a tower, units) comes with its first caller, M11.

- [x] One notification port; whoever asks knows neither the channel nor the provider
- [x] Email adapter; simulated providers that misbehave as described in the module's `CLAUDE.md` (the WhatsApp message text moved to "Later" by the author, 2026-11-23)
- [x] Sending only through the queue; after 5 attempts the job stays failed as an anomaly
- [x] Per-provider per-second limit; a notice of meeting is sent in unit order
- [x] Delivery log in DynamoDB with a 90-day TTL, queried without scans
- [x] (C) Interrupted notice: everyone gets 1 notification, nobody gets 2
- [x] (C) A notice to 3,000 people without exceeding the email per-second limit
- [x] (C) A job that fails 5 times stays failed and is not retried

### M7 identity: invitations and sessions (done)

Needs: M5 and M6.

- [x] H2: invitation by email that expires after 72 hours; activating it sets the password (design approved 2026-11-30, in `identity/CLAUDE.md`)
- [x] Refresh tokens, so a session outlives the 15-minute access token: an `httpOnly`, `Secure`, `SameSite` cookie, rotated on every use, with CSRF protection (approved 2026-11-22 for the web app; see `identity/CLAUDE.md`)
- [x] Old `login_attempt` rows (older than 24 hours) deleted through the queue by a recurring global job (approved 2026-11-30, supersedes the maintenance task of 2026-11-23)
- [x] Refresh-token families ended more than 30 days ago deleted (approved 2026-11-23, mechanism 2026-11-30): a recurring global job that runs once a day

### M8 residents: people, units, roles and permissions (done)

Needs: M4, M5 and M7.

**Slices (approved 2026-12-04; designs in `residents/CLAUDE.md` and the modules it names).** The checklist below is the commitment; the slices only order it. Each slice ends with `code-reviewer`, plus `security-reviewer` on 2, 3, 4 and 5, then `just check-changed`.

1. M8.0: `shared.domain.time.end_of_local_day`. The `btree_gist` extension is created by the first migration that needs it (M8.1) and proven by the test run on the dev container's Postgres. Hosting is not part of M8 (the author, 2026-12-04: local first, production later); the host check stays in M15.
2. M8.1 people and units: `person`, `person_unit` with its exclusion constraints, `change_log`, rules 1 and 2, the `max_tenants_per_unit` rule, future lease start, lease extension, the "not renewing" mark, a successor only after it, changing the dates of a tenancy that has not started (lease renewal, approved 2026-12-04), `OwnerRemoved`. The migration history restarts with one initial migration (author, 2026-12-04). No routes and no account linking: both come with M8.2 (approved 2026-12-04, `residents/CLAUDE.md` "M8.1 decisions").
3. M8.2 access: permission catalogue, roles and assignments, `membership` and its RLS exception, `CommunityAccess`, the first-administrator endpoint, the last-administrator guard.
4. M8.3: move M4's endpoints to community permissions (platform administrators keep access); invitations by community administrators.
5. M8.4: request size and time limits (values in `communities/CLAUDE.md`).
6. M8.5 expiry: the `TenancyEnded` job and `residents.api` (`is_owner`, `has_unit_access`, `has_permission`; `audience` moves to M11, its first caller). Includes the 90-day lease notice to owners **and the tenant** (author, 2026-12-08).
7. M8.6: notifications address persons; `GET /me/communities`.

- [x] `person_unit` (person, unit, kind, `valid_from`, `valid_until`) with kinds owner, tenant and household; removing someone closes `valid_until`
- [x] Rule 1: only the administrator registers owners, at most 2 per unit (`SELECT ... FOR UPDATE` on the unit)
- [x] Rule 2: at most 4 household members per unit, owners not counted; a minor has no account
- [x] Roles: names with permissions from the catalogue, permanent or with an expiry date; the community's first administrator
- [x] Route dependency for `/communities/{community_id}/...`: membership and permission checked on every request; an expired permission does not pass even with a valid token
- [x] Request size and time limits, before community administrators reach the units endpoints (added 2026-11-22 from the M4 security reviews): a global limit on body size and upload time (ASGI middleware or proxy; FastAPI reads a JSON body whole before authentication), and a maximum size or row count for the units CSV (`POST` and `PATCH .../units`), whose report grows with the file. The values are approved (2026-12-04, in `communities/CLAUDE.md`): JSON 1 MiB, CSV 2 MiB and 5,000 rows, 30 seconds
- [x] `residents.api`: whether someone owns a unit; whether someone holds a permission in a community
- [x] Rule 3: a tenant's access ends with the lease, together with their household, passes and future reservations; the owner can extend the lease
- [x] Rule 6: revocations and expiries take effect in under 1 minute; shared permission cache, deleted after commit, falls back to the database, never grants by default
- [x] `OwnerRemoved` event
- [x] Decide the cross-community read mechanism (see Open decisions) before implementing it
- [x] Move M4's endpoints from platform administrators to community permissions
- [x] (C) A unit never ends up with 3 owners
- [x] (C) Fifth household member added by both owners at once: there are never 5
- [x] (C) Expired lease: tenant, household and passes stop working in under 1 minute

### M9 account_status: outstanding items (done)

Needs: M4 and M8.

- [x] Outstanding items with kind (administration fee, fine, other), reason, date and validity; closed, never deleted
- [x] H8: mark one unit at a time or upload a CSV
- [x] The source of the account status is a port, with a manual adapter (the accounting service adapter is phase 8 of the project document)
- [x] `account_status.api`: which units of a list were in good standing at a given instant
- [x] Test: a unit that gets into good standing after an instant still shows outstanding items at that instant

### M10 gatehouse (done)

Needs: M6 and M8.

- [x] Visitor QR code: single entry, valid for one day; one entry per QR with a unique constraint and `INSERT ... ON CONFLICT`
- [x] Temporary pass for 1 or 2 days, several entries (rule 4); rate limit per user and per IP when generating passes
- [x] Entry validation in under 300 ms (p95), naming the unit the person is going to; household members enter without authorization
- [x] Packages, with the resident notified through the queue
- [x] Gate log: append-only; pending entry saved in Postgres in the same transaction, moved to DynamoDB by a worker with retries, unique event id, 1-year TTL, queried without scans
- [x] Reaction to `OwnerRemoved`: void the passes and QR codes that person issued, in the same transaction
- [x] Minimum data for visitors and minors, with deletion on request
- [x] (C) The same QR scanned at 2 gates at once lets one person in, once
- [x] (C) A 1-day pass stops working the next day
- [ ] **Full test round of the whole app at the close of M10 (author, 2026-12-08):** end-to-end (e2e) tests of the app, backend and web together, across M0 to M10. It also finishes a check the 2026-12-08 backend review left undone: remove the lock or constraint behind each of these `(C)` tests and confirm the test fails (`test_invitation_concurrency`, `test_sessions_concurrency`, `test_units_load_concurrency`, `test_coefficient_update_concurrency`, `test_tolerance_concurrency`, `test_rules_change_concurrency`, `test_items_isolation_and_concurrency`, `test_notice_concurrency`, `test_send_slots_concurrency`, `test_job_queue_concurrency`). Four others were checked that day (login, last administrator, unit lock, address lock). Issues: #86, #87, #88, #89 and #90.

### M11 assemblies

Needs: M6, M8 and M9.

- [x] Notice of meeting with the minimum days of notice; email plus the WhatsApp message; nobody gets it twice
- [x] Rules in force copied into the assembly when it opens (rule 16)
- [x] An assembly opens only if the community's coefficients total 100 % plus or minus the community's coefficient tolerance, and the administrator confirms every unit is loaded (decision of 2026-11-30, supersedes "exactly 100 %" of 2026-11-21); the quorum is more than half of the coefficients, measured against the real sum loaded (Ley 675 art. 45)
- [x] Attendance, never edited; quorum measured at the start, with each unit counted once (rule 12)
- [x] Proxies: granted and revoked until the assembly opens; limit per person with `SELECT ... FOR UPDATE`; voided on `OwnerRemoved`
- [x] Questions with a simple or qualified majority (70 %); open or secret ballot
- [x] Votes: one per unit per question, weighted by coefficient (rule 7); 201, 200 for an identical retry, 409 for a different vote; never changed; none on a closed question (rule 10)
- [x] Only owners or their proxy holders vote (rule 9); units with outstanding items at the deadline attend but do not vote (rule 8)
- [x] Live quorum and results through polling, in under 2 seconds; official result saved at closing; alert when counted and stored votes differ
- [x] Minutes as a PDF generated through the queue
- [x] The (C) tests in the module's `CLAUDE.md`: triple vote, retried vote, stampede of 1,200 units, unit with outstanding items, rule changed mid-flight, closed question, quorum, proxy limit, interrupted notice

### M12 lottery

Needs: M8, M9 and M11 (the shared notice of meeting).

- [ ] Enrolment of units in good standing at the cutoff time (rule 13), with the administrator's filters, visible and attributed
- [ ] List and filters frozen and published at the cutoff time
- [ ] Verifiable draw: secret's hash published when convened, secret revealed at draw time, deterministic seed and algorithm
- [ ] Runs exactly once (rule 14); waitlist in draw order; the spot belongs to the unit until the next lottery
- [ ] (C) A unit in good standing 5 minutes after the cutoff does not take part
- [ ] (C) Run twice: 1 valid run, and the same result when verified with the published data

### M13 reservations

Needs: M8 and M9.

- [ ] Common areas with their configurable rules (durations, turnaround, monthly quota, good standing, tenants, advance notice, opening hours)
- [ ] Requests by residents; approval or rejection with a reason by the administrator
- [ ] At most one approved reservation per time slot: exclusion constraint over UTC ranges (rule 15); overlapping pending requests rejected and notified on approval
- [ ] (C) 2 administrators approve different requests for the same slot at once: 1 approved
- [ ] (C) Out of 10 requests for the same slot, 1 ends up approved

### M14 service_requests

Needs: M8.

- [ ] States open, in progress, resolved and closed; invalid transitions rejected in the domain
- [ ] History of every change with assignee and date, never edited
- [ ] Visible only to its creator and to staff with the permission; 404 for anyone else

### M15 Production readiness

- [ ] Hosting on free tiers (see Open decisions); secrets per environment
- [ ] CORS: an allowlist of the web app's origins in settings, never `*` (development uses the Vite proxy and needs none)
- [ ] The cron that calls `POST /internal/jobs/run` every minute, and the web app's static hosting
- [ ] Verify the host supports creating PostgreSQL roles and RLS, so the application role can be `NOSUPERUSER NOBYPASSRLS` (required by the tenant isolation decision). Includes `btree_gist` (rule 15, M13) and the job worker role with `BYPASSRLS`. Until then everything is proven locally (author, 2026-12-04)
- [ ] Logs without tokens, passwords, identity documents or secret votes
- [ ] Load tests for the stampede and gate validation targets
- [ ] Backups and a restore drill
- [ ] Security review of the whole API
- [ ] The first release ships with **one initial migration** (author, 2026-12-13): until then nothing is deployed, so the migration history may be consolidated, as it already was in M8.1. From the first release on, "never edit a merged migration" holds with no exception. Because no earlier version ever runs in production, the first release has no old version running next to it, so the version-overlap findings CodeRabbit raised on PR #50 (the role lock moving from one key per role to one per community, and a grant taken without that lock) do not apply to it
- [ ] Deploys after the first release (author, 2026-12-13; tightened the same day at the author's request after CodeRabbit on PR #50 showed that the new version taking the old locks is not enough. It applies to each later change when it is deployed, not to a deploy already under way): a change that alters how concurrent writes are ordered (a different advisory lock key, a lock the old code did not take, a constraint the old code does not expect) is deployed **without overlap**: the old version stops serving writes before the new one starts. Overlap is allowed only when every old writer that may run beside the new version already takes all the locks the new version relies on, in the same fixed order; taking the old version's locks in the new one is not enough, because the old writers still skip the new ones. The deploy procedure states, for each such change, which case applies

### Web app (parallel track)

Needs: M2 for the login; each screen needs its endpoints in `openapi.json`. Rules in `web/CLAUDE.md` (approved 2026-11-22: same repository, React + Vite + TypeScript PWA, TypeScript 7 with type-aware oxlint, session token in memory and refresh cookie).

- [x] W0 Foundation: devcontainer with Node and pnpm; `web/` with the stack and the quality gate (`just web-check`, part of `just check` and of CI); generated API client; routes with the community in the URL; MSW and test setup
- [x] W0 `openapi.json` versioned and checked by a backend test (`just openapi`)
- [ ] W1 Login and the platform administrator's screens for the endpoints that exist (communities, units, coefficients, rules); the refresh cookie arrives with M7. Merged by 2026-12-22: login with the refresh cookie, communities, units, rules and changing one unit's coefficient; still missing: changing coefficients by CSV (`PATCH /units`, issue #75)
- Each later screen lands after its backend milestone, never before its contract is approved. The definition of done applies to every screen, with the frontend gate.
- The screen-by-screen order, what the author can see at each stage and the backend dependencies of each screen are in [`web/ROADMAP.md`](web/ROADMAP.md) (in Spanish, for the author).

## Later

- WhatsApp message text for notifications (moved from M6 by the author, 2026-11-23): waits for the project document's rule
- Accounting service adapter for `account_status` (phase 8 of the project document)
- Telegram and push channels; SMS as an optional channel paid for by the community
- Fixed-block mode for reservations, if a community needs it

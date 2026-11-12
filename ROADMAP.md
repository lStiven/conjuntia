# Roadmap

The build order of Mi Conjunto: what is done, where we are and what comes next.

A module is built after the modules it depends on (the levels in `tests/test_architecture.py`). The five top-level modules follow the order in which the product describes itself: gatehouse, assemblies, lottery, reservations, service requests. Rule numbers and stories (rule 1, H1…) are the project document's. If the document's phases disagree with this order, the document wins and this file is updated.

Tick an item when it is merged with `just check` and CI green. When a decision is taken, record it in the module's `CLAUDE.md` and tick it here.

## Where we are (2026-11-12)

| Milestone | Status |
| --- | --- |
| M0 Repository foundation | Done |
| M1 Persistence, configuration and wiring | Done, except the first CI run |
| M2 identity: accounts and login | Done |
| M3 communities: register a community | Done |
| **M4 communities: units, coefficients and configuration** | **Next** |
| M5 shared: internal events and job queue | Pending |
| M6 notifications: port, email and delivery log | Pending |
| M7 identity: invitations and sessions | Pending |
| M8 residents: people, units, roles and permissions | Pending |
| M9 account_status: outstanding items | Pending |
| M10 gatehouse | Pending |
| M11 assemblies | Pending |
| M12 lottery | Pending |
| M13 reservations | Pending |
| M14 service_requests | Pending |
| M15 Production readiness | Pending |

Before starting M4: add the GitHub remote and push, so CI runs for the first time (it has never run, and its Postgres service is untested).

## Open decisions

Each one needs the author before its milestone starts.

| Milestone | Decision |
| --- | --- |
| M4 | How "every query is scoped to one community, even if the filter is forgotten" is enforced, for example Postgres row-level security keyed by a per-transaction setting. It applies to every table from M4 on. |
| M5 | How the queue worker runs on a free tier where the instance may be asleep: a separate process, a scheduled call to an endpoint, or both. |
| M6 | The email provider: the only paid service. |
| M8 | Where the permission cache shared by every instance lives on a free tier. |
| M11 | Whether a unit's coefficient is copied into the assembly when the unit registers attendance, so later changes do not alter the event (as rule 16 does for rules). |
| M12 | Where the notice of meeting that assemblies and lotteries share lives: `lottery` cannot import from `assemblies`. |
| M15 | Hosting: which free tiers run the API, Postgres and DynamoDB. |

## Definition of done (every milestone)

- `just check` passes: lint, `mypy --strict`, per-module coverage of at least 90 %, `pip-audit`.
- Every rule marked (C) has its concurrency test.
- Migrations are reversible and compatible with the previous version of the code; `tests/test_migrations.py` passes.
- The module's `CLAUDE.md` describes its tables and decisions, and this file is ticked.

## M0 Repository foundation (done)

- [x] Modular monolith: 11 modules, each with `api.py`, `domain/`, `application/`, `adapters/`, `routes.py` and its `CLAUDE.md`
- [x] Architecture test: import levels, layers pointing inwards, no system time in the domain
- [x] Tooling: uv with a lock file, ruff, `mypy --strict`, pytest with deprecations as errors, per-module coverage, pip-audit, `just`
- [x] Dev container with Postgres 17 and DynamoDB Local; pre-push hook running `just check`; GitHub Actions workflow
- [x] Claude Code: hooks (ruff on every edit, verification when Claude stops, guard) and skills (`new-feature`, `concurrency-test`)

## M1 Persistence, configuration and wiring (done)

- [x] SQLAlchemy 2 (synchronous) with psycopg 3; one Postgres schema and one `MetaData` per module; constraint naming convention
- [x] Alembic with reversible migrations; `just migrate`, `just migration`, `just downgrade`
- [x] `DatabaseSettings` and `AuthSettings` with pydantic-settings; secrets as `SecretStr`
- [x] Test database recreated and migrated on every run; models and migrations checked against each other
- [x] `shared`: `Clock` port (`SystemClock`, `ManualClock`), `DomainError`, `DbSession`, `AppClock`
- [x] The app's lifespan builds sessions, clock and identity's services; one session per request
- [ ] First CI run with its Postgres service

## M2 identity: accounts and login (done)

- [x] One account per person; unique email in lower case; argon2id; password policy
- [x] `POST /identity/token`: HS256 JWT valid for 15 minutes; `GET /identity/me`
- [x] Login rate limit: 5 failures per email, 20 per IP, 15-minute window, then 429
- [x] Every request reads the account: a disabled account stops at once
- [x] Platform administrator with a validity period; `just create-admin`
- [x] `identity.api`: `CurrentAccountId`, `PlatformAdministratorId`

## M3 communities: register a community (done)

- [x] `Community` with `Nit` (DIAN check digit); unique NIT written with `INSERT ... ON CONFLICT`
- [x] `POST /communities`, platform administrators only: 201, 409 or 422
- [x] Concurrency test: the same NIT registered twice at once

## M4 communities: units, coefficients and configuration (next)

Needs: M3.

- [ ] Decide how queries are scoped to one community (see Open decisions)
- [ ] Unit (tower, number), unique within its community
- [ ] H1: load units from a CSV (tower, number, coefficient), read with generators; coefficients as `Decimal` must add up to exactly 100 %, otherwise nothing is created
- [ ] Asking for a unit of another community answers 404, with no hint that it exists
- [ ] `communities.api`: the coefficients of a list of units
- [ ] Configurable rules with their defaults; every change audited with who, when, previous and new value (rule 16)
- [ ] Per-community feature switches behind a port
- [ ] Reading endpoints: a community and its units
- [ ] Tests: a query without a filter returns no data from another community; a load that does not add up to 100 % leaves no unit
- Until M8 brings community roles, these endpoints accept platform administrators only.

## M5 shared: internal events and job queue

Needs: M1. Notifications, invitations, the gate log and the minutes depend on it.

- [ ] Internal events: the publisher does not know who reacts; reactions that must be consistent run in the same transaction
- [ ] Job queue in a Postgres table, written in the same transaction as the fact
- [ ] Worker with `FOR UPDATE SKIP LOCKED`; at most 5 attempts with Fibonacci backoff (1, 1, 2, 3, 5 minutes); then failed, with its error saved
- [ ] Nothing correct depends on a process being awake
- [ ] (C) Two workers never take the same job and never wait on each other
- [ ] Pagination helper for list endpoints

## M6 notifications: port, email and delivery log

Needs: M5. Sending to a whole community waits for M8.

- [ ] One notification port; whoever asks knows neither the channel nor the provider
- [ ] Email adapter and the WhatsApp message text; simulated providers that misbehave as described in the module's `CLAUDE.md`
- [ ] Sending only through the queue; after 5 attempts the job stays failed as an anomaly
- [ ] Per-provider per-second limit; a notice of meeting is sent in unit order
- [ ] Delivery log in DynamoDB with a 90-day TTL, queried without scans
- [ ] (C) Interrupted notice: everyone gets 1 notification, nobody gets 2
- [ ] (C) A notice to 3,000 people without exceeding the email per-second limit
- [ ] (C) A job that fails 5 times stays failed and is not retried

## M7 identity: invitations and sessions

Needs: M5 and M6.

- [ ] H2: invitation by email that expires after 72 hours; activating it sets the password
- [ ] Refresh tokens, so a session outlives the 15-minute access token
- [ ] Old `login_attempt` rows deleted through the queue

## M8 residents: people, units, roles and permissions

Needs: M4, M5 and M7.

- [ ] `person_unit` (person, unit, kind, `valid_from`, `valid_until`) with kinds owner, tenant and household; removing someone closes `valid_until`
- [ ] Rule 1: only the administrator registers owners, at most 2 per unit (`SELECT ... FOR UPDATE` on the unit)
- [ ] Rule 2: at most 4 household members per unit, owners not counted; a minor has no account
- [ ] Roles: names with permissions from the catalogue, permanent or with an expiry date; the community's first administrator
- [ ] Route dependency for `/communities/{community_id}/...`: membership and permission checked on every request; an expired permission does not pass even with a valid token
- [ ] `residents.api`: whether someone owns a unit; whether someone holds a permission in a community
- [ ] Rule 3: a tenant's access ends with the lease, together with their household, passes and future reservations; the owner can extend the lease
- [ ] Rule 6: revocations and expiries take effect in under 1 minute; shared permission cache, deleted after commit, falls back to the database, never grants by default
- [ ] `OwnerRemoved` event
- [ ] Move M4's endpoints from platform administrators to community permissions
- [ ] (C) A unit never ends up with 3 owners
- [ ] (C) Fifth household member added by both owners at once: there are never 5
- [ ] (C) Expired lease: tenant, household and passes stop working in under 1 minute

## M9 account_status: outstanding items

Needs: M4 and M8.

- [ ] Outstanding items with kind (administration fee, fine, other), reason, date and validity; closed, never deleted
- [ ] H8: mark one unit at a time or upload a CSV
- [ ] The source of the account status is a port, with a manual adapter (the accounting service adapter is phase 8 of the project document)
- [ ] `account_status.api`: which units of a list were in good standing at a given instant
- [ ] Test: a unit that gets into good standing after an instant still shows outstanding items at that instant

## M10 gatehouse

Needs: M6 and M8.

- [ ] Visitor QR code: single entry, valid for one day; one entry per QR with a unique constraint and `INSERT ... ON CONFLICT`
- [ ] Temporary pass for 1 or 2 days, several entries (rule 4); rate limit per user and per IP when generating passes
- [ ] Entry validation in under 300 ms (p95), naming the unit the person is going to; household members enter without authorization
- [ ] Packages, with the resident notified through the queue
- [ ] Gate log: append-only; pending entry saved in Postgres in the same transaction, moved to DynamoDB by a worker with retries, unique event id, 1-year TTL, queried without scans
- [ ] Reaction to `OwnerRemoved`: void the passes and QR codes that person issued, in the same transaction
- [ ] Minimum data for visitors and minors, with deletion on request
- [ ] (C) The same QR scanned at 2 gates at once lets one person in, once
- [ ] (C) A 1-day pass stops working the next day

## M11 assemblies

Needs: M6, M8 and M9.

- [ ] Notice of meeting with the minimum days of notice; email plus the WhatsApp message; nobody gets it twice
- [ ] Rules in force copied into the assembly when it opens (rule 16)
- [ ] Attendance, never edited; quorum measured at the start, with each unit counted once (rule 12)
- [ ] Proxies: granted and revoked until the assembly opens; limit per person with `SELECT ... FOR UPDATE`; voided on `OwnerRemoved`
- [ ] Questions with a simple or qualified majority (70 %); open or secret ballot
- [ ] Votes: one per unit per question, weighted by coefficient (rule 7); 201, 200 for an identical retry, 409 for a different vote; never changed; none on a closed question (rule 10)
- [ ] Only owners or their proxy holders vote (rule 9); units with outstanding items at the deadline attend but do not vote (rule 8)
- [ ] Live quorum and results through polling, in under 2 seconds; official result saved at closing; alert when counted and stored votes differ
- [ ] Minutes as a PDF generated through the queue
- [ ] The (C) tests in the module's `CLAUDE.md`: triple vote, retried vote, stampede of 1,200 units, unit with outstanding items, rule changed mid-flight, closed question, quorum, proxy limit, interrupted notice

## M12 lottery

Needs: M8, M9 and M11 (the shared notice of meeting).

- [ ] Enrolment of units in good standing at the cutoff time (rule 13), with the administrator's filters, visible and attributed
- [ ] List and filters frozen and published at the cutoff time
- [ ] Verifiable draw: secret's hash published when convened, secret revealed at draw time, deterministic seed and algorithm
- [ ] Runs exactly once (rule 14); waitlist in draw order; the spot belongs to the unit until the next lottery
- [ ] (C) A unit in good standing 5 minutes after the cutoff does not take part
- [ ] (C) Run twice: 1 valid run, and the same result when verified with the published data

## M13 reservations

Needs: M8 and M9.

- [ ] Common areas with their configurable rules (durations, turnaround, monthly quota, good standing, tenants, advance notice, opening hours)
- [ ] Requests by residents; approval or rejection with a reason by the administrator
- [ ] At most one approved reservation per time slot: exclusion constraint over UTC ranges (rule 15); overlapping pending requests rejected and notified on approval
- [ ] (C) 2 administrators approve different requests for the same slot at once: 1 approved
- [ ] (C) Out of 10 requests for the same slot, 1 ends up approved

## M14 service_requests

Needs: M8.

- [ ] States open, in progress, resolved and closed; invalid transitions rejected in the domain
- [ ] History of every change with assignee and date, never edited
- [ ] Visible only to its creator and to staff with the permission; 404 for anyone else

## M15 Production readiness

- [ ] Hosting on free tiers (see Open decisions); secrets per environment
- [ ] Logs without tokens, passwords, identity documents or secret votes
- [ ] Load tests for the stampede and gate validation targets
- [ ] Backups and a restore drill
- [ ] Security review of the whole API

## Later

- Accounting service adapter for `account_status` (phase 8 of the project document)
- Telegram and push channels; SMS as an optional channel paid for by the community
- Fixed-block mode for reservations, if a community needs it

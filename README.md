<div align="center">

# Mi Conjunto

### One platform to run a Colombian residential community: residents, gate, assemblies, reservations and requests, without the WhatsApp chaos.

<a href="#the-problem"><img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=500&size=18&duration=2800&pause=900&color=0EA5E9&center=true&vCenter=true&width=650&lines=Residents%2C+units+and+roles+in+one+place.;One+entry+per+QR%2C+even+at+two+gates+at+once.;One+approved+reservation+per+time+slot.;Assemblies+with+one+vote+per+unit%2C+weighted+by+coefficient." alt="Residents, units and roles in one place. One entry per QR, even at two gates at once. One approved reservation per time slot. Assemblies with one vote per unit, weighted by coefficient."/></a>

<br/>

[![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](#stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](#stack)
[![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](#stack)
<br/>
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy_2-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)](#stack)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL_17-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](#stack)
[![DynamoDB](https://img.shields.io/badge/DynamoDB-4053D6?style=for-the-badge&logo=amazondynamodb&logoColor=white)](#stack)
[![uv](https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=astral&logoColor=white)](#running-it-locally)

[![CI](https://img.shields.io/github/actions/workflow/status/lStiven/conjuntia/ci.yml?branch=master&style=flat-square&label=CI&logo=githubactions&logoColor=white)](https://github.com/lStiven/conjuntia/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-1294-2ea44f?style=flat-square)](#quality)
[![Coverage](https://img.shields.io/badge/coverage-%E2%89%A590%25_per_module-2ea44f?style=flat-square)](#quality)
[![mypy](https://img.shields.io/badge/mypy-strict-2ea44f?style=flat-square)](#quality)
<br/>
[![Architecture](https://img.shields.io/badge/architecture-modular_monolith_·_11_modules-0EA5E9?style=flat-square)](#architecture)
[![Milestones](https://img.shields.io/badge/roadmap-12_of_16_milestones-0EA5E9?style=flat-square)](ROADMAP.md)

[**The problem**](#the-problem) · [**Architecture**](#architecture) · [**What works today**](#what-works-today) · [**Running it locally**](#running-it-locally) · [**Roadmap**](#roadmap)

</div>

---

> [!NOTE]
> **A backend under construction**, built in the open as practice and interview
> preparation. Milestones M0 to M11 are done: the foundation, persistence,
> accounts, login and sessions, invitations, communities with their units and
> rules, the job queue, email notifications, people with their roles and
> permissions, each unit's outstanding items, the gatehouse (visitor QR codes,
> temporary passes, packages and the gate log), and assemblies (notice,
> attendance, proxies, weighted votes and minutes). Everything else in this file
> is marked as planned. Mi Conjunto **handles no money** and is designed to run
> on free tiers, with one exception: sending email.

## The problem

A *conjunto residencial* runs on a WhatsApp group, a paper notebook at the
gatehouse, a spreadsheet of who owns what and who owes what, and an annual
assembly counted by hand. The administrator is the glue between all of them,
and the residents never quite know where to ask for something or whether it was
done.

That works until it matters: a visitor who must be let in (once) at 11 p.m., a
package nobody remembers receiving, two families who booked the same common area
for the same Saturday, a repair request that got lost in the group chat, a vote
where each unit weighs its **coefficient**, a parking lottery whose list changed
after the cutoff.

## What Mi Conjunto is

Mi Conjunto is the **administration platform of a residential community**. It is
not a voting app: assemblies are one of its areas, next to everything else the
administrator and the residents do every week.

- **For the administrator**: one place to register the community, its units and
  coefficients, who lives in each unit, who is in good standing, which requests
  are open and what happened at the gate.
- **For owners and tenants**: invite household members, issue visitor passes,
  book a common area, send a request, receive notices, and take part in
  assemblies and lotteries.
- **For the gatehouse**: validate an entry and register a package in seconds,
  with a log nobody can edit.
- **For the platform**: many communities on the same system, each walled off
  from the others.

Each rule becomes something the system **guarantees**, not something someone
has to remember. Every community lives behind its own path, every request checks
membership and permission again, and every rule that could break under two
simultaneous requests is held by the database, not by an `if`.

## What it covers

Eleven modules grouped by what they are for. Votes and the lottery are two of
the five product areas, not the whole product.

| Area | Module | Its job | Status |
| :--- | :--- | :--- | :--- |
| **Foundation** | **identity** | One account per person, login, sessions, platform administrators | ✅ Accounts and login, refresh-token sessions, invitations by email |
| | **communities** | Communities, units and coefficients, configurable rules, feature switches | ✅ Register a community, units and coefficients, configurable rules · ⏳ feature switches |
| | **residents** | Owners, tenants and household members of each unit; roles and permissions | ✅ People and relations, roles and permissions, lease expiry, `GET /me/communities` |
| | **account_status** | Outstanding items per unit: who is in good standing at a given instant | ✅ Outstanding items, CSV open and close with idempotency keys, standing at an instant |
| | **notifications** | One port for every channel; email and the delivery log | ✅ Port, email through the queue, per-second limit and delivery log · ⏳ WhatsApp, Telegram, push; a real email provider (M15) |
| | **shared** | Clock, errors, database session, community isolation, internal events and the job queue | ✅ Clock, session, community context, internal events, job queue and pagination |
| **Access and security** | **gatehouse** | Visitor QR codes, temporary passes, packages and the gate log | ✅ QR codes, temporary passes, entries and exits, packages, gate log in DynamoDB, erasure on request |
| **Community life** | **reservations** | Common areas, time slots and administrator approval | ⏳ |
| | **service_requests** | Requests from residents, their states and history | ⏳ |
| **Decisions** | **assemblies** | Notice of meeting, attendance and quorum, proxies, votes weighted by coefficient, minutes | ✅ Notice, opening with copied rules and coefficients, attendance by rotating code, proxies, questions with quorum, open and secret votes, live and official results, closing, minutes as a PDF through the queue |
| | **lottery** | Parking-spot lottery with a cutoff time and a verifiable draw | ⏳ |

<sub>✅ done · 🔜 next · ⏳ planned. The build order is in [ROADMAP.md](ROADMAP.md).</sub>

## Architecture

A **modular monolith**: one FastAPI app, eleven modules, and a dependency
direction that a test enforces. A module talks to another one only through its
`api.py`; it never touches its tables, models or adapters.

```mermaid
flowchart TB
    subgraph L5["Product modules"]
        direction LR
        gatehouse ~~~ assemblies ~~~ lottery ~~~ reservations ~~~ service_requests
    end
    subgraph L4[" "]
        direction LR
        account_status ~~~ notifications
    end
    L5 --> L4 --> residents --> communities --> identity --> shared
```

<sub>Arrows point to what a module may import. Nothing points back up, so there are no cycles. `tests/test_architecture.py` reads every import and fails the build if one breaks the rule.</sub>

Inside every module the layers point inwards:

```text
<module>/
  api.py          the only thing other modules may import
  domain/         entities and rules: no SQL, no HTTP, no frameworks, no system time
  application/    use cases and their ports (typing.Protocol)
  adapters/       Postgres, DynamoDB, HTTP, external providers
  routes.py       the module's FastAPI endpoints
  CLAUDE.md       the module's rules, tables and decisions
```

<details>
<summary><b>Why it is built this way</b></summary>
<br/>

- **A monolith, but with walls.** One deploy and one database fit a free tier;
  the import rules keep the modules separable if one ever needs to leave.
- **Ask or announce.** When a module needs an answer to decide, it calls the
  other module's `api.py`. When something happened and others must react, it
  publishes an internal event and does not know who listens.
- **The fact and its pending work in one transaction.** A vote and its
  notification, an entry and its gate log line: saved together, then a worker
  does the slow part. The queue is a Postgres table read with
  `FOR UPDATE SKIP LOCKED`, at most 5 attempts with capped exponential backoff
  (about 1, 2, 4 and 8 minutes).
- **The domain never asks for the time.** It receives a `Clock` port, so a
  test can stand one second before a cutoff time. Everything is stored in UTC.
- **The community comes from the path, not the token.** The JWT only says who
  you are; `/communities/{community_id}/...` says where, and membership and
  permission are checked on every request. An expired permission does not pass
  with a valid token.
- **Each community is walled off by PostgreSQL itself.** Every table with a
  `community_id` has row-level security (`ENABLE` and `FORCE`), the API connects
  as a role that cannot bypass it, and a test fails if a new table forgets it.
  Repositories filter by community too, and another community's unit answers
  `404` exactly like a missing one.
- **Coefficients are never `float`.** `Decimal` or integers, because a unit's
  weight in a vote cannot lose a decimal.
- **History is never deleted.** Removing someone closes their relationship with
  a `valid_until` date.
- **One Postgres schema per module.** `communities.community`,
  `identity.account`: who owns a table is visible in its name.

</details>

### Each rule, held by the database

The rules that can break when two requests arrive at the same instant are not
guarded by application code alone. Each one has the database mechanism that
makes it hold, and a test that fires the requests concurrently.

| The rule says… | It is held by… | Status |
| :--- | :--- | :--- |
| A NIT registers a single community | Unique constraint and `INSERT ... ON CONFLICT DO NOTHING` | ✅ with its concurrency test |
| An email opens a single account | Unique constraint on the lower-cased email | ✅ |
| A community's coefficients never total more than 100 %, even with loads and updates at once | `SELECT ... FOR UPDATE` on the community row before reading the total | ✅ with its concurrency tests |
| Simultaneous rule changes run one after the other, and each audit record holds the value really in force before it | `INSERT ... ON CONFLICT DO NOTHING`, then `SELECT ... FOR UPDATE` on the rules row | ✅ with its concurrency test |
| One entry per QR, even scanned at two gates at once | Unique constraint and `INSERT ... ON CONFLICT` | ✅ with its concurrency test |
| One vote per unit per question | Unique constraint and `INSERT ... ON CONFLICT` | ✅ with its concurrency tests |
| At most 2 owners and 4 household members per unit | `SELECT ... FOR UPDATE` on the unit row plus exclusion constraints | ✅ with its concurrency tests |
| The community always keeps one administrator | Advisory lock on the role before counting | ✅ with its concurrency test |
| The proxy limit | `SELECT ... FOR NO KEY UPDATE` on the holder's person row before counting | ✅ with its concurrency tests |
| No two approved reservations overlap | Exclusion constraint over UTC time ranges | ⏳ |
| One open invitation per address; simultaneous activations of one invitation have a single winner | Partial unique index plus an advisory lock on the address; a conditional `UPDATE ... RETURNING` | ✅ with its concurrency tests |
| A rotated refresh token reused after its 30-second grace ends the whole session, even while its owner refreshes at that instant; within the grace, two refreshes of one token get two distinct tokens | One lock per session (`FOR UPDATE` on the family's first token) before any token is read | ✅ with its concurrency test |
| Two workers never take the same job, and never wait on each other | `FOR UPDATE SKIP LOCKED` | ✅ with its concurrency tests |
| An interrupted notice reaches everyone once and nobody twice; a job that fails 5 times stays failed | Job id as the provider's idempotency key; one job per recipient; attempt limit in the queue | ✅ with its concurrency tests |
| A notice to 3,000 people never exceeds the email per-second limit | Send slots reserved with one `INSERT ... ON CONFLICT DO UPDATE ... RETURNING` per provider, at 90 % of its limit | ✅ with its concurrency test |
| The lottery runs exactly once | Unique run per lottery, verifiable seed | ⏳ |

## What works today

<details open>
<summary><b>🔐 Accounts and login</b> · <code>identity</code></summary>
<br/>

- **One account per person**, even if they own several units or belong to
  several communities. The email is unique and stored in lower case.
- **Passwords with argon2id**: between 12 and 128 characters, no composition
  rules. A hash made with weaker parameters is upgraded on the next login.
- **`POST /identity/token`** returns an HS256 JWT valid for 15 minutes,
  carrying only who you are: no community, no roles. **`GET /identity/me`**
  answers who the token belongs to.
- **Rate limit on login**: 5 failures per email or 20 per IP in a 15-minute
  window, then `429` with `Retry-After`. A wrong password, an unknown email and
  a disabled account all get the same `401`, and an unknown email still costs an
  argon2 check, so login does not reveal who has an account.
- **Sessions that outlive the token**: login also sets a refresh cookie
  (`httpOnly`, `Secure`, `SameSite=Strict`), and **`POST /identity/refresh`**
  rotates it and answers a new access token. A session ends after 7 days without
  use or 30 days after login. Only the token's SHA-256 is stored. A rotated
  token that is used again after its 30-second grace is taken as stolen and the
  whole session is revoked. Refresh and **`POST /identity/logout`** require a
  custom header and the web app's `Origin` (CSRF).
- **Invitations by email**: **`POST /identity/invitations`** (platform
  administrators only; a community's administrators with `units.manage` invite
  through **`POST /communities/{community_id}/people/{person_id}/invitation`**)
  queues the email in the same transaction;
  the link carries a stateless, HMAC-signed token in the URL fragment, valid for
  72 hours and usable once. **`POST /identity/invitations/activate`** sets the
  password and opens the account. A new invitation retires the open one for that
  address, and replaced, used, expired and unknown invitations all answer the
  same `404`.
- **Every request reads the account**, so a disabled account stops working at
  once, even with a token that has not expired.
- **Platform administrators** with a validity period, created with
  `just create-admin`.

</details>

<details>
<summary><b>🏘️ Communities</b> · <code>communities</code></summary>
<br/>

- **`POST /communities`**, platform administrators only: `201`, `409` for a
  NIT that already exists, `422` for invalid data.
- **The NIT is validated with the DIAN check digit** in the domain and stored
  as `900123456-8`.
- Registering the same NIT twice at the same instant leaves exactly one
  community, proved by a concurrency test.
- **Units from a CSV** (`POST /communities/{id}/units`: tower, number,
  coefficient), read as a stream and never whole in memory. Coefficients are
  `Decimal`. Units that already exist are skipped and reported; a malformed row
  rejects the whole file; the community's total may stay below 100 % but never
  goes above it. The answer reports what was created, what was skipped and the
  resulting total.
- **Coefficient updates** by CSV (`PATCH .../units`, all or nothing) or one
  unit at a time (`PATCH .../units/{unit_id}`), never above 100 % in total, each
  change audited with who, when, the previous and the new value.
- **Reading**: `GET /communities/{id}`, its units and a single unit.
- **Configurable rules** with their defaults (proxies per person, days of
  notice, pass duration, lottery frequency…): `GET` and `PATCH
  /communities/{id}/rules`, every change audited (`GET .../rules/changes`).
- These endpoints accept community permissions; platform administrators
  keep access.

</details>

<details>
<summary><b>🏠 People, roles and permissions</b> · <code>residents</code></summary>
<br/>

- **People and their relation to a unit**: owners (at most 2), tenants (with a
  mandatory end date, at most `max_tenants_per_unit`) and household members
  (at most 4 per unit). Removing someone closes `valid_until`; nothing is
  deleted. Every change is recorded in a change log.
- **Leases**: extend the end date, mark "not renewing", register a successor
  only after that mark, change the dates of a lease that has not started.
  Owners and the tenant get a notice 90 days before it ends.
- **Expiry without a process awake**: a tenant's household ends with the lease,
  and a job closes the relation; access is also computed from the dates at each
  request.
- **Roles and permissions** from a catalogue, with the first administrator
  created by the platform, no self-granting, and a guard that keeps at least one
  administrator. Permissions are re-checked on every request and an expired one
  does not pass even with a valid token.
- **Linking to accounts**: when staff (`units.manage`) or the platform register
  a person at an address with an account, they are linked at once; otherwise
  they are invited and linked on activation. A resident registering someone
  never links or invites (the answer would reveal whether the address has an
  account): the person waits, and staff complete the link with
  `POST /communities/{community_id}/people/{person_id}/invitation`.
- **`GET /me/communities`** lists the communities the account belongs to.

</details>

<details>
<summary><b>📋 Outstanding items</b> · <code>account_status</code></summary>
<br/>

- **No money**: only whether a unit has outstanding items (administration fee,
  fine, other), with a reason and a date. Items are closed, never deleted, and
  the administration sees who opened and who closed each one.
- **The past never changes**: the standing at any instant is answered from
  `valid_from` and `valid_until`, so an item recorded late does not alter an
  earlier answer.
- **One at a time or by CSV**: one file opens items and another closes them,
  all or nothing, with an optional `Idempotency-Key` so a retried upload applies
  once.
- **Residents** see whether their unit is in arrears (kind and date), never the
  reason or an amount.

</details>

<details>
<summary><b>🚪 Gatehouse</b> · <code>gatehouse</code></summary>
<br/>

- **Visitor QR codes**: a resident issues one for a visitor, valid for one day
  and for a single entry. Two gates scanning the same code at the same instant
  let one person in, once. A unit has a cap of active codes, and issuing is
  rate-limited per person and per IP.
- **Temporary passes** of 1 or 2 days with several entries; a pass stops
  working the next day. The exit is always allowed.
- **Entry validation** names the unit the person is going to and never shows a
  resident's data. A household member enters without authorization, and an
  intercom entry is authorised by an owner or tenant of the unit. The p95 of an
  entry is checked under 300 ms against PostgreSQL.
- **Packages**: the gatehouse registers one and the residents are notified
  through the queue; two simultaneous deliveries have a single winner.
- **A gate log nobody edits**: each movement is saved in Postgres in the same
  transaction, shipped to DynamoDB by a worker with retries and a unique event
  id, kept one year and queried by key. A recurring job queues again whatever
  stayed pending.
- **Removing an owner voids what they issued**: `OwnerRemoved` and
  `TenancyEnded` void their QR codes and passes in the same transaction, and the
  gate checks again at the door anyway.
- **Minimum data for visitors**, with erasure on request: name and document are
  erased and the log keeps only an opaque reference.

</details>

<details>
<summary><b>✉️ Notifications</b> · <code>notifications</code></summary>
<br/>

- **One port for every channel**: whoever asks for a notification gives the
  recipients and the message, never the channel or the provider. Today the
  channel is email, sent through a simulated provider that misbehaves like a
  real one (it throttles and sometimes loses mail); the real provider is chosen
  before production.
- **Nothing is sent inside the request**: the text is stored once and one job
  per recipient is queued in the same transaction, in the order given, so a
  notice of meeting goes out in unit order.
- **Nobody gets it twice**: the job id is the provider's idempotency key, so an
  attempt that died after sending never sends again. After 5 attempts a job
  stays failed with its error, for review.
- **The provider's per-second limit holds across workers**, with slots reserved
  in PostgreSQL at 90 % of the limit.
- **Delivery log in DynamoDB**: who received what, through which channel and
  with what result, with no address or text, queried by key (never a scan) and
  deleted after 90 days.

</details>

<details>
<summary><b>🧱 Foundation</b> · <code>shared</code> and the composition root</summary>
<br/>

- **SQLAlchemy 2 (typed, synchronous) with psycopg 3**, one session per
  request shared by the route and its dependencies. A repository never commits;
  the route does, before answering.
- **Alembic with reversible migrations**, compatible with the previous version
  of the code. A test checks that models and migrations agree.
- **Configuration with pydantic-settings**, secrets as `SecretStr`. **The app
  refuses to start without its `JWT_SECRET`**.
- **`Clock` port** with a system clock and a manual clock for tests.
- **Community isolation with row-level security**: the community comes from the
  path and is set per transaction (never per connection), so a pooled
  connection never carries one community into another request. Alembic runs as
  the owner role; the API and the integration tests run as an application role
  without `BYPASSRLS`.
- **Validation errors never echo the input**, so a rejected login body does not
  send the password back. The API contract, `openapi.json`, is versioned and
  checked by a test.
- **Internal events**: the publisher does not know who reacts; a reaction that
  must be consistent runs in the same transaction as the fact.
- **A job queue in PostgreSQL**, written in the same transaction as the fact
  that causes it. An external cron calls `POST /internal/jobs/run` every minute
  with its own secret (never a user's token) and a 20-second budget. Jobs are
  claimed with `FOR UPDATE SKIP LOCKED` by a worker role that sees only a few
  columns of the queue, and run as the application role inside their community.
  At most 5 attempts with capped exponential backoff and jitter, `Retry-After`
  respected, permanent errors not retried; a job whose process died reappears
  when its 5-minute lease ends.
- **Recurring global jobs**: jobs with no community clean up old login attempts
  (hourly) and ended sessions (daily). Each run queues its successor in the same
  transaction, and the job runner restarts a chain that was lost.
- **Cursor pagination** for list endpoints (`?limit=&cursor=`, `{items,
  next_cursor}`), with no page-number jumps and no total count.
- **`GET /health`** answers without touching any database.

</details>

<details>
<summary><b>📣 Notifications</b> · <code>notifications</code></summary>
<br/>

- **One notification port**: whoever asks knows neither the channel nor the
  provider. Nothing is sent inside the request; one job per recipient is saved
  in the same transaction as the fact, and a worker sends it.
- **Email** through a simulated provider that limits sends per second and
  sometimes accepts a send without delivering it. The real provider is chosen
  before production (M15).
- **Never twice**: the job id travels to the provider as its idempotency key, so
  a send interrupted and resumed does not repeat. After 5 attempts a job stays
  failed as an anomaly.
- **Per-second limit** held in PostgreSQL, and a notice of meeting goes out in
  unit order.
- **Delivery log in DynamoDB** with a 90-day TTL, read by key and never by scan;
  it holds neither the address nor the text.
- Notifications are addressed to persons, resolved to their account.
  The WhatsApp message text is postponed until its rule is provided.

</details>

## Stack

| Layer | Technology |
| :--- | :--- |
| **API** | Python 3.12 · FastAPI · Pydantic v2 · pydantic-settings |
| **Security** | argon2-cffi (argon2id) · PyJWT (HS256) |
| **Persistence** | PostgreSQL 17 as the source of truth · SQLAlchemy 2 · psycopg 3 · Alembic · DynamoDB (boto3) for the notification delivery log |
| **Planned** | DynamoDB for the gate log |
| **Quality** | pytest · pytest-cov · mypy `--strict` · ruff · pip-audit |
| **Tooling** | uv with a lock file · just · Docker Compose · Dev Container · GitHub Actions |

## Running it locally

Everything runs inside the **Dev Container**, which starts Postgres 17 and
DynamoDB Local next to it and runs `just setup` (dependencies from the lock
file and the pre-push hook).

```bash
# 1. Open the folder in VS Code and choose "Reopen in Container".
#    .env is created from .env.example the first time.

# 2. Set JWT_SECRET, JOB_RUNNER_SECRET, INVITATION_SECRET and GATEHOUSE_SECRET in .env,
#    each one different (at least 32 characters):
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 3. Prepare everything: dependencies, a check of .env, the database tables, the two
#    DynamoDB Local tables and your first administrator (asks for a password):
just prepare you@example.com "Your Name"
#    Safe to repeat. Run it again, without arguments, after restarting the containers
#    (DynamoDB Local keeps its tables in memory) or pulling changes:
just prepare

# 4. Run the API and the web app, each in its own terminal:
just api-dev   # http://localhost:8000, interactive docs at /docs
just web-dev   # http://localhost:5173, /api is proxied to the API

# 5. Run the tests and every check:
just test
just check
```

`just api-dev` serves the API with `uvicorn` and restarts it on every change under
`src/`. It also runs the queued jobs (the gate log, emails, clean-ups) every 3 seconds, as
the external cron does in production (`just jobs-dev` runs only them).

The tests recreate a `<POSTGRES_DB>_test` database and migrate it on every run,
so they never touch your development data. The API and the integration tests connect as
the `APP_POSTGRES_*` role (DML only, no `BYPASSRLS`); Alembic uses the `POSTGRES_*` owner.
On a Postgres volume created before this role existed, keep your data and run
`docker compose exec postgres /docker-entrypoint-initdb.d/create-app-role.sh` (needs `APP_POSTGRES_*`
in `.env`; recreate the container first so it sees them): it is idempotent and also grants the
role on the existing schemas, tables and sequences. `just --list` shows every recipe.

## From commit to merge

```mermaid
flowchart LR
    edit["Edit"] --> push["git push"]
    push --> hook{"pre-push hook<br/>just check"}
    hook -- fails --> blocked["Push blocked"]
    hook -- passes --> ci{"GitHub Actions<br/>just check + Postgres"}
    ci -- red --> nomerge["No merge"]
    ci -- green --> merge["Merge"]
```

`just check` is the same everywhere: on your machine before the push and in CI
on every push and pull request. `--no-verify` is not used and no check is
disabled to make something pass.

## Quality

| | |
| :--- | :--- |
| **Tests** | 1294, unit tests of the domain with fakes and integration tests against Postgres |
| **Coverage** | At least 90 % **per module**, never as a global average |
| **Typing** | `mypy --strict` with no errors; a `# type: ignore` only with its code and reason |
| **Deprecations** | pytest turns every `DeprecationWarning` into an error |
| **Architecture** | Import levels, inward-pointing layers and no system time in the domain, checked by a test |
| **Concurrency** | Every rule marked (C) in the project document gets a test that fires the requests at once |
| **Dependencies** | Pinned in `uv.lock`; `pip-audit` with no known vulnerabilities |

<sub>Figures measured on 22 December 2026.</sub>

## Roadmap

| Milestone | Status |
| :--- | :--- |
| M0 Repository foundation | ✅ Done |
| M1 Persistence, configuration and wiring | ✅ Done |
| M2 identity: accounts and login | ✅ Done |
| M3 communities: register a community | ✅ Done |
| M4 communities: units, coefficients and configuration | ✅ Done |
| M5 shared: internal events and job queue | ✅ Done |
| M6 notifications: port, email and delivery log | ✅ Done |
| M7 identity: invitations and sessions | ✅ Done |
| M8 residents: people, units, roles and permissions | ✅ Done |
| M9 account_status: outstanding items | ✅ Done |
| M10 gatehouse | ✅ Done |
| M11 assemblies | ✅ Done |
| **M12 lottery** | 🔜 **Next** |
| M13–M14 Reservations, service requests | ⏳ |
| M15 Production readiness | ⏳ |

The detail of each milestone, its open decisions and its definition of done
are in [ROADMAP.md](ROADMAP.md).

## Where to read next

| I want to… | Read |
| :--- | :--- |
| Know the build order and what comes next | [ROADMAP.md](ROADMAP.md) |
| Know the rules every change follows: architecture, data, quality | [CLAUDE.md](CLAUDE.md) |
| Know a module's rules, tables and decisions | `src/mi_conjunto/<module>/CLAUDE.md` |
| See how the import rules are enforced | [tests/test_architecture.py](tests/test_architecture.py) |
| See how the test database is prepared | [tests/conftest.py](tests/conftest.py) |

## The repository

```text
.
├── src/mi_conjunto/
│   ├── main.py            # Composition root: builds the app and mounts every module
│   ├── settings.py        # DatabaseSettings and AuthSettings
│   ├── database.py        # Engine, sessions and every module's tables
│   └── <module>/          # identity · communities · residents · … · shared
├── migrations/            # Alembic, one schema per module
├── tests/                 # <module>/unit, <module>/integration, architecture, migrations
├── scripts/               # Per-module coverage, create a platform administrator
├── .devcontainer/         # Python 3.12 with uv and just, next to Postgres and DynamoDB Local
├── .github/workflows/     # CI: just check against a Postgres service
├── compose.yaml           # Postgres 17 and DynamoDB Local
├── ROADMAP.md             # Build order and open decisions
└── justfile               # Every task: just --list
```

---

<div align="center">
  <sub>Mi Conjunto · the day-to-day running of residential communities in Colombia</sub>
</div>

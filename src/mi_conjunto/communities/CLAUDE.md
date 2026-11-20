# communities

Owns communities, their units and coefficients, the configurable rules and the per-community feature switches.

- **Answers to others:** a unit's coefficient; the current value of a rule; whether a feature is on for a community.
- **May import from:** `identity`, `shared`.
- **Permissions:** `community.configure`, `units.manage`.

## Rules

- Only the platform administrator creates a community and its first administrator.
- H1: units are loaded from a CSV (tower, number, coefficient). Coefficients must add up to exactly 100 %; otherwise the whole load is rejected.
- Coefficients use `Decimal` or integers. Never `float`.
- The CSV is read with generators, never loaded whole into memory.
- Every change to a configurable rule is audited: who, when, previous value and new value (rule 16).
- Changing a rule does not rewrite the past. This module only answers the current value; the module that owns an event copies the rules when it opens it.
- Per-community features are a table of switches behind a port. Turning one on does not force anyone to log in again.
- Asking for a unit of another community answers 404, with no hint that it exists.

## Tenant isolation (approved decision)

- **Mechanism:** PostgreSQL row-level security on every table with `community_id`: `ENABLE` and `FORCE ROW LEVEL SECURITY`, policy with `USING` and `WITH CHECK (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid)`. The `NULLIF` matters: after a previous transaction the setting is `''`, and `''::uuid` would raise. Repositories still filter by community explicitly as a second layer.
- **Context:** set with `set_config('app.community_id', :id, true)` (transaction-local, equivalent to `SET LOCAL`) by the route dependency after authentication. Never a session-level `SET`: the pool reuses connections. With no context, nothing is read or written (fail closed).
- **Roles:** an owner role runs Alembic, test DDL and `TRUNCATE`; a separate application role (`LOGIN NOSUPERUSER NOBYPASSRLS`, DML only) serves requests. Superusers and `BYPASSRLS` roles ignore RLS even with `FORCE`, so integration tests must run as the application role. Roles are cluster-wide and carry a password: they are not created by a migration.
- **Integrity:** foreign keys to community-scoped tables are composite `(community_id, id)`; uniqueness includes `community_id`. RLS does not stop cross-community foreign keys or hide unique-index conflicts, hence these rules. Global entities (accounts, `community` itself) carry no `community_id`.
- **Workers:** a job tied to a community stores its `community_id`; the worker sets the context inside each job's transaction (M5).
- **Known caveat:** under RLS, `SELECT ... FOR UPDATE` locks only visible rows; take it into account in `(C)` tests.
- **Known limits (documented, not mitigated by RLS):**
  - `unit.id` is the global primary key and is always generated server-side; never accept a client-supplied id, or an insert could collide with (and reveal) a row of another community.
  - `CommunityContext` only sets the context. In M8 the permission dependency must compose it with authentication, current membership and the same `Path()` `community_id`, so the context is never set from a community the account does not belong to (noted, not implemented).
  - A background worker (M5) must use one `Session` per job and set the context inside that job's transaction; never share a session across jobs of different communities.
  - Savepoints (`begin_nested`) that change the community are not supported: the setting is transaction-local, so a rolled-back savepoint would not restore it predictably.
  - The `community_id` column must be named exactly in lower case; the meta-test detector looks for that name, so a quoted `"Community_Id"` column would escape it.
  - The meta-test also fails on any view, materialized view or `SECURITY DEFINER` function in a business schema, and on any PERMISSIVE policy that is not the approved expression (textual comparison of `pg_get_expr`, whitespace ignored).
- **Pending (M8):** the mechanism for legitimate cross-community reads ("my communities", platform-administrator operations). Not decided; no exception is implemented before then.
- **Hosting (M15):** the host must support PostgreSQL roles and RLS.
- **Role setup (implemented, M4.1):** `scripts/create-app-role.sh` creates the application role (`ALTER ROLE ... NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE` and password on every run) and then runs `scripts/app-role-grants.sql`, the single source of the privileges (`tests/conftest.py` runs the same file in the recreated test database before migrating). The SQL sets `ALTER DEFAULT PRIVILEGES` for the owner (schemas USAGE, tables DML, sequences), so migrations carry no GRANTs; it also grants on schemas, tables and sequences that already exist, and pre-creates `public.alembic_version` with no privileges for the application role (it must not edit migration state). The password is read by psql from the environment (`\getenv`, psql 15+), never from argv. Compose runs it on a new volume; CI runs it as a step. An existing dev volume keeps its data: `docker compose exec postgres /docker-entrypoint-initdb.d/create-app-role.sh` (idempotent). Settings: `APP_POSTGRES_USER`/`APP_POSTGRES_PASSWORD` or `APP_DATABASE_URL`; it must differ from the owner (`DatabaseSettings` refuses otherwise). `database.create_app_db_engine` serves the API and the `engine` test fixture; `owner_engine` serves Alembic, DDL and `TRUNCATE`.
- **Owner-role exception (to revisit in M8):** `scripts/create_platform_admin.py` connects as the owner role because it is an operator tool run by hand; it never serves requests. Approved only as this explicit exception, until M8 decides cross-community operations.
- **Status:** M4.1 (roles) and M4.2 (transaction context in `shared`, see `shared/CLAUDE.md`) implemented; M4.3 (catalog meta-test `tests/shared/integration/test_rls_meta.py`: every table with `community_id` in any non-system schema needs `relrowsecurity` and `relforcerowsecurity` plus PERMISSIVE policies that match the approved expression in USING and WITH CHECK; views, materialized views and `SECURITY DEFINER` functions are rejected; partitions are checked; the detector is proven against scratch tables) implemented; M4.4 (`communities.unit`, the first table with `community_id`, with its policy `community_isolation`, and `tests/communities/integration/test_unit_isolation.py`) implemented. The rest of M4 (CSV load, rules, switches, endpoints) is `planned`.

## Tables (schema `communities`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `community` | `id` (UUID), `name`, `nit`, `city`, `address`, `created_at` (UTC) | `nit` unique, written with `INSERT ... ON CONFLICT DO NOTHING`; text columns trimmed and not blank |
| `unit` | `id` (UUID), `community_id` (FK to `community.id`, NOT NULL), `tower`, `number`, `coefficient` NUMERIC(9, 6), `created_at` (UTC) | RLS enabled and forced (policy `community_isolation`); `UNIQUE (community_id, tower, number)` and `UNIQUE (community_id, id)` (target of future composite FKs); `tower` and `number` trimmed, `number` not blank; `0 < coefficient <= 100` (percentage) |

- Unit repository (`PostgresUnitRepository`): `add` uses `ON CONFLICT DO NOTHING` on the unique key; `get` and `list` filter by community explicitly on top of RLS. No use cases or routes yet.
- **Approved decisions (author):**
  - Coefficient: `NUMERIC(9, 6)`, a percentage between 0 and 100 (exclusive of 0), handled as `Decimal`; more than six decimals is rejected, never rounded.
  - `tower`: `NOT NULL`; an empty string means a unit that belongs to no tower. Whitespace is normalized (trimmed); uniqueness stays `(community_id, tower, number)`.
  - H1 (CSV load): the sum must be exactly 100 %. Coefficients are never rounded or adjusted to complete the percentage.
- **Pending check before H1 (partly done):** Ley 675 de 2001, arts. 3 and 25-26 (read verbatim from the Bogotá legal portal, not the official PDF), fix no number of decimals and no rounding rule, and do not state that coefficients add up to 100 %; a regulation or decree (e.g. 1060 of 2009) may, and was not checked. So whether six decimals fits real regulations is **unverified**: confirm with sample regulations from real communities before H1. If legitimate data cannot be represented, present alternatives and trade-offs to the author before changing the decision (rejection stays the behavior meanwhile).
- The NIT is stored as `900123456-8`. Its DIAN check digit is validated in the domain (`Nit`).
- `POST /communities` registers one: platform administrators only (`identity.api.PlatformAdministratorId`). 409 for a repeated NIT, 422 for invalid data.

## Default values of the configurable rules

| Rule | Default |
| --- | --- |
| A unit with outstanding items may vote | No |
| Maximum proxies per person | 2 |
| Minimum days of notice for a meeting | 15 |
| Temporary pass duration | 1 day (maximum 2) |
| A tenant may make reservations | Yes |
| A tenant may enter the lottery | No |
| People a tenant may register | 4 |
| Reservations per unit per month | 2 |
| Reserving requires good standing | Yes |
| Lottery frequency | Yearly |

## Tests

- Isolation, run as the application role: a query without a filter returns no data from another community; an insert or update with another community's `community_id` is rejected; with no context set, no rows and no writes.
- Pool reuse: with a pool of size 1, two consecutive transactions for different communities never see each other's context.
- Meta-test: every table with `community_id` has RLS enabled and forced.
- A test that the application role is neither superuser nor `BYPASSRLS`.
- A load whose coefficients do not add up to 100 % leaves no unit created.

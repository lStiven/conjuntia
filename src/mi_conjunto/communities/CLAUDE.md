# communities

Owns communities, their units and coefficients, the configurable rules and the per-community feature switches.

- **Answers to others:** a unit's coefficient; the current value of a rule; whether a feature is on for a community.
- **May import from:** `identity`, `shared`.
- **Permissions:** `community.configure`, `units.manage`.

## Rules

- Only the platform administrator creates a community and its first administrator.
- H1: units are loaded from a CSV (tower, number, coefficient). Units that already exist are skipped and reported; a community's coefficients may total less than 100 % but never more than 100 % plus the community's coefficient tolerance (see Approved decisions, 2026-11-30).
- The CSV is read with generators, never loaded whole into memory.
- Every change to a configurable rule is audited: who, when, previous value and new value (rule 16).
- Changing a rule does not rewrite the past. This module only answers the current value; the module that owns an event copies the rules when it opens it.
- Per-community features are a table of switches behind a port. Turning one on does not force anyone to log in again.
- **Since M8.3 (approved 2026-12-04):** the endpoints require community permissions: `units.manage` for units and coefficients, `community.configure` for rules, the tolerance and features. Platform administrators keep access to all of them (every staff permission, marked in the audit rows), because onboarding loads a community's units before its administrator exists. **Since 2026-12-15 (author):** only while the community has no administrator in force; after that the platform reads, and a change needs a role of its own person in the community (`residents/CLAUDE.md`, "Request pipeline").
- **New rule `max_tenants_per_unit` (approved 2026-12-04):** default 2, range 1 to 6, audited like the others. Read by `residents`.
- **`check_notice_period(now, event_at, rules)`** in `api.py` (approved 2026-12-04, built in M11.1; raises `NoticeTooShort`): a pure function that refuses an event closer than the community's minimum days of notice. `assemblies` and `lottery` both call it, so neither imports the other and no shared module is needed (closes the "shared notice of meeting" decision). `earliest_event_at(now, rules)` (2026-12-29) is the first instant it accepts, for a screen.
- **Request limits (M8, approved 2026-12-04):** a pure ASGI middleware, host-independent, answers `413` as soon as the declared or counted size passes the limit, before FastAPI reads the body. Defaults, settings in `RequestLimitSettings` (`JSON_BODY_MAX_BYTES`, `UNITS_CSV_MAX_BYTES`, `UNITS_CSV_MAX_ROWS`, `BODY_READ_TIMEOUT_SECONDS`): JSON body 1 MiB; the units CSV (`POST` and `PATCH .../units`) 2 MiB; at most 30 seconds to read a body (408 when it takes longer). The row limit is the setting `UNITS_CSV_MAX_ROWS` (default 5,000): the file is refused with 413 at the first row over it and nothing is created. The limit applies to every route with a body, authenticated or not.

## Tenant isolation (approved decision, applies to every module)

The general rules are in the root `CLAUDE.md`. This section records the exact design and its limits.

- **Policy:** `USING` and `WITH CHECK (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid)`. The `NULLIF` matters: after a previous transaction the setting is `''`, and `''::uuid` would raise. With no context, nothing is read or written (fail closed). The meta-test (`tests/shared/integration/test_rls_meta.py`) compares every PERMISSIVE policy textually against this expression (with the single exception below).
- **One exception (approved 2026-11-30, M7):** `shared.job` carries global jobs with `community_id` NULL, so its policy is `community_id IS NOT DISTINCT FROM NULLIF(current_setting('app.community_id', true), '')::uuid`: inside a community only that community's jobs, outside any community only global ones. The meta-test lists it in `EXCEPTIONS`, tied to that table; any other table with this expression still fails. See `shared/CLAUDE.md`.
- **Context:** `set_config('app.community_id', :id, true)` set by the route dependency after authentication (see `shared/CLAUDE.md`). Never a session-level `SET`: the pool reuses connections.
- **Roles:** superusers and `BYPASSRLS` roles ignore RLS even with `FORCE`, so integration tests run as the application role. Roles are cluster-wide and carry a password, so they are not created by a migration.
- **Why the composite keys:** RLS does not stop cross-community foreign keys or hide unique-index conflicts.
- **Known limits (documented, not mitigated by RLS):**
  - Primary keys of community-scoped tables (e.g. `unit.id`) are global and always generated server-side. Never accept a client-supplied id: an insert could collide with, and reveal, a row of another community.
  - Under RLS, `SELECT ... FOR UPDATE` locks only visible rows; take it into account in `(C)` tests.
  - `CommunityContext` only sets the context. In M8 the permission dependency must compose it with authentication, current membership and the same `Path()` `community_id`, so the context is never set for a community the account does not belong to.
  - A worker (M5) stores each job's `community_id`, uses one `Session` per job and sets the context inside that job's transaction; never share a session across jobs of different communities. The job worker role, which claims jobs, is the one `BYPASSRLS` login role; its privileges are limited to a few columns of `shared.job` (approved 2026-11-22, see `shared/CLAUDE.md`).
  - Savepoints (`begin_nested`) that change the community are not supported: a rolled-back savepoint would not restore the transaction-local setting predictably.
  - The column must be named `community_id`, exactly and in lower case; the meta-test looks for that name.
  - The meta-test also fails on any view, materialized view or `SECURITY DEFINER` function in a business schema.
- **Role setup:** `scripts/app-role-grants.sql` is the single source of the application role's privileges (run by `scripts/create-app-role.sh`, by CI and by `tests/conftest.py`). It uses `ALTER DEFAULT PRIVILEGES`, so migrations carry no `GRANT` to the application role; the only privilege statements in migrations are the revokes of append-only tables and of history that is closed, never deleted (`communities.unit`, `residents.person`, `residents.person_unit`, `identity.invitation`), which name no role, and the column grants of `shared.job` to the fixed group role `mi_conjunto_job_worker`, which the same file creates before any migration (see `shared/CLAUDE.md`). One more migration privilege, a technical exception of 2026-12-08: `GRANT DELETE` on `account_status.csv_upload` to the roles that hold `INSERT` on it (migration `b7d2e9a41c63`), because the earlier migration had revoked it from every grantee and the grants script runs before the migrations in CI, so the script alone cannot restore it; the script revokes only `UPDATE` there. The application role has no privileges on `public.alembic_version`. The role's password is read from the environment, never from argv. `scripts/create-app-role.sh` refuses to run unless the owner, application and job worker names are three different roles (none of them the group), and refuses an existing worker role that holds other memberships or direct grants; both login roles are reset to `NOREPLICATION`. `APP_*` settings must differ from the owner's (`DatabaseSettings` refuses otherwise).
- **Owner-role exception (to revisit in M8):** `scripts/create_platform_admin.py` connects as the owner role because it is an operator tool run by hand and never serves requests. Approved only as this explicit exception.
- **Cross-community reads (M8, approved 2026-12-04):** one more named exception to the meta-test, tied to `residents.membership` like `shared.job`: a table of ids only (`account_id`, `community_id`, `person_id`) with the standard policy plus `FOR SELECT USING (account_id = NULLIF(current_setting('app.account_id', true), '')::uuid)`. `app.account_id` is set by the authentication dependency, transaction-local, never session-level. "My communities" reads that table; the route dependency uses it to refuse a community the account does not belong to before setting the community context, which closes the contradiction with the `CommunityContext` limit above. Platform-administrator operations use only global tables (`community`). No `SECURITY DEFINER`, no extra role. Any other cross-community read is a new decision. Rejected: a separate role (second pool and role to provision on a free host) and a `SECURITY DEFINER` function (largest surface, forbidden by the meta-test).
- **`scripts/create_platform_admin.py` keeps its owner-role exception (approved 2026-12-04):** an operator tool run by hand that never serves requests.

## Tables (schema `communities`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `community` | `id` (UUID), `name`, `nit`, `city`, `address`, `created_at` (UTC) | `nit` unique, written with `INSERT ... ON CONFLICT DO NOTHING`; text columns trimmed and not blank |
| `unit` | `id` (UUID), `community_id` (FK to `community.id`, NOT NULL), `tower`, `number`, `coefficient` NUMERIC(9, 6), `created_at` (UTC) | RLS enabled and forced (policy `community_isolation`); `UNIQUE (community_id, tower, number)` and `UNIQUE (community_id, id)` (target of future composite FKs); `tower` and `number` trimmed, `number` not blank; `0 < coefficient <= 100` (percentage); the application role has no `DELETE` (migration and grants script; 2026-12-07): `residents` keeps unit ids without a foreign key and relies on units never disappearing |
| `coefficient_change` | `id` (UUID), `community_id` (FK to `community.id`, NOT NULL), `unit_id`, `previous_coefficient` and `new_coefficient` NUMERIC(9, 6), `changed_by` (account UUID), `by_platform`, `changed_at` (UTC) | Append-only audit, enforced by PostgreSQL: the application role has `SELECT` and `INSERT` only (the migration revokes `UPDATE` and `DELETE` from every role but the owner, and `scripts/app-role-grants.sql` repeats the revoke on every run). RLS enabled and forced (policy `community_isolation`); composite FK `(community_id, unit_id)` to `unit (community_id, id)`; both coefficients `> 0 AND <= 100`; `previous_coefficient <> new_coefficient`; index `(community_id, unit_id)` |
| `community_rules` | `community_id` (PK, FK to the global `community.id`), one typed column per configurable rule: two `boolean`, nine `smallint` (`max_tenants_per_unit` NOT NULL with server default 2, `max_active_visitor_qr_per_unit` with 10, `max_active_passes_per_unit` with 3, and `outstanding_items_deadline_days` with 1 and `assembly_entry_limit_minutes` with 0, all so the previous code keeps working), `lottery_frequency` varchar(20), `coefficient_tolerance` numeric(4,3) NOT NULL with server default 0.050 | RLS enabled and forced (policy `community_isolation`); `CHECK`s repeat every range of "Configurable rules" and the allowed frequencies. No row means every default; the row is written by the first change that changes something |
| `rule_change` | `id` (UUID), `community_id` (FK to the global `community.id`, NOT NULL), `rule`, `previous_value` and `new_value` varchar(20) (`true`/`false`, digits, the frequency or a plain decimal), `changed_by` (account UUID), `by_platform`, `changed_at` (UTC) | Append-only audit (rule 16), enforced like `coefficient_change`: the migration revokes `UPDATE` and `DELETE` from every role but the owner and the grants script repeats it. RLS enabled and forced (policy `community_isolation`); `rule` one of the known names; `previous_value <> new_value`; index `(community_id, changed_at)` |

- **Approved decisions (author):**
  - Coefficient: `NUMERIC(9, 6)`, a percentage between 0 and 100 (exclusive of 0), handled as `Decimal`; more than six decimals is rejected, never rounded.
  - `tower`: `NOT NULL`; an empty string means a unit that belongs to no tower. Whitespace is normalized (trimmed); uniqueness stays `(community_id, tower, number)`.
  - Coefficients are never rounded or adjusted to complete the percentage.
  - (2026-11-22) The coefficient audit cannot be rewritten or deleted by the application role (revoked privileges, not only a repository without update or delete). A future append-only table follows the same pattern: revoke in its migration and in the grants script.
  - (2026-11-22) In JSON bodies a coefficient is a string (`"30.5"`), never a JSON number, like every coefficient the API returns; a number answers 422.
  - (2026-11-22) `coefficient_change.changed_by` is a plain UUID with no foreign key to `identity`: no foreign key crosses module schemas. Accounts are never deleted, so the id stays meaningful.
  - (2026-11-21, supersedes "each load must add up to exactly 100 %") A community's coefficients may total less than 100 % while units are being loaded, never more. Exactly 100 % is required where it matters: before an assembly opens (M11).
  - (2026-11-30, approved by the author, supersedes the line above and the "never more than 100 %" cap) Real regulations round their coefficients, so a community's total often misses 100 % by a little. Each community has a **coefficient tolerance**, a configurable rule (default 0.05 %, audited like every rule; range and decimals in "Configurable rules"). Loading and updating: the total may reach 100 % plus the tolerance, never more. Opening an assembly: the total must be within 100 % plus or minus the tolerance (see `assemblies/CLAUDE.md`). The system mirrors the regulation: a coefficient is never rounded, adjusted or normalized to complete the percentage. Six decimals stay; if a real regulation cannot be represented, present alternatives and trade-offs to the author. The 0.05 % default is the project's choice, not a legal figure.
- **Unverified (check before relying on it):** Ley 675 de 2001, arts. 3 and 25-26, fixes no number of decimals and no rounding rule, and does not say coefficients add up to 100 %; a decree (e.g. 1060 of 2009) may, and was not checked. Whether six decimals fits real regulations is unconfirmed. If legitimate data cannot be represented, present alternatives and trade-offs to the author before changing the decision; meanwhile, rejection stays the behavior. Research of 2026-11-30 (secondary sources and Ministerio de Vivienda concepts 082369 and 035794): the coefficient comes from the private built area of the unit over the total private built area, set in the regulation (art. 26); no source found fixes decimals or a rounding rule; art. 28 lets the assembly correct arithmetic errors in the coefficients with a qualified majority. A lawyer has not confirmed any of this.
- The NIT is stored as `900123456-8`. Its DIAN check digit is validated in the domain (`Nit`).

## Endpoints

`POST /communities` and `GET /communities` are the platform's. `GET /communities/{id}` takes any member of the community; the units endpoints take `units.manage`; the rules endpoints (`rules`, `rules/changes`) take `community.configure`; platform administrators pass all of them while the community has no administrator, and only the reads afterwards (2026-12-15). A non-member answers 404, a member without the permission 403. Audit rows record the acting account (`changed_by`); `coefficient_change` and `rule_change` carry `by_platform` (boolean, default false; approved 2026-12-07), true when a platform administrator acted (`Caller.is_platform`); `GET .../rules/changes` returns it. Rows that existed when the column was added are marked: until M8.3 only platform administrators changed these tables. Its downgrade locks both tables (`SHARE ROW EXCLUSIVE`) and refuses to run while a row is marked, so history is never erased. `residents`' own change log does not carry the mark yet (pending). `GET /communities/{id}` taking any member is a technical choice (2026-12-07): it exposes only what the member's own community already shows them.

**Seam (technical decision, 2026-12-07):** `communities` sits below `residents` and cannot import `CommunityAccess`, so routes declare `Annotated[Caller, community_guard("units.manage")]` (`shared.api`), a placeholder that fails closed; `main.create_app` wires the real check (`residents.api.guard_for`) with `wire_guards` after including the routers. The guard also sets the community context, so the routes no longer use `CommunityContext`.

| Endpoint | Answers |
| --- | --- |
| `POST /communities` | 201; 409 for a repeated NIT; 422 for invalid data |
| `GET /communities` | 200 with `{communities: [...]}` (id, name, nit, city, address, created_at) of every community, ordered by name then id; 403 for any account that is not a platform administrator (the answer `POST /communities` gives), 401 without a session |
| `GET /communities/{community_id}` | 200 or 404 |
| `POST /communities/{community_id}/units` | H1 load, see below |
| `GET /communities/{community_id}/units` | 200 with the community's units; 404 if the community does not exist |
| `GET /communities/{community_id}/units/{unit_id}` | 200; 404 for a missing unit and for another community's unit, with the same body |
| `PATCH /communities/{community_id}/units` | Coefficient update by CSV, see below |
| `PATCH /communities/{community_id}/units/{unit_id}` | Coefficient update of one unit, see below |
| `GET /communities/{community_id}/rules` | 200 with the rules in force; 404 if the community does not exist |
| `PATCH /communities/{community_id}/rules` | Change some rules, see "Configurable rules" |
| `GET /communities/{community_id}/rules/changes` | 200 with every audited change, newest first; 404 if the community does not exist |

**`GET /communities` (technical decision, 2026-12-11):** lists every community for the platform panel's "Conjuntos" section. It reads only the global `communities.community` table (no `community_id`, no RLS), so it falls under the existing "platform-administrator operations use only global tables" decision and adds no cross-community read. Same check and same 403 as `POST /communities`. It carries nothing that lives in a community-scoped table (unit counts, first administrator's state, etc.): that would be a cross-community read and needs the author's decision. The order is PostgreSQL's own for `name` (the database collation decides how case and accents sort), then `id`. Known limit: no pagination, because the platform has few communities; add it before that stops being true.

## Units load (H1)

- Body: raw `text/csv` (any other media type gets 415), UTF-8 with an optional BOM. A `charset` parameter other than `utf-8` (case-insensitive, optionally quoted) also gets 415 `Send text/csv in UTF-8`, before the body is read (approved 2026-11-22: Excel on Windows exports windows-1252, which would otherwise fail later as invalid UTF-8). Every `charset` parameter counts; only the exact name `utf-8` is accepted. No charset means UTF-8. Applies to both units CSV endpoints. The 415 only catches clients that declare a charset: browsers never add one to a file upload, so for the web app the guard stays the 422 `The file is not valid UTF-8` (a pure-ASCII windows-1252 file is identical in UTF-8 and loads correctly).
- The file itself: header `tower,number,coefficient`, one unit per row. Coefficients use a dot as decimal separator; `0,5` is rejected as ambiguous. Error messages never echo cell contents (the skipped-rows report below is the approved exception: it names tower, number and coefficients).
- The body is read as a raw stream, never a typed parameter, so the contract declares it by hand (`openapi_extra`, shared by both units CSV endpoints) as `text/csv` with `format: binary`: the generated web client then sends a `File`/`Blob` unchanged. Plain `type: string` would make it `JSON.stringify` the file.
- Two phases, so a slow upload holds no connection or lock:
  1. `stage_units` reads the stream line by line (`adapters/csv_body.decode_lines`, a wrapper of `shared.adapters.csv_body` since M9.2), validates every row, and spools valid rows with their line numbers to a temporary file (memory up to 1 MiB, then disk). The database is not touched; the route rolls back the cheap precheck (community exists) before streaming.
  2. `LoadUnits` runs one short transaction: `SELECT ... FOR UPDATE` on the community row (a global table, so the lock sees it under RLS) with a 5 s `lock_timeout`, reads the community's units (`coefficients_by_key`), skips the rows whose tower and number already exist, checks the total and inserts the new rows. The route commits once.
- Any malformed row (format, coefficient, range, the same tower and number twice in the file) rejects the whole file, with its errors listed: at most 20, then `truncated: true` and reading stops (approved 2026-11-22 for every units CSV, supersedes "every error listed").
- A row whose tower and number already exist is skipped, never changes the unit, and is reported: `Already exists`, or `Already exists with coefficient X; the file has Y` when they differ (values without trailing zeros).
- The total is the existing units plus the new rows. Above 100 % plus the community's coefficient tolerance nothing is inserted; at or below it, it may stay under 100 %. `total_coefficient` is always given with six decimals, like `unit.coefficient`.
- All or nothing: any rejection raises before the commit, so a rejected load leaves no unit.
- Answers:
  - 201 when at least one unit was created, 200 when every row already existed; body `{units_created, skipped: [{line, tower, number, reason}], total_coefficient}`. The skipped list is complete, never capped (approved 2026-11-22).
  - 409 `{message, total_coefficient}` when the total would exceed 100 % plus the tolerance (approved 2026-11-22: a conflict with the community's current state, not a malformed file).
  - 409 `{message, errors, truncated}` for the same tower and number twice in the file; 409 when another load or coefficient update holds the community lock.
  - 422 `{message, errors, truncated}` for invalid rows, a bad header, no rows, invalid UTF-8 or a line over 1,000 characters.
  - 404 for an unknown community; 400 when the client disconnects mid-body.
  - 413 `{detail}` when the body passes the CSV byte limit (middleware: before the route when the length is declared; while the route streams it when it is not, after the cheap precheck but always before any commit) or the file has more rows than `UNITS_CSV_MAX_ROWS` (read stops at the first one over; nothing is created); 408 when the body takes more than the read timeout. Same answers for `PATCH .../units`.
- `(C)` tests (`tests/communities/integration/test_units_load_concurrency.py`): two simultaneous loads that each fit but together exceed 100 %: one created, one rejected, the stored units are one load's set; the same file loaded twice at once: one creates every unit, the other skips every row.

## Coefficient updates

Only the coefficient changes; tower and number identify the unit (approved 2026-11-21; answers approved 2026-11-22).

- **By CSV, `PATCH /communities/{community_id}/units`:** a `text/csv` body in the load's format, staged the same way (`stage_units`, two phases, no connection or lock held while it streams). Overwrites the coefficient of every listed unit and leaves the others untouched. All or nothing.
  - Malformed rows and repeated tower and number: the load's answers (422 or 409 with `{message, errors, truncated}`, at most 20 errors).
  - A row whose unit does not exist: 422 with the same body, one error per line, at most 20 (`UnknownUnits`).
  - 200 `{units_updated, unchanged: [{line, tower, number}], total_coefficient}`.
- **One unit, `PATCH /communities/{community_id}/units/{unit_id}`:** JSON body `{"coefficient": "1.25"}`. The coefficient is a string of at most 20 characters, like every coefficient the API returns, never a JSON number (approved 2026-11-22); a number, a comma decimal, a value out of range or more than six decimals answer 422 before any lock. Another community's unit answers 404 exactly like a missing one (`Unit not found`); an unknown community answers `Community not found`.
  - 200 `{unit, changed, total_coefficient}`, where `unit` is the unit as `GET` returns it.
- **Both:** the community's total after the change must stay at or below 100 % plus the community's coefficient tolerance, otherwise 409 `{message, total_coefficient}` and nothing changes. A unit whose coefficient does not change is reported as unchanged and not audited. 409 when another operation holds the community lock.
- **Audit:** every change writes one `coefficient_change` row (unit, previous, new, `changed_by` from the authenticated account, `changed_at` from `Clock`) in the same transaction as the update.
- **Concurrency:** the updates lock the community row (`FOR UPDATE`) before reading the total, like the load, so simultaneous operations can never take it above 100 % plus the tolerance. `(C)` tests (`tests/communities/integration/test_coefficient_update_concurrency.py`): a load and an update at once; two single-unit raises at once. Each competitor waits after reading the units until the other has read them too, so without the lock both tests fail deterministically.
- Related open decision (M11): whether an assembly copies the coefficients when it opens, so a later update does not change its votes.

## For other modules (`communities.api`)

- `community_names(session, community_ids)`: the name of each community asked for (the table is global; unknown ids are absent), for `GET /me/communities`.
- `unit_coefficients(session, community_id, unit_ids) -> dict[UnitId, Decimal]`: each requested unit's coefficient (a percentage). Unknown ids and ids of other communities are absent from the answer; callers treat a missing entry as an error, never as 0. The caller's session must already carry the community context.
- `community_rules(session, community_id) -> CommunityRules`: the rules in force (the default for any rule never changed). The module that owns an event copies them when it opens it (rule 16). The caller's session must carry that community's context: when no row is visible and the context is missing or another community's, it raises `RuntimeError` instead of answering the defaults (fail closed).
- `CommunityId`, `UnitId`, `CommunityRules`, `LotteryFrequency`.
- `unit_ids_by_key(session, community_id, keys) -> dict` (M9.2): the unit of each `(tower, number)`, keyed as asked; whitespace ignored; unknown keys absent. `account_status` reads its CSV files with it.
- `unit_coefficient_changes(session, community_id, unit_id) -> list[CoefficientChange]` (2026-12-12): the unit's audited coefficient changes, newest first (`previous`, `new`, `changed_by`, `by_platform`, `changed_at`). `residents` serves them with names at `GET .../units/{unit_id}/coefficient-changes`; the caller's session must carry the community context.
- `unit_labels(session, community_id, unit_ids) -> dict[UnitId, tuple[str, str]]` (M10.1): the `(tower, number)` of each unit asked for; unknown ids are absent. `gatehouse` tells the gate which unit a visitor goes to.
- `community_unit_labels(session, community_id) -> dict[UnitId, tuple[str, str]]` (2026-12-23): the `(tower, number)` of every unit of the community, by tower and number. `gatehouse` serves it to the gate staff, who hold no `units.manage`. The caller's session must carry the community context.
- `community_exists(session, community_id) -> bool` (M8.2c): whether the community exists (the table is global).
- `community_ids(session) -> list[CommunityId]` (M8.2b): every community's id; the table is global, so `residents` walks them to link the persons waiting for an activated address.
- `lock_unit(session, community_id, unit_id) -> bool` (M8.1): `SELECT ... FOR NO KEY UPDATE` on the unit's row, held until the caller's transaction ends, so `residents` counts owners, household and tenants one request at a time. `False` if the unit is not visible in that community (missing or another community's). After 5 seconds of waiting it raises `UnitBusy` (a `DomainError`, answered 409). `NO KEY UPDATE` so other modules' foreign keys to the unit do not wait for it.

## Configurable rules

Typed columns in `community_rules`, one per rule (approved 2026-11-22: a typed table, not key-value). The JSON key, the column and `RuleName` share the name.

| Rule | Key | Default | Allowed |
| --- | --- | --- | --- |
| A unit with outstanding items may vote | `unit_with_outstanding_items_may_vote` | No | true or false |
| Maximum proxies per person | `max_proxies_per_person` | 2 | 0 to 5 |
| Minimum days of notice for a meeting | `min_notice_days` | 15 | 15 to 60 |
| Temporary pass duration (days) | `temporary_pass_days` | 1 | 1 to 2 |
| A tenant may enter the lottery | `tenant_may_enter_lottery` | No | true or false |
| People a tenant may register | `max_people_per_tenant` | 4 | 0 to 4 (never above rule 2) |
| Tenants a unit may have at once | `max_tenants_per_unit` | 2 | 1 to 6 (approved 2026-12-04, M8) |
| Active visitor QR codes per unit (M10, approved 2026-12-08) | `max_active_visitor_qr_per_unit` | 10 | 1 to 50 |
| Active temporary passes per unit (M10, approved 2026-12-08) | `max_active_passes_per_unit` | 3 | 1 to 10 |
| Days before an assembly by which a unit must be in good standing (M11, approved 2026-12-10) | `outstanding_items_deadline_days` | 1 (the day before; at least 1 so the assembly can open the day it is held, author 2026-12-10) | 1 to 30 |
| Minutes after an assembly opens during which attendance may still be registered (M11, approved 2026-12-10) | `assembly_entry_limit_minutes` | 0 (no limit) | 0 to 1440 |
| Lottery frequency | `lottery_frequency` | `yearly` | `quarterly`, `semiannual`, `yearly` |
| Coefficient tolerance (% over 100 the units may total) | `coefficient_tolerance` | 0.050 | 0 to 1, at most three decimals |

- **Approved decisions (author, 2026-11-22):**
  - The ranges and frequencies above. The domain (`domain/rules.py`) validates them and the database repeats them as `CHECK`s.
  - Reservation rules (reservations per unit per month, reserving requires good standing, a tenant may make reservations) belong to each common area, with its own counter, and live in `reservations` (M13), not here.
  - A community with no row follows the defaults. The first change writes the whole row, so the other rules keep the defaults in force at that moment. A `PATCH` that changes nothing writes nothing, not even the row.
  - The audit is one generic append-only table (`rule_change`), one row per rule that changes, values as text.
  - Per-community feature switches are postponed until the project document says which features they are.
- **Coefficient tolerance (approved by the author, 2026-12-03):**
  - Range 0 to 1 %, at most three decimals, default 0.050 %; the column is `numeric(4,3)` with a `CHECK` and a server default, so the previous version of the code keeps working. The 1 % ceiling is the project's choice, not a legal figure, like the default; a lawyer has not confirmed it.
  - Lowering the tolerance below the units' current total is **rejected** with 409 and nothing changes: the total never ends above 100 % plus the tolerance, so the administrator corrects the coefficients first. Relaxing this later (allowing it, or allowing it with a confirmation) is a new decision; the options and trade-offs were presented on 2026-12-03.
  - Superseded (2026-12-04): the refusing downgrades of the tolerance and of `max_tenants_per_unit` (author, 2026-12-03) went away with the migration history, which the author restarted from one initial migration before any production deployment. The principle stays for the next column added to a table with append-only history: its downgrade never deletes that history and refuses to run while rows depend on the column.
  - In `PATCH .../rules` the value is a **string** (a plain decimal with a dot, never a JSON number), like every coefficient in the API.
  - Every change to the rules takes the community lock (`FOR UPDATE`) before the rules lock (see "Concurrency" below), and loads and updates read the tolerance under the same community lock, so no pair of simultaneous operations can leave a total above the limit.
- **`PATCH .../rules`:** JSON with only the rules that change; unknown keys, `null`, an empty body and a value of the wrong type (strict: `"3"`, `3.0` or `true` is not a number, `1` is not a boolean) answer 422, and so does a value out of range, before any lock. All or nothing. 200 `{rules, changed: [rule names]}`; a rule sent with its current value is not listed or audited. 409 when another change to the same community's rules holds the lock for more than 5 s, and also when a load or an update of the units holds the community row for that long (a tolerance change takes that lock; any other audited change waits on it through the audit row's foreign key). Nothing changes and nothing is audited.
- **`lock_timeout` is restored (2026-12-08, technical, after a review finding):** `PostgresCommunityRepository.lock` and `PostgresRulesRepository.lock` set a transaction-local `lock_timeout` for their own wait and give back the transaction's previous value (`set_lock_timeout` and `restore_lock_timeout`, like `PostgresUnitRepository.lock`), so a later wait in the same transaction is not cut short at 5 s and answered as an unmapped `55P03`. Test: `tests/communities/integration/test_lock_timeout_restored.py`.
- **Concurrency:** `ChangeRules` inserts the default row if missing (`INSERT ... ON CONFLICT DO NOTHING`) and locks it (`SELECT ... FOR UPDATE`) before reading, so simultaneous changes run one after the other and each audit record's previous value is the value really in force (`tests/communities/integration/test_rules_change_concurrency.py`, with and without an existing row). **Lock order, one for every change: the community row (`FOR UPDATE`) first, then the rules row.** The rules lock is not independent of the units' lock: the default rules row and every audit row have a foreign key to the community, which needs `FOR KEY SHARE` on it and waits for a load or an update of the units that holds it `FOR UPDATE`. A change that took the rules row first and then waited for the community would deadlock (`40P01`, reported after 1 s, before the 5 s `lock_timeout`) with a tolerance change; taking the community first makes the two kinds of change queue instead. `(C)` test: `test_a_tolerance_change_and_another_rule_at_once_never_deadlock`, with and without an existing row.

## Tests

- Isolation, run as the application role: a query without a filter returns no data from another community; an insert or update with another community's `community_id` is rejected; with no context set, no rows and no writes.
- Pool reuse: with a pool of size 1, two consecutive transactions for different communities never see each other's context.
- Meta-test: every table with `community_id` has RLS enabled and forced.
- A test that the application role is neither superuser nor `BYPASSRLS`.
- A rejected load leaves no unit created: a malformed row and a total that would exceed 100 %.
- A rejected coefficient update changes no unit and writes no audit row: a malformed row, an unknown unit and a total that would exceed 100 %.
- `coefficient_change` is append-only for the application role (update and delete denied, also after re-running the grants script). Isolation, as the application role: no rows of another community, nothing without context, no change for another community's unit (composite foreign key).
- `(C)` (`tests/communities/integration/test_tolerance_concurrency.py`): a load, or a coefficient update, and a lowering of the tolerance at the same instant never leave a total above 100 % plus the tolerance. Lowering the tolerance below the current total answers 409 and changes nothing.
- `community_rules` and `rule_change`: isolation as the application role, the database rejects out-of-range values, `rule_change` is append-only (also after re-running the grants script); a rejected change writes nothing.

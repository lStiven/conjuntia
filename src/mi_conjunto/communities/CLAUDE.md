# communities

Owns communities, their units and coefficients, the configurable rules and the per-community feature switches.

- **Answers to others:** a unit's coefficient; the current value of a rule; whether a feature is on for a community.
- **May import from:** `identity`, `shared`.
- **Permissions:** `community.configure`, `units.manage`.

## Rules

- Only the platform administrator creates a community and its first administrator.
- H1: units are loaded from a CSV (tower, number, coefficient). Units that already exist are skipped and reported; a community's coefficients may total less than 100 % but never more.
- The CSV is read with generators, never loaded whole into memory.
- Every change to a configurable rule is audited: who, when, previous value and new value (rule 16).
- Changing a rule does not rewrite the past. This module only answers the current value; the module that owns an event copies the rules when it opens it.
- Per-community features are a table of switches behind a port. Turning one on does not force anyone to log in again.
- Until M8 brings community roles, this module's endpoints accept platform administrators only.

## Tenant isolation (approved decision, applies to every module)

The general rules are in the root `CLAUDE.md`. This section records the exact design and its limits.

- **Policy:** `USING` and `WITH CHECK (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid)`. The `NULLIF` matters: after a previous transaction the setting is `''`, and `''::uuid` would raise. With no context, nothing is read or written (fail closed). The meta-test (`tests/shared/integration/test_rls_meta.py`) compares every PERMISSIVE policy textually against this expression.
- **Context:** `set_config('app.community_id', :id, true)` set by the route dependency after authentication (see `shared/CLAUDE.md`). Never a session-level `SET`: the pool reuses connections.
- **Roles:** superusers and `BYPASSRLS` roles ignore RLS even with `FORCE`, so integration tests run as the application role. Roles are cluster-wide and carry a password, so they are not created by a migration.
- **Why the composite keys:** RLS does not stop cross-community foreign keys or hide unique-index conflicts.
- **Known limits (documented, not mitigated by RLS):**
  - Primary keys of community-scoped tables (e.g. `unit.id`) are global and always generated server-side. Never accept a client-supplied id: an insert could collide with, and reveal, a row of another community.
  - Under RLS, `SELECT ... FOR UPDATE` locks only visible rows; take it into account in `(C)` tests.
  - `CommunityContext` only sets the context. In M8 the permission dependency must compose it with authentication, current membership and the same `Path()` `community_id`, so the context is never set for a community the account does not belong to.
  - A worker (M5) stores each job's `community_id`, uses one `Session` per job and sets the context inside that job's transaction; never share a session across jobs of different communities.
  - Savepoints (`begin_nested`) that change the community are not supported: a rolled-back savepoint would not restore the transaction-local setting predictably.
  - The column must be named `community_id`, exactly and in lower case; the meta-test looks for that name.
  - The meta-test also fails on any view, materialized view or `SECURITY DEFINER` function in a business schema.
- **Role setup:** `scripts/app-role-grants.sql` is the single source of the application role's privileges (run by `scripts/create-app-role.sh`, by CI and by `tests/conftest.py`). It uses `ALTER DEFAULT PRIVILEGES`, so migrations carry no `GRANT`. The application role has no privileges on `public.alembic_version`. The role's password is read from the environment, never from argv. `APP_*` settings must differ from the owner's (`DatabaseSettings` refuses otherwise).
- **Owner-role exception (to revisit in M8):** `scripts/create_platform_admin.py` connects as the owner role because it is an operator tool run by hand and never serves requests. Approved only as this explicit exception.
- **Pending (M8):** the mechanism for legitimate cross-community reads ("my communities", platform-administrator operations). Not decided; no exception is implemented before then.

## Tables (schema `communities`)

| Table | Columns | Integrity |
| --- | --- | --- |
| `community` | `id` (UUID), `name`, `nit`, `city`, `address`, `created_at` (UTC) | `nit` unique, written with `INSERT ... ON CONFLICT DO NOTHING`; text columns trimmed and not blank |
| `unit` | `id` (UUID), `community_id` (FK to `community.id`, NOT NULL), `tower`, `number`, `coefficient` NUMERIC(9, 6), `created_at` (UTC) | RLS enabled and forced (policy `community_isolation`); `UNIQUE (community_id, tower, number)` and `UNIQUE (community_id, id)` (target of future composite FKs); `tower` and `number` trimmed, `number` not blank; `0 < coefficient <= 100` (percentage) |

- **Approved decisions (author):**
  - Coefficient: `NUMERIC(9, 6)`, a percentage between 0 and 100 (exclusive of 0), handled as `Decimal`; more than six decimals is rejected, never rounded.
  - `tower`: `NOT NULL`; an empty string means a unit that belongs to no tower. Whitespace is normalized (trimmed); uniqueness stays `(community_id, tower, number)`.
  - Coefficients are never rounded or adjusted to complete the percentage.
  - (2026-11-21, supersedes "each load must add up to exactly 100 %") A community's coefficients may total less than 100 % while units are being loaded, never more. Exactly 100 % is required where it matters: before an assembly opens (M11).
- **Unverified (check before relying on it):** Ley 675 de 2001, arts. 3 and 25-26, fixes no number of decimals and no rounding rule, and does not say coefficients add up to 100 %; a decree (e.g. 1060 of 2009) may, and was not checked. Whether six decimals fits real regulations is unconfirmed. If legitimate data cannot be represented, present alternatives and trade-offs to the author before changing the decision; meanwhile, rejection stays the behavior.
- The NIT is stored as `900123456-8`. Its DIAN check digit is validated in the domain (`Nit`).

## Endpoints (platform administrators only until M8)

| Endpoint | Answers |
| --- | --- |
| `POST /communities` | 201; 409 for a repeated NIT; 422 for invalid data |
| `GET /communities/{community_id}` | 200 or 404 |
| `POST /communities/{community_id}/units` | H1 load, see below |
| `GET /communities/{community_id}/units` | 200 with the community's units; 404 if the community does not exist |
| `GET /communities/{community_id}/units/{unit_id}` | 200; 404 for a missing unit and for another community's unit, with the same body |

## Units load (H1)

- Body: raw `text/csv` (any other media type gets 415), UTF-8 with an optional BOM, header `tower,number,coefficient`, one unit per row. Coefficients use a dot as decimal separator; `0,5` is rejected as ambiguous. Error messages never echo cell contents (the skipped-rows report below is the approved exception: it names tower, number and coefficients).
- Two phases, so a slow upload holds no connection or lock:
  1. `stage_units` reads the stream line by line (`adapters/csv_body.decode_lines`), validates every row, and spools valid rows with their line numbers to a temporary file (memory up to 1 MiB, then disk). The database is not touched; the route rolls back the cheap precheck (community exists) before streaming.
  2. `LoadUnits` runs one short transaction: `SELECT ... FOR UPDATE` on the community row (a global table, so the lock sees it under RLS) with a 5 s `lock_timeout`, reads the community's units (`coefficients_by_key`), skips the rows whose tower and number already exist, checks the total and inserts the new rows. The route commits once.
- Any malformed row (format, coefficient, range, the same tower and number twice in the file) rejects the whole file, with its errors listed (at most 20).
- A row whose tower and number already exist is skipped, never changes the unit, and is reported: `Already exists`, or `Already exists with coefficient X; the file has Y` when they differ (values without trailing zeros).
- The total is the existing units plus the new rows. Above 100 % nothing is inserted; at or below it, it may stay under 100 %. `total_coefficient` is always given with six decimals, like `unit.coefficient`.
- All or nothing: any rejection raises before the commit, so a rejected load leaves no unit.
- Answers:
  - 201 when at least one unit was created, 200 when every row already existed; body `{units_created, skipped: [{line, tower, number, reason}], total_coefficient}`. The skipped list is complete, never capped (approved 2026-11-22).
  - 409 `{message, total_coefficient}` when the total would exceed 100 (approved 2026-11-22: a conflict with the community's current state, not a malformed file).
  - 409 `{message, errors, truncated}` for the same tower and number twice in the file; 409 when another load holds the lock.
  - 422 `{message, errors, truncated}` for invalid rows, a bad header, no rows, invalid UTF-8 or a line over 1,000 characters.
  - 404 for an unknown community; 400 when the client disconnects mid-body.
- `(C)` tests (`tests/communities/integration/test_units_load_concurrency.py`): two simultaneous loads that each fit but together exceed 100 %: one created, one rejected, the stored units are one load's set; the same file loaded twice at once: one creates every unit, the other skips every row.

## Coefficient updates: approved design (2026-11-21, not implemented yet)

Only the coefficient changes; tower and number identify the unit.

- `PATCH /communities/{community_id}/units` with a `text/csv` body in the load's format: overwrites the coefficient of every listed unit and leaves the others untouched. All or nothing: a malformed row or a unit that does not exist rejects the whole file, with every problem listed.
- `PATCH /communities/{community_id}/units/{unit_id}` with a JSON body `{coefficient}`: one unit; another community's unit answers 404 like a missing one.
- Both: the community's total after the change must stay at or below 100 %; a unit whose coefficient does not change is reported as unchanged and not audited.
- Every change is audited and never deleted: unit, previous value, new value, who (`account_id`) and when (UTC). New table in this schema with `community_id`, so the full RLS checklist applies, with a composite foreign key `(community_id, unit_id)` to `unit`.
- Concurrency: the updates lock the community row (`FOR UPDATE`) before reading the total, like the load, so simultaneous operations can never take it above 100 %. `(C)` tests: a load and an update at once; two single-unit updates raising coefficients at once.
- Related open decision (M11): whether an assembly copies the coefficients when it opens, so a later update does not change its votes.

## For other modules (`communities.api`)

- `unit_coefficients(session, community_id, unit_ids) -> dict[UnitId, Decimal]`: each requested unit's coefficient (a percentage). Unknown ids and ids of other communities are absent from the answer; callers treat a missing entry as an error, never as 0. The caller's session must already carry the community context.
- `CommunityId`, `UnitId`.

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
- A rejected load leaves no unit created: a malformed row and a total that would exceed 100 %.

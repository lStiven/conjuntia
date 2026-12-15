---
name: new-feature
description: Use when implementing a new use case, endpoint, entity, table or business rule in a Mi Conjunto module (identity, communities, residents, account_status, gatehouse, assemblies, lottery, reservations, service_requests, notifications, shared). Gives the order of work across domain, application, adapters, routes and api.py, how modules talk to each other, the checklist for a new community-scoped table, and which existing code to copy.
---

# New feature in a module

The root `CLAUDE.md` rules apply throughout; this skill adds the procedure.

## Before writing code

1. Find the item in the active milestone of `ROADMAP.md`. If a dependency milestone is not done or one of its open decisions is still open, say so and stop.
2. Read `src/mi_conjunto/<module>/CLAUDE.md` and find the rule you are implementing. If the rule, a permission, a limit or a state transition is not written there or in the roadmap, ask the author before coding.
3. Decide how the module talks to others:
   - it needs an answer to decide → call the other module's `api.py`;
   - something happened and others react → publish an internal event (`shared`, M5);
   - the reaction must be consistent now → same transaction; it can wait → the job queue.
4. Check that the dependency is allowed by `LEVELS` in `tests/test_architecture.py`. Never move a module between levels to make an import fit.

## Order of work, inside out

1. `domain/`: entities, value objects and rules, with unit tests in `tests/<module>/unit/` using fakes.
2. `application/`: the use case and its ports (`typing.Protocol`), tested with fake ports.
3. `adapters/`: rows in `tables.py`, repositories, then `just migration "<message>"`. Read the generated migration, complete what autogenerate misses (RLS, `CHECK` text) and make `downgrade()` undo everything. A new module's `metadata` is registered in `database.METADATA`.
4. `routes.py`: `def` handlers. Map domain errors to status codes; the route commits once before answering.
5. `api.py`: only what other modules need to ask; everything else stays private.
6. `tests/<module>/integration/`: repositories and routes against PostgreSQL. If the rule is in the module's "Tests (C)" section, also use the `concurrency-test` skill.

## Rule → mechanism

| The rule says | Mechanism |
| --- | --- |
| Cannot exist twice | Unique constraint (including `community_id`) and `INSERT ... ON CONFLICT` |
| Depends on counting rows | `SELECT ... FOR UPDATE` on the parent row, then count and insert |
| Ranges must not overlap | Exclusion constraint over UTC ranges |
| Someone is removed | Close the relationship with `valid_until`; never delete history |
| A fact has pending work | Fact and queue row in the same transaction |

## New table with `community_id`

All of these, in the same change:

- [ ] Column named exactly `community_id`; `UNIQUE (community_id, id)` if other tables will reference it; every uniqueness includes `community_id`.
- [ ] Foreign keys to community-scoped tables are composite `(community_id, id)`. Ids are generated server-side, never taken from the client.
- [ ] In the migration: `ENABLE` and `FORCE ROW LEVEL SECURITY` and the `community_isolation` policy with the exact approved expression (copy it from `ISOLATED` in the initial migration, `migrations/versions/*_initial_schema.py`).
- [ ] The repository filters by `community_id` explicitly as well.
- [ ] Routes live under `/communities/{community_id}/...` with `CommunityContext` declared after the authentication dependency. Until M8 that dependency is `PlatformAdministratorId`.
- [ ] Another community's row answers exactly like a missing one (same 404 body).
- [ ] Integration tests as the application role: no data from another community without a filter, writes with another `community_id` rejected, nothing visible without context.

## Code to copy

- Table, migration with RLS and repository: `communities.unit` (`adapters/tables.py`, `adapters/postgres_unit_repository.py`, the RLS and revoke loops of the initial migration).
- Routes with `CommunityContext` and indistinguishable 404s: `communities/routes.py` (`list_units`, `get_unit`).
- Isolation tests: `tests/communities/integration/test_unit_isolation.py`.

## When the slice is done

Follow "Finishing a change" in the root `CLAUDE.md`: the `ub-mode` self-review of your own diff with every finding fixed, `security-reviewer` when the slice touches what that section names, `just check-changed` (the tests the slice can break and those that depend on them), and the module `CLAUDE.md` updated with new tables, `api.py` exports and approved decisions.

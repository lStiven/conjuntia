---
name: new-feature
description: Use when implementing a new use case, endpoint, entity or business rule in a Mi Conjunto module (identity, communities, residents, account_status, gatehouse, assemblies, lottery, reservations, service_requests, notifications, shared). Gives the order of work across domain, application, adapters, routes and api.py, and the project rules each layer must respect.
---

# New feature in a module

The hooks in `.claude/settings.json` already run ruff on every edit and, when you stop,
mypy plus the affected modules' tests and coverage. Do not run those by hand while you
work. This skill is about what to build and in which order.

## 1. Before writing code

1. Find the item in `ROADMAP.md`. If its milestone's dependencies are not done, or one of
   its open decisions is still open, say so before writing code.
2. Read `src/mi_conjunto/<module>/CLAUDE.md`. It overrides the root `CLAUDE.md`; if they
   conflict, say so.
3. Find the rule you are implementing there. If the task contradicts a decision from the
   project document, stop and ask.
4. Decide how the module talks to others:
   - needs an answer to decide → call the other module's `api.py`;
   - something happened and others react → internal event from `shared`;
   - the reaction must be consistent now → same transaction; it can wait → the queue.
5. Check that `LEVELS` in `tests/test_architecture.py` allows the dependency. Never move
   a module between levels to make an import fit without asking.

## 2. Order of work, inside out

| Step | Where | Contents |
| --- | --- | --- |
| 1 | `domain/` | Entities, value objects and rules. Time only through the `Clock` port. `Decimal` or `int` for coefficients and percentages. No FastAPI, SQLAlchemy or boto3. |
| 2 | `tests/<module>/unit/` | Domain tests with fakes and no database, written with step 1. |
| 3 | `application/` | The use case and its ports as `typing.Protocol` (repositories, `Clock`, other modules' `api`, event publisher, queue). |
| 4 | `tests/<module>/unit/` | Use case tests with fake ports. |
| 5 | `adapters/` | `tables.py` (rows in the module's schema) and the repositories that translate rows ↔ entities. Integrity lives in the database (table below). Then `just migration "<msg>"`, review it, and register a new module's `metadata` in `database.METADATA`. Reference: `communities` (`Community`, `CommunityRow`, `PostgresCommunityRepository`). |
| 6 | `routes.py` | Path `/communities/{community_id}/...`. Validate membership and permission on every request; an expired permission does not pass. Take `DbSession`/`AppClock` from `shared.api` and the caller from `identity.api`; `session.commit()` before answering; map domain errors to HTTP codes. Reference: `communities/routes.py`. |
| 7 | `api.py` | Only what other modules need to ask. Everything else stays private. |
| 8 | `tests/<module>/integration/` | Adapter and route tests. |

## 3. Rule → mechanism

| The rule says | Mechanism |
| --- | --- |
| Cannot exist twice | Unique constraint and `INSERT ... ON CONFLICT` |
| Depends on counting rows | `SELECT ... FOR UPDATE` on the parent row, then count and insert |
| Approved reservations do not overlap | Exclusion constraint over ranges |
| Someone is removed | Close the relationship with `valid_until`; never delete rows with history |
| A fact has pending work | Fact and queue row in the same transaction |
| Any query | Scoped to `community_id`, even if the caller forgets the filter |

If the rule appears in the module's "Tests (C)" section, also use the `concurrency-test`
skill.

## 4. Never

- `datetime.now()` or `date.today()` in the domain.
- `float` for coefficients or percentages.
- Identity documents, tokens or a secret vote's option in logs.
- Reading or writing another module's tables.
- A new dependency without proposing it first.

## 5. Finish

1. Per-module coverage must stay at 90 % or above; the Stop hook warns when it drops.
2. Run `just check` once at the end and report the real result, failures included.
3. Tick the items in `ROADMAP.md` and update its "Where we are" table.
4. Explain the why of each non-trivial decision to the user, in Spanish.

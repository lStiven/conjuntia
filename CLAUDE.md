# Mi Conjunto

Modular monolith backend for Colombian residential communities (*conjuntos residenciales*). Python 3.12, FastAPI, SQLAlchemy 2 (sync) + psycopg 3, PostgreSQL 17, managed with `uv` and `just`.

## Commands

- `just check`: the full gate, backend (`just api-check`: lint, `mypy --strict src`, `pyright` over `src`, `tests`, `scripts` and `migrations`, per-module coverage ≥ 90 %, pip-audit) and frontend (`just web-check`). Master runs it, area by area, after every merge that brings code.
- `just check-changed`: the gate for what the branch changed against master, by test impact (decided by the author 2026-12-13). The pre-push hook and every PR in CI run exactly this, so a push and its PR check the same thing: the tests of what the change touches and of whatever depends on it, integration tests included (under `scripts/test-lock.sh`); a change with no code runs no test. After a merge, master runs each area the merge touched whole (`--full`), the safety net for anything a selection misses. `scripts/select_tests.py` holds every rule (its docstring and `RULES` say how each kind of file counts; `python3 scripts/select_tests.py plan "$(git merge-base HEAD origin/master)"` shows the plan) and `scripts/check-changed.sh` runs it:
  - Nothing: documentation and tooling with no code (`*.md`, `docs/`, `.claude/`, `.devcontainer/`, `.githooks/`, the e2e suites, which the gate does not run, `compose.yaml`, `.gitignore`, `.env.example`). Except what a check still sees: a Python file there gets ruff and the type checks (ruff checks every Python file), a file under `web/` (its Markdown, `web/e2e/`, `.prettierignore`, `.gitignore`) the frontend's static checks (Prettier checks every web file not ignored).
  - A file a test reads or runs gets that test (`NAMED_TESTS`): a module's `CLAUDE.md` runs the architecture and permission catalogue tests. The selector's tests check, in their common forms (`Path(__file__).resolve().parents[N] / "..."` in Python, `readFileSync("...")` in the web app, and the catalogue's glob of the module documents), that a change to a file a test reads runs that test, and that every file of the repository has a rule. They run with any change to a backend test, a module's `CLAUDE.md` or `web/vitest.config.ts`; a web test that starts reading a file is caught by master's whole run. Read files with those forms so the check sees them.
  - A backend module (`src/mi_conjunto/<m>/`, `tests/<m>/`): the tests of that module and of every module that depends on it (it imports it, from `src` or from its tests, directly or not; or `main.py` wires its events or jobs to it, since integration tests run the whole app), plus the root guards (architecture, migrations, database roles, and the contract, app and body limits tests, which build the app with every route). Coverage of at least 90 % is measured for the touched modules with every selected test.
  - The whole backend: `shared`, `main.py`, settings, database, `tests/conftest.py`, migrations, `pyproject.toml`, `uv.lock`, the database role scripts, a module that was deleted, a Python file that does not parse.
  - A root test: itself. `scripts/export_openapi.py`: the contract test; `scripts/check_env.py`: its own test (`NAMED_TESTS`). A developer script (`scripts/create_*.py`, `scripts/run_jobs.py`): static checks only. The gate itself (justfile, CI, the selector, the runner, `module_coverage.py`, `test-lock.sh`): the selector's tests and both areas' static checks.
  - The frontend runs only for `web/` or a changed `openapi.json`. A backend change that keeps the contract runs no frontend test: the web app knows the backend only through the contract, and the contract test fails if a route changed without refreshing it. A changed contract runs the frontend tests that use the generated client files it changed (both versions are generated and compared). A `web/src/` file runs the tests that import it (`vitest related`) and those of its whole unit (a feature folder, `src/api`, `src/auth`, `src/components`, `src/routes`), whose coverage is measured. `index.html`: static checks and build. Web dependencies, configuration, test setup, `web/public/` and `web/src/styles/` (tests read their files as text, which `vitest related` cannot follow): the whole frontend.
  - An unknown file: everything (fail safe).
  - Static checks run whole for every area that runs (backend: lint, mypy, pyright, audit; frontend: format, typecheck, lint, build, audit): they are fast and see across modules.
- `just test` or `just test <module>`; a single test: `uv run pytest -W error::DeprecationWarning tests/<module>/unit/test_x.py::test_name`.
- `just types`, `just pyright`, `just lint`, `just format`, `just coverage [module]`, `just audit`.
- Quality tools of the `ub-mode` skill (decided 2026-12-15): `just lint` includes ruff's `C901` (complexity at most 10); `just dup` finds structural duplication (jscpd) in backend and frontend and fails on a clone not in its baseline; `just mutate <module>` (mutmut) and `just web-mutate "<files>"` (Stryker) run mutation testing, under `scripts/test-lock.sh`. Only `C901` is in the gate: `dup` needs Node, which the backend's CI job lacks, and mutation testing runs the suite once per mutant.
- `just prepare [<email> "<full name>"]` leaves the local environment ready to run: dependencies, a check of `.env` (`just check-env`), migrations, the DynamoDB Local tables and, if given, an administrator. Repeating it changes nothing. **It is kept up to date with the project (author, 2026-12-23):** a change that needs something new to run or test locally (a service, a table outside Alembic, a required variable, seed data) adds its step to `prepare` in the same change, idempotent, with its variable in `.env.example`. `check-env` lists every missing or invalid variable at once: a new settings class in `settings.py` that needs a value is covered by itself, and a value only the local setup needs goes in `scripts/check_env.py`. DynamoDB Local loses its tables when its container restarts, so run it again then.
- `just api-dev` serves the API on :8000 with `uvicorn` (dev dependency, reloads on changes) and runs its queued jobs every 3 seconds, in place of the cron of production (`just jobs-dev` runs only them): a gate movement reaches the screens of the gate only through a job; `just web-dev` serves the web app on :5173 and proxies `/api` to it.
- `just migration "<message>"` autogenerates a migration; `just migrate` applies it. Downgrades are run by the author.
- Integration tests need the dev container's Postgres. They recreate `<POSTGRES_DB>_test` on every run.
- Dependencies change only through `uv` (`uv add`, `uv sync`); `uv.lock` is never edited by hand.
- `just openapi` refreshes `openapi.json`, the API contract the web app is generated from.

## Web app (`web/`)

- React + Vite + TypeScript PWA in the same repository. Its rules, stack and commands are in `web/CLAUDE.md`: read it before changing anything under `web/`. Same bar as the backend: strict types, type-aware lint with deprecations as errors, per-feature coverage of at least 90 %, audit, current major versions only.
- The contract between both is `openapi.json`, generated from FastAPI and checked by `tests/test_openapi_contract.py`. Change an endpoint, refresh the contract in the same change.
- Every error a route can answer is declared in its `responses=` with a body model (`shared.api.ErrorResponse`, `UnprocessableResponse`, or the module's own model for a structured `detail`), so the generated client types it. The web client throws on any non-2xx.
- Dependencies change only through `pnpm`; `pnpm-lock.yaml` is never edited by hand.

## Hooks (`.claude/settings.json`)

- `guard.py` (before each tool call) blocks hook bypasses, force pushes, `reset --hard`, `rm -rf`, `pip install`, downgrades, `DROP DATABASE/SCHEMA` and shell access to `.env*`. It also protects `uv.lock`, `.git/`, `.githooks/`, `.claude/hooks/` and `.claude/settings*.json` from agent writes. When it blocks something, ask the author; do not work around it.
- `format_python.py` (after each edit) applies ruff's safe fixes and formatting to the edited Python file, so re-read a file it rewrote before editing it again.
- `verify.py` records the source state when a session starts and, at the end of each turn, runs ruff, mypy, the affected tests and per-module coverage on the backend files this session changed. `verify_web.py` does the same for `web/` (typecheck, type-aware lint, related tests). Each one checks only its own area and only this session's work: a session that touched only `web/` never runs backend tests, and the reverse. Changes left by another session or a branch switch are not attributed. They are partial checks and never replace `just check-changed`.
- The hooks attribute work through the Edit and Write tools. Edit files with those tools, not with scripts or heredocs, so the right checks run.
- Sessions sharing one checkout share its branch, its files and the `_test` database: two test runs at once wipe each other's data. Run parallel sessions in separate worktrees, and never run integration tests in two of them at the same time.
- One test run at a time on the machine, enforced by `scripts/test-lock.sh` (a `flock` the OS releases if the holder dies). `just test`, `just coverage` (so `api-check`/`check`) and `just e2e` take it and wait, printing who holds it, up to `TEST_LOCK_WAIT_SECONDS` (1800). Before launching any test or coverage command, run `just test-status`: if it says BUSY, do not start yours; do other work or wait. Always run tests through `just`, never `uv run pytest` by hand (it skips the lock, and the DB lock in `tests/conftest.py` only covers the database, not `.coverage`). Run long suites with `run_in_background` so a wait is not a tool timeout.

## Where the rules live

- The approved project document defines the business rules and wins on any conflict. It is not in the repository: when a task needs one of its rules (rule N, story HN) and it is not already written in a `CLAUDE.md` or `ROADMAP.md`, ask the author.
- `ROADMAP.md`: milestone order and status, open decisions, definition of ready and done, and the README synchronization table. Read only the active milestone and its direct dependencies.
- `src/mi_conjunto/<module>/CLAUDE.md`: the module's business rules, tables, approved decisions and `(C)` tests. Read it before changing that module. It adds to this file and never relaxes it; if the two contradict, stop and ask.
- `pyproject.toml`, `justfile` and `tests/test_architecture.py` are the executable truth for versions, commands and dependency levels; read them instead of assuming.
- Decisions are written one milestone ahead: before milestone N starts, milestone N+1 has its design in the module `CLAUDE.md` files. Implementation does not begin on a milestone whose design is not written and approved.
- A **technical** gap (data model, constraint, API shape, layering, defaults that a setting can change) is decided by the agent, recorded in the owning `CLAUDE.md` with its date and reason, and flagged in the review. It is not a question.
- A **business, legal, cost or security-exception** decision (a business rule, permission, cutoff or state transition the project document does not state; a legal reading; a paid service; an RLS exception) goes to the author: once, at design time, batched, never in the middle of an implementation unless the answer would contradict an approved decision. Each question carries a proposed default so work does not wait. Do not fill these gaps by assumption.
- Every question to the author is written in Spanish, and every option offered includes its trade-offs (pros and cons).

## Architecture (enforced by `tests/test_architecture.py`)

- Modules depend strictly downward: no cycles and no imports between modules of the same level.
- Another module is imported only through `<module>.api`, never its `domain/`, `application/`, `adapters/`, `tables.py` or `routes.py`.
- Inside a module, dependencies point inward: `routes.py` -> `application/` -> `domain/`; `adapters/` -> `domain/` and `application/`.
- `domain/` stays pure: no framework, SQLAlchemy, I/O or system clock (`datetime.now`, `date.today`, `time.time`). Inject the `Clock` port from `shared`.

## Persistence and data integrity

- Routes are `def`, not `async def`, so blocking database calls run in the threadpool. Use `async def` only when every I/O call inside is genuinely async.
- One `Session` per request, shared by the route and its dependencies. Repositories never `commit()`; the route commits before answering.
- One PostgreSQL schema and one `MetaData` per module, with the constraint naming convention from `shared`.
- Migrations are reversible, compatible with the previous version of the code, and pass `tests/test_migrations.py`. Never edit a merged migration; add a new one (until the first release the history may be consolidated into one initial migration: `ROADMAP.md`, M15).
- Exact quantities and coefficients use `Decimal` or `int`, never `float`. Timestamps are UTC and come from `Clock`.
- History is never hard-deleted: close a record with `valid_until` or a terminal state.
- An invariant that two simultaneous requests could break is held by PostgreSQL (unique constraint with `INSERT ... ON CONFLICT`, `SELECT ... FOR UPDATE`, exclusion constraint, `FOR UPDATE SKIP LOCKED`), never by an application `if` alone. Every rule marked `(C)` gets a test that fires the requests concurrently against real PostgreSQL (see the `concurrency-test` skill).

## Tenant isolation (RLS)

- The owner role (`POSTGRES_*`) runs only Alembic and test DDL/`TRUNCATE`. The application role (`APP_POSTGRES_*`, `NOSUPERUSER NOBYPASSRLS`) serves the API and runs the integration tests. The job worker role (`WORKER_POSTGRES_*`, `BYPASSRLS` but privileges on a few columns of `shared.job` only) only claims queued jobs; see `shared/CLAUDE.md`. Never grant it anything else.
- Every table with a `community_id` column has `ENABLE` and `FORCE ROW LEVEL SECURITY` with the approved `USING` and `WITH CHECK` policy; a meta-test fails otherwise. Global entities (accounts, `community` itself) carry no `community_id`.
- The community context is transaction-local (`set_config(..., true)`, never a session-level `SET`) and is re-applied after a mid-request commit.
- RLS is not the only layer: repositories also filter by `community_id`; foreign keys to community-scoped tables are composite `(community_id, id)`; uniqueness of community-scoped data includes `community_id`; another community's resource answers `404` with no hint that it exists.
- No `SECURITY DEFINER` function, view or cross-community read without an approved decision recorded in `ROADMAP.md` or the owning module's `CLAUDE.md`.
- The policy expression, the role setup and the known RLS limits (server-generated ids, `FOR UPDATE` under RLS, one session per job, no savepoints that switch community) are in `src/mi_conjunto/communities/CLAUDE.md`. Read it before adding a table with `community_id`, a worker or a cross-community query.

## Security

- The JWT carries identity only. The community comes from the path `/communities/{community_id}/...`, and account status and permissions are re-checked on every request, failing closed.
- Secrets are typed `SecretStr`. Never log tokens, passwords, password hashes, identity documents or secret votes.
- Every engine is built with `hide_parameters=True` (approved 2026-11-22), so SQLAlchemy errors never print bound values. PostgreSQL's own messages can still quote a value it rejects (an invalid cast, a check constraint's "Failing row contains"), so do not rely on it alone for a secret.

## Code quality

- `mypy --strict` passes clean. `# type: ignore` only with its error code and a short reason; avoid `Any` and unjustified `cast()`.
- `just pyright` (what Pylance runs in the editor; `typeCheckingMode = "standard"` in `pyproject.toml`) is part of the gate and must report 0 errors; `mypy --strict` stays the authority for `src`. For each finding, decide: a real error is fixed (in the code, or in the test fake or annotation that drifted); a false positive, one `mypy --strict` accepts and the runtime proves correct (a stub that is too narrow, `BaseSettings` fields read from the environment), is first rewritten so the checker understands it (`isinstance`, a typed helper, `insert(Model)`), and only when that is not possible gets `# pyright: ignore[<rule>]` with a short reason. Use pyright's rule name (`reportCallIssue`), never mypy's code (`call-arg`), never a bare ignore or `# type: ignore` for pyright, and keep it on the single line. Never use it to hide a real error.
- Use current, non-deprecated APIs for the pinned versions (native typing, Pydantic v2, SQLAlchemy 2.0). Never silence a `DeprecationWarning` (pytest turns it into an error); replace the deprecated call or dependency.
- Formatting and lint come from ruff (`just format`).
- Coverage is at least 90 % per module, never as a global average. Tests assert behavior, permissions, tenant boundaries, state transitions and `(C)` invariants, not just lines.

## Finishing a change

- Whoever writes the code answers for its quality: there is no code-review subagent (decided 2026-12-15, supersedes 2026-12-11). Every code change, backend or `web/`, follows the `ub-mode` skill: load it before writing code, and before declaring the change done go through its "Self-review" against your own diff and fix every finding in the same change. Only a finding that needs a business decision goes to the author. Verification of your own work uses skills: `run-checks` for any check run whose output would be long, `concurrency-test` for every `(C)` rule touched.
- The `security-reviewer` subagent is the only subagent, because independent verification of tenant isolation is the case where Anthropic still recommends one. Run it after the self-review when a change touches a community-scoped table, a migration, auth, permissions, settings, uploads or logging. Fix its `critical`, `high` and `medium` findings; take `question` findings to the author.
- Run `just check-changed` before declaring a change done and report its real output. It runs the tests the change can break, integration and coverage included, and the same selection runs in the PR; master runs whole after the merge. Never claim green if a check was skipped, and never use `--no-verify` or disable a check to get it passing.
- When a change adds or modifies something a person can do, update `docs/flujos.md` in the same change. A bug found while using the app gets its case there and a failing test before the fix.
- Keep the GitHub issues current, following "Pending work" in `ROADMAP.md`: before starting a development check whether it belongs to an issue, and keep its status label (`en progreso`, `en revisión`, closed by the merge); open one for each task that is postponed or bug that is not fixed at once, reference the ones a pull request resolves (`Closes #N`, or `Refs #N` for a part), and update or close those whose status changed. The repository is public: security weaknesses, legal questions and personal data never go in an issue; report them to the author.
- Repository documentation, issues and pull requests are written for any reader: plain words, facts and rules stated directly, nothing that only makes sense inside a conversation.
- When a change needs something new to run or test locally, add its step to `just prepare` (see Commands) in the same change.
- When you add a table, an `api.py` export or an approved decision, update the owning module's `CLAUDE.md` with rules and decisions only, not progress or status.
- Tick `ROADMAP.md` and update `README.md` (following the synchronization table in `ROADMAP.md`) only after the merge with green CI. Never describe planned behavior as implemented.

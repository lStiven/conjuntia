# Mi Conjunto

Backend for the day-to-day running of residential communities (*conjuntos residenciales*) in Colombia: people and access, gatehouse, assemblies with voting, parking lottery, reservations and service requests. It handles no money. It runs on free tiers, with one exception: sending email.

Every module has its own `CLAUDE.md` with its rules. Read it before touching that module. If a module rule contradicts this file, the module rule wins and you say so.

## Stack

- Python 3.12+, FastAPI, Pydantic v2
- pydantic-settings for configuration: `DatabaseSettings` and `AuthSettings`, secrets as `SecretStr`
- argon2-cffi for passwords, PyJWT for access tokens; httpx2 for FastAPI's TestClient
- SQLAlchemy 2 (2.0 style, typed) and Alembic
- PostgreSQL (source of truth) and DynamoDB (gate log and notification deliveries)
- pytest, pytest-cov, mypy, ruff, pip-audit
- uv for dependencies and the lock file; just as the command runner
- Docker Compose for the local environment; GitHub Actions for CI

## Structure

```
src/mi_conjunto/
  main.py            composition root: builds the FastAPI app and mounts every module
  settings.py        composition root: the Settings class (environment first, then .env)
  database.py        composition root: engine, sessions and METADATA, every module's tables
  <module>/
    CLAUDE.md        the module's rules
    api.py           public interface: the only thing other modules may import
    domain/          entities and rules; no SQL, HTTP or frameworks
    application/     use cases and ports (Protocol)
    adapters/        Postgres, DynamoDB, HTTP, external providers
    routes.py        the module's FastAPI endpoints
tests/<module>/      unit/ (domain with fakes) and integration/
tests/test_architecture.py   enforces the import rules below
tests/conftest.py    integration fixtures: recreates <POSTGRES_DB>_test and migrates it
migrations/          Alembic migrations (alembic.ini at the root)
```

Modules: `identity`, `communities`, `residents`, `account_status`, `gatehouse`, `assemblies`, `lottery`, `reservations`, `service_requests`, `notifications`, `shared`.

## Language

- All code is in English: identifiers, comments, docstrings, error messages, tests, commit messages and documentation, including every `CLAUDE.md`.
- `Mi Conjunto` / `mi_conjunto` is the product name and stays as is.
- The project document is in Spanish. Use this glossary so the same concept always gets the same English name:

| Spanish (project document) | English (code) |
| --- | --- |
| conjunto | community |
| unidad, inmueble | unit |
| coeficiente | coefficient |
| propietario | owner |
| núcleo familiar | household (household member) |
| arrendatario | tenant |
| delegado / poder | proxy holder / proxy |
| visitante / pase temporal | visitor / temporary pass |
| portero / portería | guard / gatehouse |
| bitácora | gate log |
| paquete | package |
| pendiente | outstanding item |
| estado de cuenta, cartera | account status |
| al día | in good standing |
| asamblea / convocatoria | assembly / notice of meeting |
| pregunta / voto | question / vote |
| asistencia / acta | attendance / minutes |
| sorteo / cupo de parqueadero | lottery / parking spot |
| hora de corte / lista de espera | cutoff time / waitlist |
| zona común / reserva / franja | common area / reservation / time slot |
| solicitud | service request |
| aviso / entrega | notification / delivery |
| regla configurable | configurable rule |
| administrador | administrator |

## Architecture rules

- Modular monolith. A module imports from another one only through its `api.py`. Never its tables, models or adapters.
- Dependencies point one way: `assemblies`, `lottery`, `reservations`, `gatehouse` and `service_requests` may use `residents`, `account_status`, `communities`, `identity`, `notifications` and `shared`. Never the other way round. No cycles.
- I need an answer to decide: direct call to the other module's `api.py`.
- Something happened and others must react: internal event from `shared`. The publisher does not know who reacts.
- A reaction that must be consistent right now: in the same transaction. A reaction that can take a while (notifications, gate log, PDF): through the queue.
- The domain does not import FastAPI, SQLAlchemy, boto3 or anything from infrastructure.
- The domain never asks the system for the time. It uses the `Clock` port from `shared`. Everything is stored in UTC.
- The current community arrives in the path (`/communities/{community_id}/...`). The JWT only says who the user is.
- Every request validates membership and permission in the backend. An expired permission does not pass even if the token is still valid.
- Every query is scoped to one community, even if the filter is forgotten.

## Data and integrity rules

- "Cannot exist twice" (one vote per unit, one entry per QR): unique constraint and `INSERT ... ON CONFLICT`.
- "The rule depends on counting rows" (at most 2 owners, 4 household members, proxy limit): `SELECT ... FOR UPDATE` on the parent row.
- Approved reservations that do not overlap: exclusion constraint over ranges.
- Removing someone means closing their relationship with a `valid_until` date. Rows with history are never deleted.
- Each module owns a Postgres schema named after it (`communities.community`). Its tables live in `<module>/adapters/tables.py` with their own `MetaData(schema=..., naming_convention=NAMING_CONVENTION)`, registered in `database.METADATA`. A module's first migration creates its schema.
- Table rows are not domain entities: the module's repository translates between them, and the domain never sees SQLAlchemy.
- Sessions are synchronous (SQLAlchemy 2 + psycopg 3). A repository works inside the caller's transaction and never commits.

## Routes

- What routes need is built once in `main.py`'s lifespan and kept in `app.state`; routes receive it through dependencies, never build their own.
- One session per request (`shared.api.DbSession`), shared by the route and its dependencies. The route calls `session.commit()` before answering; an exception leaves it uncommitted and closing the session rolls it back.
- Authentication comes from `identity.api`: `CurrentAccountId` (401) or `PlatformAdministratorId` (403). Permissions inside a community will come from `residents`.
- Domain errors are mapped to HTTP codes in the route: 409 for "already exists", 422 for invalid data. Reference: `communities/routes.py`.
- Route tests use the `client`, `open_account` and `auth_headers` fixtures from `tests/conftest.py`.
- Coefficients and percentages use `Decimal` or integers. Never `float`.
- A fact and its pending work (notification, gate log) are saved in the same transaction.
- The queue is a Postgres table read with `FOR UPDATE SKIP LOCKED`. At most 5 attempts with Fibonacci backoff; after that the job stays as failed with its error.
- Migrations are compatible with the previous version of the code.

## Quality: mandatory

- **Typing:** `mypy --strict` with no errors. Every function declares parameter and return types. No implicit `Any`. A `# type: ignore` only with the error code and the reason next to it.
- **Formatting and imports:** `ruff format` and `ruff check` (includes import order). No per-file exceptions without a justification.
- **Comments:** as few as possible. Write a comment or docstring only when it is strictly necessary (a why that the names and types cannot express) or to document a class. Never a comment that repeats what the code says. The reasoning behind a change goes in the conversation and the commit, not in the code.
- **Coverage:** at least 90 % per module, measured module by module, not as a global average.
- **Dependencies:** none deprecated or unmaintained. Versions pinned with a lock file. `pip-audit` with no known vulnerabilities.
- **Deprecated APIs:** pytest runs with `-W error::DeprecationWarning`. Using something deprecated breaks the tests.
- **Tests:** every rule marked (C) in the project document has a concurrency test. The domain is tested with fakes and without a database.

## Commands

`just` is the runner (`justfile` at the root). `just --list` shows every recipe.

```
just setup               uv sync --locked + enable the pre-push hook
just format              ruff format + ruff check --fix
just lint                ruff format --check + ruff check
just types               mypy --strict src
just test                pytest with -W error::DeprecationWarning
just test <module>       only one module's tests
just coverage            per-module coverage; fails if any drops below 90 %
just coverage <module>   coverage of a single module
just audit               pip-audit
just migrate             alembic upgrade head on the database in .env
just migration "<msg>"   new migration autogenerated from the models; review it by hand
just create-admin <email> "<name>"   open an account and make it platform administrator
just check               lint + types + coverage + audit
```

## Before every push

- `just check` must pass completely. A git `pre-push` hook runs it and blocks the push if it fails.
- CI repeats `just check` on every push to any branch and on every pull request. No green CI, no merge.
- `--no-verify` is not used, and no check is disabled to make something pass.

## How to work in this repository

- The author uses this project to practise and prepare for interviews. Explain the why of every non-trivial change, in Spanish, in the conversation. What is written to the repository is in English.
- Do not change a decision from the project document without asking. If a task contradicts one, stop and say so.
- Small, focused changes. Do not add dependencies without proposing them first.
- `ROADMAP.md` is the build order: what is done, where we are and what comes next. Read it before starting a feature; tick its items and update "Where we are" when work lands; record taken decisions in the module's `CLAUDE.md` and remove them from its open decisions.
- Domain names in English, following the glossary above (`unit`, `owner`, `assembly`, `vote`).
- When a task is done, run `just check` and report the real result, failures included.
- Claude Code hooks (`.claude/settings.json`, scripts in `.claude/hooks/`) run ruff on every Python edit and, when Claude stops, mypy and the changed modules' tests with coverage. Do not repeat those by hand mid-task; fix what they report. Skills in `.claude/skills/`: `new-feature`, `concurrency-test`.

## Never

- Secrets in the code or in the history: the repository is public.
- Identity documents, tokens or the option of a secret vote in the logs.
- `datetime.now()` or `date.today()` inside the domain.
- Reading or writing another module's tables.
- Lowering the coverage threshold or relaxing mypy to make something pass.

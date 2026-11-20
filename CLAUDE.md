# Mi Conjunto — Claude Code instructions

> **Scope:** repository-wide engineering and collaboration rules. This is not the product specification or the milestone checklist. Keep this file short enough to load in every coding session.
>
> **Product:** backend for Colombian residential communities: identity, units, residents, gatehouse, assemblies, parking lotteries, common-area reservations and service requests. The application does **not** handle money. Free tiers are a design constraint, except for email delivery.

## 1. Sources of truth and decision authority

| Source | Owns | Authority |
| --- | --- | --- |
| This root `CLAUDE.md` | Non-negotiable architecture, security, data integrity, quality and workflow constraints | Applies to all modules. Module instructions cannot silently override it. |
| Approved project document (Spanish) | Business goals, rules, stories, acceptance criteria and product phases | Authoritative for approved business behavior and the intended phase order. |
| `<module>/CLAUDE.md` | Module-specific rules, tables, public interfaces and recorded decisions | Adds detail within global constraints; cannot independently relax them. |
| `ROADMAP.md` | Milestone order, dependencies, status, open decisions and completion checklist | Tracks approved work; does not create new business rules. |
| Code, tests, migrations and `uv.lock` | Current implementation and actual dependencies | Evidence of what exists, not automatic approval for a conflicting product decision. |

**Conflict protocol:** identify the two sources and the exact disagreement; explain its impact in Spanish; do not guess which implementation should win. Ask the author to decide before a change that would alter an approved business rule, security invariant, or architectural boundary. Record the approved decision in the owning module's `CLAUDE.md` and update the roadmap. If the approved project document changes milestone order, update `ROADMAP.md` accordingly. A module can specialize a global rule, but any actual exception needs explicit approval and documentation.

**Status discipline:** distinguish `implemented`, `planned`, `proposed`, and `unresolved`. Neither the roadmap nor a design note is evidence that code exists.

## 2. Read only the context needed

1. For a small, local fix, inspect the relevant code, tests and the affected module's `CLAUDE.md`. Consult the pertinent roadmap entry only when scope or sequencing matters.
2. For a new feature, inspect the current milestone in `ROADMAP.md`, its business rules in the approved project document, the affected module's `CLAUDE.md`, and the public `api.py` interfaces of actual dependencies.
3. For cross-module work, inspect only the additional modules and architecture tests needed to verify the dependency path.
4. Search for a specific rule, interface or decision before reading entire large documents. Do not load every module's documentation by default.
5. If the relevant specification is missing or inconsistent, mark the gap as **unresolved**. Do not invent business behavior to proceed.

Existing Claude Code hooks (`.claude/settings.json` and `.claude/hooks/`) perform Python formatting checks after edits and run typing and relevant tests when Claude stops. Existing skills: `.claude/skills/new-feature` and `.claude/skills/concurrency-test`. Use them when relevant; do not recreate equivalent checks or read all skill files by default.

## 3. Work protocol

**Scale the workflow to the task:**

- **Local fix:** identify the cause and expected behavior, make a focused change, run relevant checks, report results.
- **Feature:** establish functional readiness, outline contracts and data effects, implement a small vertical slice, test it, update the owning documentation.
- **Cross-module, security, concurrency or architectural change:** document alternatives, risks and dependencies; stop at any unresolved approval gate before implementing the disputed behavior.

**Feature readiness — verify before coding:**

- Actor, goal, trigger and permitted operations are known.
- Main flow, alternate flows, failures and state transitions are specified.
- Ownership of data and the tenant/community boundary are explicit.
- Authorization, validation, data lifecycle and time-dependent rules are defined.
- API inputs, outputs, error semantics, idempotency/retry behavior and pagination (if relevant) are agreed.
- Concurrency invariants, transaction boundaries and required tests are identifiable.
- Dependencies and acceptance criteria are traceable to the approved specification.

If readiness is incomplete, present the missing decisions and concrete options in Spanish. Do not silently turn an option into an approved rule. If the task can be completed safely without the unresolved decision, isolate that part and clearly label the remainder blocked.

**On completion:** state what changed; what was tested, including failures; which assumptions remain; and what documentation/status was updated. Explain the reason for each non-trivial change in Spanish. Do not claim a check passed unless it was actually run.

### Agent orchestration — main session only

The **main Claude Code session** coordinates work. Subagents are specialists, not a mandatory pipeline.

Select the smallest workflow that safely completes the task. Quality gates remain mandatory regardless of routing.

| Task | Default route | When to escalate |
| --- | --- | --- |
| Documentation or trivial local change | Main session; targeted checks | Use `implementer` if code changes are substantive. |
| Bug fix with approved expected behavior | `implementer`; focused review only when warranted by risk | `explorer` if the cause is unclear; `architect` only for a genuine design conflict. |
| Ordinary feature with approved behavior and design | `implementer` → `reviewer` (standard) | `explorer` only if existing behavior must first be traced. |
| Unfamiliar existing flow or uncertain impact | `explorer` → appropriate next specialist | Do not ask `explorer` to redesign or implement. |
| New architectural decision or unresolved cross-module/security/data design | `architect` → developer approval **if required** → `implementer` → `reviewer` | `explorer` first only when concrete code evidence is missing. |
| Critical security, tenant isolation, voting, migrations or concurrency change | Approved design → `implementer` → `reviewer` (deep, Opus where supported) | Consult `architect` only when an architectural decision is genuinely missing or changing. |

**Routing rules:**

- Do **not** invoke all four agents by default. Do not use `architect` just because a task introduces an endpoint or follows a new milestone; first check whether the design is already approved.
- Never delegate an unresolved business decision to an agent as though it were technical implementation. The author approves changes to rules, material risks, cross-module contracts and architectural invariants.
- Keep each implementation delegation to **one coherent, testable slice**. Do not ask an agent to build an entire milestone in one execution unless its scope is demonstrably small.
- Reuse prior verified findings from the current task. Provide a concise handoff: objective, relevant file/line evidence, approved decisions, acceptance criteria, unresolved risks, and the requested next action. Avoid handoff documents and repeated full-repository scans.
- An agent may investigate within its remit but **subagents do not orchestrate other subagents**. The main session handles routing, approvals, re-reviews and final reporting.
- Use `.claude/skills/new-feature` and `.claude/skills/concurrency-test` only for work that needs their procedures; do not preload or duplicate their full instructions in agent prompts.

**Review and completion:**

- An independent `reviewer` is expected for new functionality or changes to public APIs, persistence, authentication, authorization, community isolation, migrations, concurrency or module contracts. For genuinely trivial, low-risk edits, targeted automated checks can suffice; state when independent review was omitted.
- `reviewer` checks behavior and risks, not merely Ruff/mypy output. Reuse **fresh, relevant** hook or implementer results; repeat tests when evidence is missing, code changed afterward or independent verification is important. A reviewer approval **never substitutes** `just check` and green CI.
- Limit correction loops: send specific findings back to `implementer`; repeated unresolved blocking issues or conflicting requirements go to the author (and `architect` only for technical design decisions).
- Hook checks are incremental. A passing `Stop` hook is **not** proof that `just check` passed. Before declaring work ready for merge, report actual `just check` results; only CI and merge can complete roadmap items.
- Do not infer better quality from more agents, more documents, deeper reasoning or more checks. Add process only when a concrete risk or requirement justifies it.

## 4. Language and domain vocabulary

All repository content is **English**: identifiers, comments, docstrings, error messages, tests, commit messages, documentation and each module's `CLAUDE.md`. Conversations and design explanations to the author are **Spanish**. Keep the product name `Mi Conjunto` / `mi_conjunto` unchanged. The approved project document is in Spanish.

| Spanish | English |
| --- | --- |
| conjunto | community |
| unidad, inmueble | unit |
| coeficiente | coefficient |
| propietario | owner |
| núcleo familiar | household / household member |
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

Do not translate a domain term inconsistently or invent synonyms in code.

## 5. Stack and repository layout

- Python 3.12+, FastAPI, Pydantic v2, `pydantic-settings` (`DatabaseSettings`, `AuthSettings`, `SecretStr`).
- `argon2-cffi` (passwords), PyJWT (access tokens); FastAPI `TestClient` for HTTP tests.
- SQLAlchemy 2 (typed, synchronous), psycopg 3, Alembic; PostgreSQL is the source of truth. DynamoDB is planned for the gate log and notification delivery log.
- pytest, pytest-cov, mypy, ruff, pip-audit; `uv` and a pinned lock file; `just` task runner; Docker Compose, GitHub Actions.
- The original instructions refer to `httpx2` for `TestClient`; confirm the actual dependency in `uv.lock` before editing dependency documentation or adding a package.

```text
src/mi_conjunto/
  main.py            composition root: application and module wiring
  settings.py        configuration, environment before .env
  database.py        engine, sessions and module metadata
  <module>/
    CLAUDE.md        module rules, decisions and tables
    api.py           only public entry point for other modules
    domain/          entities and rules, independent of infrastructure
    application/     use cases and ports (typing.Protocol)
    adapters/        persistence and external providers
    routes.py        FastAPI endpoints
tests/<module>/      unit/ and integration/
tests/test_architecture.py
tests/conftest.py    rebuilds and migrates the test database
migrations/          reversible Alembic migrations
```

Modules: `identity`, `communities`, `residents`, `account_status`, `gatehouse`, `assemblies`, `lottery`, `reservations`, `service_requests`, `notifications`, `shared`.

## 6. Architecture and integration invariants

- **Modular monolith.** Another module's internals (`tables`, ORM models, adapters) are private. Cross-module imports use only that module's `api.py`.
- Dependencies are one-way, as enforced by `tests/test_architecture.py`. `gatehouse`, `assemblies`, `lottery`, `reservations` and `service_requests` may depend on their approved lower-level modules; lower-level modules do not depend on them. Never create cycles.
- Need an immediate answer: call the owning module's public API. Need to announce an event: use internal events in `shared`; publishers do not know subscribers.
- A reaction that must be transactionally consistent happens in the same PostgreSQL transaction. Slow or external side effects go through the durable queue.
- **Do not equate PostgreSQL transactions with DynamoDB or email transactions.** Save the authoritative fact and outbox work atomically in PostgreSQL; design retryable, idempotent projections and deliveries. External exactly-once delivery needs explicit provider support and cannot be assumed.
- The domain does not import FastAPI, SQLAlchemy, boto3, HTTP or infrastructure. Use application ports and adapters.
- The domain obtains time through the `shared.Clock` port, never the system clock. Persist timestamps in UTC; make temporal cutoffs testable.
- Keep module public contracts narrow and stable. Do not introduce new dependencies or abstractions without a concrete use case.

## 7. Security, community isolation and access

- The route identifies the current community with `/communities/{community_id}/...`; JWTs identify the account **only**, not its community or roles.
- Authenticate and verify **current** membership and permission on every protected request; expiry or revocation must take effect according to the relevant module's approved rules.
- Scope every read, update, delete and uniqueness invariant to the appropriate community. Validate that referenced resources also belong to the requested community. Do not leak cross-community existence; return `404` where the contract specifies it.
- Test cross-community read and write denial, including unscoped-query risks. The approved mechanism is PostgreSQL RLS with `FORCE`, a separate non-superuser application role, a transaction-local community setting and explicit repository filters as a second layer (see `communities/CLAUDE.md`). Status: roles, transaction-local context, the RLS meta-test and the `communities.unit` policy exist in the working tree (M4.1–M4.4), pending merge and green CI; no other table has RLS yet and M4 is not complete. Do not claim more. Cross-community reads are deferred to M8.
- Store no credentials, tokens, identification numbers or secret-vote contents in logs or repository history. Never commit secrets; this repository is public.
- Treat retention, auditability and deletion/anonymization obligations as explicit product decisions. Do not silently weaken the established history rules or invent privacy exceptions.

## 8. Data, concurrency and transactions

- **Cannot happen twice:** enforce unique constraints and suitable `INSERT ... ON CONFLICT` semantics. Tests must exercise simultaneous requests, not merely sequential duplicates.
- **Limit based on counting child rows:** lock the relevant parent with `SELECT ... FOR UPDATE` before counting, as specified by the domain rule.
- **Approved reservations cannot overlap:** use a PostgreSQL exclusion constraint on time ranges.
- **Historical relationships:** close with `valid_until`; do not delete rows whose history must be preserved. Confirm data-retention requirements before adding visitor-data deletion paths.
- **Ownership:** each module owns its PostgreSQL schema, tables and `MetaData(schema=..., naming_convention=NAMING_CONVENTION)` in `adapters/tables.py`, registered in `database.METADATA`. The first migration creates the schema.
- ORM rows are not domain entities; repositories map between them. Repositories operate inside the caller's transaction and never call `commit()`.
- There is one synchronous SQLAlchemy/psycopg 3 session per request (`shared.api.DbSession`); the route is currently responsible for committing before success. Roll back on exceptions by closing the uncommitted session. Follow the established route style rather than calling blocking DB operations inside a coroutine without an explicit strategy.
- A fact and its pending background work must be saved in the same PostgreSQL transaction. The queue uses `FOR UPDATE SKIP LOCKED`, at most five attempts and Fibonacci delays (1, 1, 2, 3, 5 minutes); retain failures with their error.
- Migrations must be reversible and compatible with the previous code version.
- Coefficients and percentages use `Decimal` or integers, **never** `float`.
- Distinguish immutable system invariants from community-configurable policies. Before hardcoding business limits, confirm their status in the project specification; do not override limits already approved.

## 9. FastAPI and public contracts

- Build long-lived dependencies once in `main.py` lifespan and keep them in `app.state`; routes receive them via dependency injection.
- Authentication dependencies are exposed by `identity.api`: `CurrentAccountId` (401) and `PlatformAdministratorId` (403). Community permission dependencies will be supplied by `residents` in M8.
- Map domain errors in routes: existing conventions include `409` for conflicts, `422` for invalid data. Follow the established endpoint contract, including `404` where cross-community existence must not be exposed.
- Reuse `client`, `open_account`, and `auth_headers` fixtures from `tests/conftest.py` for route tests.
- Document new API inputs/outputs, error cases, required permissions and retries/idempotency in the relevant module. Keep OpenAPI schemas consistent with the implemented code; do not fabricate frontend requirements.

## 10. Mandatory quality gates

- `mypy --strict` with explicit parameter/return types, no implicit `Any`. `# type: ignore` only with the error code and adjacent rationale.
- `ruff format` and `ruff check`, including import order; no unjustified per-file exceptions.
- Comments and docstrings explain genuinely non-obvious *why*, not what the code already states.
- At least **90% coverage per module**; a global average is insufficient. Coverage does not replace assertions about business behavior and authorization.
- Unit-test the domain with fakes and no database; integration-test persistence and constraints against PostgreSQL.
- Every business rule marked `(C)` in the approved project document gets a real concurrency test.
- `pytest` treats `DeprecationWarning` as an error. Dependencies are maintained and pinned; `pip-audit` has no known vulnerabilities.
- CI and the pre-push hook must pass; never bypass hooks, weaken typing, lower coverage thresholds or disable failing tests to get green status.

### Common commands

```bash
just --list                   # available recipes
just setup                    # uv sync --locked and pre-push hook
just format                   # ruff format and ruff check --fix
just lint                     # formatting and lint validation
just types                    # mypy --strict src
just test                     # full pytest, deprecations as errors
just test <module>            # tests for one module
just coverage                 # every module >= 90%
just coverage <module>        # coverage for a single module
just audit                    # pip-audit
just migrate                  # Alembic upgrade head
just migration "<msg>"        # autogenerate; manually review
just create-admin <email> "<name>"
just check                    # lint + types + coverage + audit
```

Run focused checks while implementing only when hooks have not already performed them. **Before completion / push**, `just check` must pass and its real result must be reported. CI repeats it on push and PR. Do not use `--no-verify`.

## 11. Documentation, scope and completion

- Keep changes small and focused. Propose a new dependency before introducing it. Do not change an approved project decision without the author.
- `ROADMAP.md` is the build order and status source. Consult the relevant milestone before starting a feature. Mark items done **only after** merging with `just check` and CI green, as the roadmap requires.
- Record approved module decisions in the module's `CLAUDE.md`, closing or revising corresponding open decisions. Keep speculative approaches out of approved-rule sections.
- Update `README.md` according to the roadmap when a milestone lands, endpoint changes, or other documented triggers occur. Never describe planned work as implemented.
- At the end of a task, provide a concise Spanish report: implemented scope; relevant checks and results; updated docs; open risks/decisions. If unable to run a check, state that explicitly.

## Never

- Commit credentials or personal secrets, or log identity documents, credentials, tokens or secret ballots.
- Import another module's private tables/models/adapters or create dependency cycles.
- Call `datetime.now()` or `date.today()` from domain code.
- Relax required quality gates, bypass hooks or represent planned features as shipped.
- Implement an unresolved business or architectural decision as if it were approved.

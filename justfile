# Mi Conjunto command runner. `just --list` shows every recipe.

# List the recipes
default:
    @just --list

# Install dependencies (from uv.lock) and enable the pre-push hook
setup:
    uv sync --locked
    just web-setup
    git config core.hooksPath .githooks

# Frontend dependencies; the very first install, with no lockfile yet, creates it
web-setup:
    if [ -f web/pnpm-lock.yaml ]; then pnpm --dir web install --frozen-lockfile; else pnpm --dir web install; fi

# ruff format + ruff check --fix
format:
    uv run ruff format .
    uv run ruff check --fix .

# ruff format --check + ruff check
lint:
    uv run ruff format --check .
    uv run ruff check .

# mypy --strict src
types:
    uv run mypy --strict src

# pytest with -W error::DeprecationWarning; optionally a single module
test module="":
    scripts/test-lock.sh run uv run pytest -W error::DeprecationWarning {{ if module == "" { "tests" } else { "tests/" + module } }}

# Says whether another session is running tests (they share one database and one .coverage file)
test-status:
    scripts/test-lock.sh status

# Per-module coverage; fails if any module drops below 90 %
coverage module="":
    scripts/test-lock.sh run uv run python scripts/module_coverage.py {{ module }}

# pyright over src, tests, scripts and migrations (the editor's analyzer; mypy stays the authority)
pyright:
    uv run pyright

# pip-audit over the installed dependencies
audit:
    uv run pip-audit --skip-editable

# Apply every pending migration to the database in .env
migrate:
    uv run alembic upgrade head

# New migration from the model changes: just migration "add unit table"
migration message:
    uv run alembic revision --autogenerate -m "{{ message }}"

# Open an account and make it platform administrator: just create-admin ana@example.com "Ana Gómez"
create-admin email full_name:
    uv run python scripts/create_platform_admin.py "{{ email }}" "{{ full_name }}"

# Create the notifications delivery log table in DynamoDB Local (once per fresh container)
delivery-log-table:
    uv run python scripts/create_delivery_log_table.py

# Create the gatehouse log table in DynamoDB Local (once per fresh container)
gate-log-table:
    uv run python scripts/create_gate_log_table.py

downgrade revision="-1":
    uv run alembic downgrade {{ revision }}

# Write the API contract (openapi.json) from the FastAPI app; the web client is generated from it
openapi:
    uv run python scripts/export_openapi.py

# API dev server on :8000 (interactive docs at /docs), restarting on every source change.
# Needs the database in .env migrated (just migrate). Queued jobs run only when the internal
# jobs endpoint is called, as the external cron does in production.
api-dev:
    uv run uvicorn mi_conjunto.main:app --reload --reload-dir src --host 127.0.0.1 --port 8000

# Frontend dev server on :5173, with /api proxied to FastAPI on :8000
web-dev:
    pnpm --dir web dev

# Prettier + safe oxlint fixes over the frontend
web-format:
    pnpm --dir web format
    pnpm --dir web exec oxlint --fix

# Frontend gate: format check, types, type-aware lint, tests with per-feature coverage, audit
web-check:
    pnpm --dir web check

# End-to-end suite: starts a real uvicorn over its own `<POSTGRES_DB>_e2e` database (recreated on
# every run) and drives it over HTTP. Not part of `check`; never run it from two sessions at once.
# Optionally a path or -k expression: just e2e tests/e2e/api -k login
e2e *args="tests/e2e":
    E2E=1 scripts/test-lock.sh run uv run pytest -W error::DeprecationWarning {{ args }}

# Backend gate: lint + types + pyright + coverage + audit
api-check: lint types pyright coverage audit

# The full gate: backend and frontend, whatever changed. CI runs exactly this on every PR.
check: api-check web-check

# The gate for what this branch changed against master (pre-push): a fast local check with no
# database, never a replacement for CI, which runs each area it touches whole (integration tests
# and per-module coverage included). scripts/changed-areas.sh picks the areas, for CI too: only
# web/ runs web-check; backend files (or anything unknown) run the backend checks and web-check,
# because the backend can change the contract the web app is generated from; openapi.json runs
# both. Documentation alone runs nothing. Backend checks: lint, mypy, pyright and audit whole, the
# root tests that need no database (listed below), and the unit tests of the modules
# scripts/affected_modules.py picks (changed ones and those that import them; all of them when it
# prints `all`).
check-changed base="origin/master":
    #!/usr/bin/env bash
    set -euo pipefail
    fork=$(git merge-base HEAD "{{ base }}")
    eval "$(scripts/changed-areas.sh "$fork")"
    if ! $web && ! $api; then echo "check-changed: no code changed, nothing to check"; exit 0; fi
    if $api; then
        modules=$(uv run python scripts/affected_modules.py "$fork")
        if [ "$modules" = all ]; then modules=$(cd src/mi_conjunto && ls -d */ | tr -d /); fi
        tests=(tests/test_architecture.py tests/test_affected_modules.py tests/test_app.py
            tests/test_body_limits.py tests/test_openapi_contract.py tests/test_settings.py)
        for module in $modules; do
            if [ -d "tests/$module/unit" ]; then tests+=("tests/$module/unit"); fi
        done
        echo "check-changed: backend changed; unit tests of: $(echo ${modules:-no module})"
        just lint types pyright
        uv run pytest -W error::DeprecationWarning "${tests[@]}"
        just audit
    fi
    $web && echo "check-changed: web/ or the contract changed -> just web-check" && just web-check
    echo "check-changed: passed (api: $api, web: $web)"

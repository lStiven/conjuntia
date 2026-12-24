# Mi Conjunto command runner. `just --list` shows every recipe.

# List the recipes
default:
    @just --list

# Install dependencies (from uv.lock) and enable the pre-push hook
setup:
    uv sync --locked
    just web-setup
    git config core.hooksPath .githooks

# Safe to repeat: every step skips what is already done. Run it the first time, and again when the
# containers restart (DynamoDB Local keeps its tables in memory) or after pulling changes. The
# administrator is optional; its password is asked for only when the account is new.
# Everything the local environment needs before api-dev and web-dev: just prepare ana@example.com "Ana Gómez"
prepare email="" full_name=email: setup check-env migrate delivery-log-table gate-log-table
    {{ if email == "" { "# No administrator asked for" } else { "just create-admin " + quote(email) + " " + quote(full_name) } }}
    @echo "Ready. Each in its own terminal: just api-dev, just web-dev"

# Check that .env has what the API needs to start
check-env:
    uv run python scripts/check_env.py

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

# Slow (runs the tests once per mutant), so not part of any gate. Two workers at most: the default
# (one per core) saturates the machine and every worker shares the `_test` database. Example: just mutate residents;
# `uv run mutmut show <name>` shows one mutant, `uv run mutmut browse` all of them.
# Mutation testing of one backend module (mutmut): the mutants no test noticed
mutate module:
    scripts/test-lock.sh run uv run --env-file .env mutmut run --max-children 2 "mi_conjunto.{{ module }}.*"
    uv run mutmut results

# Not part of any gate. Example: just web-mutate "src/features/rules/**/*.ts"; the report is
# web/reports/mutation/index.html.
# Mutation testing of the frontend (Stryker), optionally of some files only
web-mutate files="":
    pnpm --dir web gen
    scripts/test-lock.sh run pnpm --dir web exec stryker run {{ if files == "" { "" } else { "--mutate '" + files + "'" } }}

jscpd_args := "--similarity=0.8 --kind ast --ignore '**/generated/**,**/*.gen.ts,**/node_modules/**' src scripts web/src"
jscpd_baseline := ".claude/skills/ub-mode/jscpd-baseline.json"

# Fails only on a clone that is not in the baseline of known ones. Fast, but not in the gate yet:
# the backend's CI job has no Node.
# Structural duplication (jscpd, functions 0.8 similar or more) in backend and frontend
dup:
    web/node_modules/.bin/jscpd {{ jscpd_args }} --baseline {{ jscpd_baseline }} --fail-on-new-clones=0

# The rewrite takes the whole current scan, new clones included, so `dup` runs first and stops it
# while there is one.
# Rewrite the baseline of known clones after removing some; refuses while there is a new one
dup-baseline: dup
    web/node_modules/.bin/jscpd {{ jscpd_args }} --silent --baseline {{ jscpd_baseline }} --update-baseline

# pyright over src, tests, scripts and migrations (the editor's analyzer; mypy stays the authority)
pyright:
    uv run pyright

# Exception approved by the author (2026-12-22): CVE-2026-137940, a crash in pillow's ImageMath, has
# no fixed version yet. pillow comes only through reportlab, and neither it nor this code uses
# ImageMath. Remove the exception when a version after pillow 13.0.0 fixes it.
# pip-audit over the installed dependencies
audit:
    uv run pip-audit --skip-editable --ignore-vuln CVE-2026-137940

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
# Needs the database in .env migrated (just migrate). It also runs the queued jobs (jobs-dev), as
# the external cron does in production: without them the gate log and the emails stay queued.
api-dev:
    #!/usr/bin/env bash
    set -euo pipefail
    uv run python scripts/run_jobs.py &
    trap 'kill $! 2>/dev/null || true' EXIT
    uv run uvicorn mi_conjunto.main:app --reload --reload-dir src --host 127.0.0.1 --port 8000

# Run the queued jobs of the local API every few seconds; api-dev already does it
jobs-dev:
    uv run python scripts/run_jobs.py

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

# The full gate: backend and frontend, whatever changed. Master runs it after a merge with code.
check: api-check web-check

# The gate for what this branch changed against <base>: the tests of what it touches and of what
# depends on it, nothing when no code changed. The pre-push hook and every CI job run this; the
# rules are in scripts/select_tests.py. area: all, api or web; full: `--full` (master after a merge).
# Shows the plan without running it: python3 scripts/select_tests.py plan "$(git merge-base HEAD origin/master)"
check-changed base="origin/master" area="all" full="":
    scripts/check-changed.sh "{{ base }}" "{{ area }}" {{ full }}

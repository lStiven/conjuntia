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
    uv run pytest -W error::DeprecationWarning {{ if module == "" { "tests" } else { "tests/" + module } }}

# Per-module coverage; fails if any module drops below 90 %
coverage module="":
    uv run python scripts/module_coverage.py {{ module }}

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

# Backend gate: lint + types + coverage + audit
api-check: lint types coverage audit

# The full gate: backend and frontend. CI runs both, always, as separate jobs
check: api-check web-check

# The gate for what this branch changed against master (pre-push): web/ runs web-check,
# the backend runs api-check, openapi.json (the contract) or anything else runs both.
# Documentation alone (*.md outside web/) runs nothing.
check-changed base="origin/master":
    #!/usr/bin/env bash
    set -euo pipefail
    fork=$(git merge-base HEAD "{{ base }}")
    files=$( { git diff --name-only "$fork"; git ls-files --others --exclude-standard; } | sort -u)
    web=false; api=false
    while IFS= read -r file; do
        case "$file" in
            "") ;;
            openapi.json) web=true; api=true ;;
            web/*) web=true ;;
            *.md) ;;
            *) api=true ;;
        esac
    done <<< "$files"
    if ! $web && ! $api; then echo "check-changed: only documentation changed, nothing to check"; exit 0; fi
    $api && echo "check-changed: backend changed -> just api-check" && just api-check
    $web && echo "check-changed: web/ changed -> just web-check" && just web-check
    echo "check-changed: passed (api: $api, web: $web)"

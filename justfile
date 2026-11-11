# Mi Conjunto command runner. `just --list` shows every recipe.

# List the recipes
default:
    @just --list

# Install dependencies (from uv.lock) and enable the pre-push hook
setup:
    uv sync --locked
    git config core.hooksPath .githooks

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

downgrade revision="-1":
    uv run alembic downgrade {{ revision }}

# lint + types + coverage + audit
check: lint types coverage audit

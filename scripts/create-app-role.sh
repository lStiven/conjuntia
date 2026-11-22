#!/bin/sh
# Creates the application role and gives it DML-only privileges in $POSTGRES_DB.
#
# Roles are cluster-wide and carry a password, so no Alembic migration creates them.
# Needs POSTGRES_USER (the owner), POSTGRES_DB, APP_POSTGRES_USER and APP_POSTGRES_PASSWORD in
# the environment and a connection as the owner (PG* variables if not local). Compose runs it
# on a new volume; CI runs it as a step. It is idempotent and keeps existing data, so on an
# existing volume run: docker compose exec postgres /docker-entrypoint-initdb.d/create-app-role.sh
# The password never goes through argv: psql reads it from the environment (\getenv, psql 15+).
set -eu

grants="${APP_ROLE_GRANTS_SQL:-$(dirname "$0")/app-role-grants.sql}"

psql -v ON_ERROR_STOP=1 -v grants="$grants" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_user APP_POSTGRES_USER
\getenv app_password APP_POSTGRES_PASSWORD
\getenv db POSTGRES_DB
SELECT format('CREATE ROLE %I LOGIN', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user')
\gexec
-- Keep the plaintext password out of the server log, including on a failed statement.
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
-- Unconditional: a role that existed with more privileges is brought back to the minimum.
SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD %L',
              :'app_user', :'app_password')
\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'app_user')
\gexec
SELECT set_config('app.role_name', :'app_user', false) AS _
\gset
\i :grants
SQL

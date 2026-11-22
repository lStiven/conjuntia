#!/bin/sh
# Creates the application role and gives it DML-only privileges in $POSTGRES_DB, and the job
# worker role (BYPASSRLS, but its only privileges are a few columns of shared.job, granted by
# that table's migration to the group role mi_conjunto_job_worker, which it joins).
#
# Roles are cluster-wide and carry a password, so no Alembic migration creates them.
# Needs POSTGRES_USER (the owner), POSTGRES_DB, APP_POSTGRES_USER, APP_POSTGRES_PASSWORD,
# WORKER_POSTGRES_USER and WORKER_POSTGRES_PASSWORD in the environment and a connection as the owner (PG* variables if not local). Compose runs it
# on a new volume; CI runs it as a step. It is idempotent and keeps existing data, so on an
# existing volume run: docker compose exec postgres /docker-entrypoint-initdb.d/create-app-role.sh
# Creating a BYPASSRLS role needs a superuser, or (PostgreSQL 16+) a CREATEROLE role that has
# BYPASSRLS itself; check the hosting provider allows it (M15).
# The passwords never go through argv: psql reads it from the environment (\getenv, psql 15+).
set -eu

grants="${APP_ROLE_GRANTS_SQL:-$(dirname "$0")/app-role-grants.sql}"

psql -v ON_ERROR_STOP=1 -v grants="$grants" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_user APP_POSTGRES_USER
\getenv app_password APP_POSTGRES_PASSWORD
\getenv worker_user WORKER_POSTGRES_USER
\getenv worker_password WORKER_POSTGRES_PASSWORD
\getenv db POSTGRES_DB
-- Refuse before changing anything: the same name twice would give the application role
-- BYPASSRLS, or demote the owner.
SELECT :'app_user' <> current_user
       AND :'worker_user' NOT IN (current_user, :'app_user', 'mi_conjunto_job_worker')
       AND :'app_user' <> 'mi_conjunto_job_worker' AS roles_are_distinct
\gset
\if :roles_are_distinct
\else
DO $refuse$ BEGIN RAISE EXCEPTION 'POSTGRES_USER, APP_POSTGRES_USER and WORKER_POSTGRES_USER must name three different roles, none of them mi_conjunto_job_worker'; END $refuse$;
\endif
-- An existing worker role must hold nothing but its group: BYPASSRLS on top of another
-- membership (e.g. pg_read_all_data) or a direct grant would read every community.
SELECT NOT EXISTS (
           SELECT FROM pg_auth_members m
           JOIN pg_roles r ON r.oid = m.member JOIN pg_roles g ON g.oid = m.roleid
           WHERE r.rolname = :'worker_user' AND g.rolname <> 'mi_conjunto_job_worker')
       AND NOT EXISTS (
           SELECT FROM information_schema.table_privileges WHERE grantee = :'worker_user')
       AS worker_holds_nothing_else
\gset
\if :worker_holds_nothing_else
\else
DO $refuse$ BEGIN RAISE EXCEPTION 'The job worker role has other memberships or direct grants: revoke them first'; END $refuse$;
\endif
SELECT format('CREATE ROLE %I LOGIN', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user')
\gexec
SELECT format('CREATE ROLE %I LOGIN', :'worker_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'worker_user')
\gexec
-- Keep the plaintext password out of the server log, including on a failed statement.
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
-- Unconditional: a role that existed with more privileges is brought back to the minimum.
SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
              :'app_user', :'app_password')
\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'app_user')
\gexec
SELECT set_config('app.role_name', :'app_user', false) AS _
\gset
\i :grants
-- After the grants file, which creates the group role. The worker needs BYPASSRLS to find due
-- jobs of every community; its privileges stop it from reading anything else. The log
-- settings above still hold, so this password stays out of the log too.
SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT PASSWORD %L',
              :'worker_user', :'worker_password')
\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'worker_user')
\gexec
SELECT format('GRANT mi_conjunto_job_worker TO %I', :'worker_user')
\gexec
SQL

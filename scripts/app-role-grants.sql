-- Privileges of the application role. Plain SQL shared by scripts/create-app-role.sh (psql) and
-- tests/conftest.py (driver), so they cannot drift apart. Run it as the owner role, with the
-- role name in the `app.role_name` setting. Idempotent; safe on a database that already has data.
DO $grants$
DECLARE
    app_role text := current_setting('app.role_name');
    owned_schema text;
BEGIN
    -- Alembic's version table is created here (same definition as Alembic's) so that the
    -- default privileges below never reach it: the application role must not edit it.
    CREATE TABLE IF NOT EXISTS public.alembic_version (
        version_num varchar(32) NOT NULL,
        CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
    );

    -- Objects the owner creates from now on (migrations carry no GRANTs).
    EXECUTE format('ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO %I', app_role);
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I', app_role);
    EXECUTE format('ALTER DEFAULT PRIVILEGES GRANT USAGE, SELECT ON SEQUENCES TO %I', app_role);

    -- Objects that already exist (a volume created before the role): module schemas only.
    FOR owned_schema IN
        SELECT nspname FROM pg_namespace
        WHERE nspowner = current_user::regrole AND nspname NOT LIKE 'pg\_%'
              AND nspname <> 'information_schema'
    LOOP
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', owned_schema, app_role);
        EXECUTE format(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO %I',
            owned_schema, app_role);
        EXECUTE format(
            'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I', owned_schema, app_role);
    END LOOP;

    EXECUTE format('REVOKE ALL ON public.alembic_version FROM %I', app_role);

    -- Append-only audit tables: the application role inserts and reads, never rewrites or
    -- deletes. Their migration revokes the same on creation; this keeps a re-run from
    -- restoring UPDATE and DELETE through the GRANT ON ALL TABLES above.
    IF to_regclass('communities.coefficient_change') IS NOT NULL THEN
        EXECUTE format(
            'REVOKE UPDATE, DELETE ON communities.coefficient_change FROM %I', app_role);
    END IF;
    IF to_regclass('communities.rule_change') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON communities.rule_change FROM %I', app_role);
    END IF;
END
$grants$;

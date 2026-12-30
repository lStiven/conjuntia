-- Privileges of the application role, and the group role the job worker's grants hang from. Plain SQL shared by scripts/create-app-role.sh (psql) and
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

    -- Group role of the job worker (approved 2026-11-22). Fixed name, so the shared.job
    -- migration can grant it a few columns without knowing any environment's login role;
    -- scripts/create-app-role.sh makes the worker's login role a member. No login, no
    -- attributes: BYPASSRLS is a role attribute and is never inherited through a group.
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'mi_conjunto_job_worker') THEN
        CREATE ROLE mi_conjunto_job_worker NOLOGIN;
    END IF;
    ALTER ROLE mi_conjunto_job_worker
        NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;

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
    IF to_regclass('notifications.notification') IS NOT NULL THEN
        EXECUTE format(
            'REVOKE UPDATE, DELETE ON notifications.notification FROM %I', app_role);
    END IF;
    IF to_regclass('residents.change_log') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON residents.change_log FROM %I', app_role);
    END IF;
    -- A person and a relation are closed, never deleted (UPDATE stays).
    IF to_regclass('residents.person') IS NOT NULL THEN
        EXECUTE format('REVOKE DELETE ON residents.person FROM %I', app_role);
    END IF;
    IF to_regclass('residents.person_unit') IS NOT NULL THEN
        EXECUTE format('REVOKE DELETE ON residents.person_unit FROM %I', app_role);
    END IF;
    -- A role is created and never edited or deleted; an assignment is ended (two columns
    -- change), never deleted.
    IF to_regclass('residents.role') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON residents.role FROM %I', app_role);
        -- Only the permissions of a custom role are edited (a trigger refuses a system role);
        -- each edit is recorded in the append-only `residents.role_change`.
        -- Only once the history table (and with it the trigger on system roles) exists.
        IF to_regclass('residents.role_change') IS NOT NULL THEN
            EXECUTE format('GRANT UPDATE (permissions) ON residents.role TO %I', app_role);
        END IF;
    END IF;
    IF to_regclass('residents.role_change') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON residents.role_change FROM %I', app_role);
    END IF;
    IF to_regclass('residents.role_assignment') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON residents.role_assignment FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (valid_until, ended_by) ON residents.role_assignment TO %I', app_role);
    END IF;
    -- An outstanding item is only closed, never edited or deleted.
    IF to_regclass('account_status.outstanding_item') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON account_status.outstanding_item FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (valid_until, closed_by, closed_by_platform) '
            'ON account_status.outstanding_item TO %I', app_role);
    END IF;
    -- A file applied under an idempotency key is written once and never edited. The application
    -- role may delete it, but only through the retention clean-up of the upload repository
    -- (keys older than 30 days of the same community, under row-level security): approved
    -- 2026-12-08 so the table does not grow without end and nobody has to run a job.
    IF to_regclass('account_status.csv_upload') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE ON account_status.csv_upload FROM %I', app_role);
    END IF;
    -- A membership is written once, never edited or deleted.
    IF to_regclass('residents.membership') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON residents.membership FROM %I', app_role);
    END IF;
    -- A unit is never deleted: other modules keep its id without a foreign key.
    IF to_regclass('communities.unit') IS NOT NULL THEN
        EXECUTE format('REVOKE DELETE ON communities.unit FROM %I', app_role);
    END IF;
    -- An invitation is closed with used_at or superseded_at, never deleted (UPDATE stays).
    IF to_regclass('identity.invitation') IS NOT NULL THEN
        EXECUTE format('REVOKE DELETE ON identity.invitation FROM %I', app_role);
    END IF;
    -- An assembly is never deleted: a cancelled one keeps its row.
    IF to_regclass('assemblies.assembly') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.assembly FROM %I', app_role);
        -- The opening columns exist only from migration a4c7e0b35d96; before it nothing is
        -- granted (the migration grants them itself), so the script never fails on an older
        -- database.
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'assemblies' AND table_name = 'assembly'
                  AND column_name = 'attendance_seed'
        ) THEN
            EXECUTE format(
                'GRANT UPDATE (status, opened_at, rules, units_confirmed, coefficient_total, '
                'attendance_seed) '
                'ON assemblies.assembly TO %I', app_role);
        END IF;
        -- The instant an assembly closed exists from migration e8a1c4f79d20.
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'assemblies' AND table_name = 'assembly'
                  AND column_name = 'closed_at'
        ) THEN
            EXECUTE format('GRANT UPDATE (closed_at) ON assemblies.assembly TO %I', app_role);
        END IF;
    END IF;
    -- Attendance is written once: never edited, never deleted.
    IF to_regclass('assemblies.attendance') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.attendance FROM %I', app_role);
    END IF;
    -- The minutes are written once.
    IF to_regclass('assemblies.minutes') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.minutes FROM %I', app_role);
    END IF;
    -- A proxy is never deleted; only the columns that end it are updated.
    IF to_regclass('assemblies.proxy') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.proxy FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (status, ended_at, ended_by) ON assemblies.proxy TO %I', app_role);
    END IF;
    -- A proxy code is changed in place, never deleted nor handed to another person.
    IF to_regclass('assemblies.proxy_code') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.proxy_code FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (code, created_at) ON assemblies.proxy_code TO %I', app_role);
        -- When it was spent exists from migration e5b9d2f8a471.
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'assemblies' AND table_name = 'proxy_code'
                  AND column_name = 'used_at'
        ) THEN
            EXECUTE format('GRANT UPDATE (used_at) ON assemblies.proxy_code TO %I', app_role);
        END IF;
    END IF;
    -- Questions only move along, votes and participations are written once, a tally only
    -- counts up; nothing is deleted.
    IF to_regclass('assemblies.question') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.question FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (status, opened_at, closed_at, quorum_coefficient) '
            'ON assemblies.question TO %I', app_role);
        -- The official result exists from migration e8a1c4f79d20.
        IF EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'assemblies' AND table_name = 'question'
                  AND column_name = 'result'
        ) THEN
            EXECUTE format('GRANT UPDATE (result) ON assemblies.question TO %I', app_role);
        END IF;
    END IF;
    IF to_regclass('assemblies.vote') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.vote FROM %I', app_role);
    END IF;
    IF to_regclass('assemblies.participation') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.participation FROM %I', app_role);
    END IF;
    IF to_regclass('assemblies.tally') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.tally FROM %I', app_role);
        EXECUTE format('GRANT UPDATE (votes, coefficient) ON assemblies.tally TO %I', app_role);
    END IF;
    -- What an assembly copies when it opens is written once.
    IF to_regclass('assemblies.assembly_unit') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON assemblies.assembly_unit FROM %I', app_role);
    END IF;
    -- Gatehouse: a gate is never edited or deleted; a visitor is erased by an update, never
    -- deleted; a QR code is only voided (three columns); an entry is written once.
    IF to_regclass('gatehouse.gate') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.gate FROM %I', app_role);
    END IF;
    IF to_regclass('gatehouse.visitor') IS NOT NULL THEN
        EXECUTE format('REVOKE DELETE ON gatehouse.visitor FROM %I', app_role);
    END IF;
    IF to_regclass('gatehouse.visit_qr') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.visit_qr FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (status, voided_at, void_reason) ON gatehouse.visit_qr TO %I', app_role);
    END IF;
    IF to_regclass('gatehouse.temporary_pass') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.temporary_pass FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (status, voided_at, void_reason) ON gatehouse.temporary_pass TO %I',
            app_role);
    END IF;
    IF to_regclass('gatehouse.gate_event') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.gate_event FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (delivered_at, document_hmac) ON gatehouse.gate_event TO %I', app_role);
    END IF;
    IF to_regclass('gatehouse.package') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.package FROM %I', app_role);
        EXECUTE format(
            'GRANT UPDATE (delivered_at, delivered_to, delivered_by) ON gatehouse.package TO %I',
            app_role);
    END IF;
    IF to_regclass('gatehouse.short_code_failure') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.short_code_failure FROM %I', app_role);
    END IF;
    IF to_regclass('gatehouse.qr_entry') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON gatehouse.qr_entry FROM %I', app_role);
    END IF;
END
$grants$;

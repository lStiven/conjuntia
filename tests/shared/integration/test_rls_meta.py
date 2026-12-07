"""Meta-test (M4.3): every business table with `community_id` must be protected by RLS.

A future table cannot forget row-level security: the detector reads the catalog after
migrating to head and reports:

- a table with a `community_id` column lacking `ENABLE` + `FORCE ROW LEVEL SECURITY`;
- a table without a PERMISSIVE `FOR ALL` policy whose USING and WITH CHECK both equal the
  approved expression;
- any PERMISSIVE policy (any command) on such a table whose USING or WITH CHECK, where the
  command needs it, differs from the approved expression (e.g. `USING (true)` or a bare
  `current_setting(...) IS NOT NULL`);
- any view, materialized view or SECURITY DEFINER function in a business schema (they
  would run with the owner's rights or bypass RLS).

Comparison is textual: `pg_get_expr` output with whitespace removed must equal the
canonical form of the approved expression. Limits: a semantically equivalent but
differently written policy is reported (a false positive, fixed by writing it canonically);
the check does not prove the expression is the only thing a policy does. RESTRICTIVE
policies only narrow access, so they are not compared (but they never satisfy the "at least
one approved PERMISSIVE policy" rule). Partitions are checked like tables. Foreign tables
are not checked. All non-system schemas are scanned, except the scratch schemas this
file creates and cleans up.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Connection, Engine, text

# pg_get_expr output of the approved expression, whitespace removed.
CANONICAL = "(community_id=(NULLIF(current_setting('app.community_id'::text,true),''::text))::uuid)"
# The one approved exception (2026-11-30, M7): `shared.job` also holds global jobs, whose
# community_id is NULL, so its policy is `IS NOT DISTINCT FROM` the context.
GLOBAL_AWARE = (
    "(NOT(community_idISDISTINCTFROM(NULLIF(current_setting('app.community_id'::text,true),"
    "''::text))::uuid))"
)
# The second approved exception (2026-12-04, M8): `residents.membership` also has a SELECT
# policy by the caller's account, so an account finds its communities before any community
# context exists. It is allowed only on that table, only for SELECT, only with this text.
BY_ACCOUNT = "(account_id=(NULLIF(current_setting('app.account_id'::text,true),''::text))::uuid)"
EXCEPTIONS = {"shared.job": GLOBAL_AWARE}
EXTRA_SELECT = {"residents.membership": BY_ACCOUNT}
SCRATCH_PREFIX = "rls_meta_"

_NORMALIZED = "regexp_replace(pg_get_expr({column}, p.polrelid), '\\s', '', 'g')"
_EXTRA_SELECT = "(CAST(:extra_select AS jsonb) ->> (n.nspname || '.' || c.relname))"
_QUAL = _NORMALIZED.format(column="p.polqual")
_CHECK = _NORMALIZED.format(column="p.polwithcheck")

# The expression a table must carry: the approved one, or its approved exception.
_EXPECTED = "COALESCE(CAST(:exceptions AS jsonb) ->> (n.nspname || '.' || c.relname), :canonical)"

DETECTOR_SQL = text(
    f"""
    SELECT n.nspname || '.' || c.relname
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY(:schemas)
      AND c.relkind IN ('r', 'p')
      AND EXISTS (
          SELECT 1 FROM pg_attribute a
          WHERE a.attrelid = c.oid AND a.attname = 'community_id'
            AND a.attnum > 0 AND NOT a.attisdropped
      )
      AND (
          NOT (
              c.relrowsecurity AND c.relforcerowsecurity
              AND EXISTS (
                  SELECT 1 FROM pg_policy p
                  WHERE p.polrelid = c.oid AND p.polpermissive AND p.polcmd = '*'
                    AND {_QUAL} = {_EXPECTED} AND {_CHECK} = {_EXPECTED}
              )
          )
          OR EXISTS (
              SELECT 1 FROM pg_policy p
              WHERE p.polrelid = c.oid AND p.polpermissive
                AND (
                    (p.polcmd IN ('r', 'w', 'd', '*') AND {_QUAL} IS DISTINCT FROM {_EXPECTED}
                     AND NOT COALESCE(p.polcmd = 'r' AND {_QUAL} = {_EXTRA_SELECT}, false))
                    OR (p.polcmd IN ('a', 'w', '*') AND {_CHECK} IS DISTINCT FROM {_EXPECTED})
                )
          )
      )
    ORDER BY 1
    """
)

FORBIDDEN_SQL = text(
    """
    SELECT 'view ' || n.nspname || '.' || c.relname
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY(:schemas) AND c.relkind IN ('v', 'm')
    UNION ALL
    SELECT 'security definer ' || n.nspname || '.' || f.proname
    FROM pg_proc f JOIN pg_namespace n ON n.oid = f.pronamespace
    WHERE n.nspname = ANY(:schemas) AND f.prosecdef
    ORDER BY 1
    """
)

BUSINESS_SCHEMAS_SQL = text(
    """
    SELECT nspname FROM pg_namespace
    WHERE nspname NOT LIKE 'pg\\_%' AND nspname <> 'information_schema'
      AND nspname NOT LIKE :scratch
    ORDER BY 1
    """
)

POLICY = (
    "CREATE POLICY isolation ON {table} "
    "USING (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid) "
    "WITH CHECK (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid)"
)


def unprotected_tables(
    connection: Connection,
    schemas: list[str],
    extra_select: dict[str, str] | None = None,
) -> list[str]:
    """Tables in `schemas` with a `community_id` column but incomplete RLS protection."""
    return list(
        connection.execute(
            DETECTOR_SQL,
            {
                "schemas": schemas,
                "canonical": CANONICAL,
                "exceptions": json.dumps(EXCEPTIONS),
                "extra_select": json.dumps(EXTRA_SELECT if extra_select is None else extra_select),
            },
        ).scalars()
    )


def forbidden_objects(connection: Connection, schemas: list[str]) -> list[str]:
    """Views, materialized views and SECURITY DEFINER functions in `schemas`."""
    return list(connection.execute(FORBIDDEN_SQL, {"schemas": schemas}).scalars())


def business_schemas(connection: Connection) -> list[str]:
    scratch = SCRATCH_PREFIX.replace("_", "\\_") + "%"
    return list(connection.execute(BUSINESS_SCHEMAS_SQL, {"scratch": scratch}).scalars())


def test_every_community_scoped_table_has_forced_rls(owner_engine: Engine) -> None:
    with owner_engine.connect() as connection:
        schemas = business_schemas(connection)
        assert "communities" in schemas
        assert unprotected_tables(connection, schemas) == []


def test_business_schemas_have_no_views_or_security_definer_functions(
    owner_engine: Engine,
) -> None:
    with owner_engine.connect() as connection:
        assert forbidden_objects(connection, business_schemas(connection)) == []


@pytest.fixture
def scratch_schema(owner_engine: Engine) -> Iterator[str]:
    name = f"{SCRATCH_PREFIX}{uuid4().hex[:8]}"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {name}"))
    yield name
    with owner_engine.begin() as connection:
        connection.execute(text(f"DROP SCHEMA {name} CASCADE"))


def _detect(owner_engine: Engine, schema: str) -> list[str]:
    with owner_engine.connect() as connection:
        return unprotected_tables(connection, [schema])


def test_detector_reports_table_without_rls(owner_engine: Engine, scratch_schema: str) -> None:
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {scratch_schema}.t (community_id uuid)"))
    assert _detect(owner_engine, scratch_schema) == [f"{scratch_schema}.t"]


def test_detector_reports_enable_without_force(owner_engine: Engine, scratch_schema: str) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
        connection.execute(text(POLICY.format(table=table)))
        connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_reports_forced_rls_without_policy(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
        connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        connection.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_reports_policy_missing_with_check(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
        connection.execute(
            text(
                f"CREATE POLICY isolation ON {table} "
                "USING (community_id = NULLIF(current_setting('app.community_id', true), '')::uuid)"
            )
        )
        connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        connection.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_accepts_protected_table_and_ignores_unscoped_ones(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
        connection.execute(text(POLICY.format(table=table)))
        connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        connection.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        connection.execute(text(f"CREATE TABLE {scratch_schema}.global_table (id uuid)"))
    assert _detect(owner_engine, scratch_schema) == []


def test_detector_covers_partitioned_tables_and_partitions(
    owner_engine: Engine, scratch_schema: str
) -> None:
    s = scratch_schema
    with owner_engine.begin() as connection:
        connection.execute(
            text(f"CREATE TABLE {s}.p (community_id uuid) PARTITION BY HASH (community_id)")
        )
        connection.execute(
            text(f"CREATE TABLE {s}.p0 PARTITION OF {s}.p FOR VALUES WITH (MODULUS 1, REMAINDER 0)")
        )
    assert _detect(owner_engine, s) == [f"{s}.p", f"{s}.p0"]


def _protect(connection: Connection, table: str) -> None:
    connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
    connection.execute(text(POLICY.format(table=table)))
    connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    connection.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))


def test_detector_reports_a_second_permissive_policy_that_opens_everything(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(text(f"CREATE POLICY open_read ON {table} FOR SELECT USING (true)"))
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_reports_a_policy_that_only_checks_the_setting_is_present(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(
            text(
                f"CREATE POLICY weak ON {table} FOR SELECT "
                "USING (current_setting('app.community_id', true) IS NOT NULL)"
            )
        )
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_reports_a_permissive_insert_policy_with_open_check(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(
            text(f"CREATE POLICY open_insert ON {table} FOR INSERT WITH CHECK (true)")
        )
    assert _detect(owner_engine, scratch_schema) == [table]


def test_detector_does_not_flag_restrictive_policies(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(
            text(
                f"CREATE POLICY only_active ON {table} AS RESTRICTIVE "
                "FOR SELECT USING (community_id IS NOT NULL)"
            )
        )
    assert _detect(owner_engine, scratch_schema) == []


def test_detector_reports_restrictive_only_table(owner_engine: Engine, scratch_schema: str) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {table} (community_id uuid)"))
        connection.execute(
            text(f"CREATE POLICY r ON {table} AS RESTRICTIVE USING (community_id IS NOT NULL)")
        )
        connection.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        connection.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    assert _detect(owner_engine, scratch_schema) == [table]


def test_forbidden_objects_reports_views_matviews_and_security_definer(
    owner_engine: Engine, scratch_schema: str
) -> None:
    s = scratch_schema
    with owner_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE {s}.t (id int)"))
        connection.execute(text(f"CREATE VIEW {s}.v AS SELECT id FROM {s}.t"))
        connection.execute(text(f"CREATE MATERIALIZED VIEW {s}.m AS SELECT id FROM {s}.t"))
        connection.execute(
            text(f"CREATE FUNCTION {s}.f() RETURNS int LANGUAGE sql SECURITY DEFINER AS 'SELECT 1'")
        )
        connection.execute(text(f"CREATE FUNCTION {s}.g() RETURNS int LANGUAGE sql AS 'SELECT 1'"))
    with owner_engine.connect() as connection:
        assert forbidden_objects(connection, [s]) == [
            f"security definer {s}.f",
            f"view {s}.m",
            f"view {s}.v",
        ]


def test_business_schema_scan_skips_system_and_scratch_schemas(
    owner_engine: Engine, scratch_schema: str
) -> None:
    with owner_engine.connect() as connection:
        schemas = business_schemas(connection)
    assert scratch_schema not in schemas
    assert "information_schema" not in schemas
    assert not any(name.startswith("pg_") for name in schemas)


BY_ACCOUNT_POLICY = (
    "CREATE POLICY by_account ON {table} FOR SELECT "
    "USING (account_id = NULLIF(current_setting('app.account_id', true), '')::uuid)"
)


def test_detector_accepts_the_by_account_select_policy_only_on_its_table(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(text(f"ALTER TABLE {table} ADD COLUMN account_id uuid"))
        connection.execute(text(BY_ACCOUNT_POLICY.format(table=table)))
    with owner_engine.connect() as connection:
        assert unprotected_tables(connection, [scratch_schema]) == [table]
        assert unprotected_tables(connection, [scratch_schema], {table: BY_ACCOUNT}) == []


def test_the_by_account_policy_cannot_be_a_write_policy(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(text(f"ALTER TABLE {table} ADD COLUMN account_id uuid"))
        connection.execute(
            text(
                f"CREATE POLICY by_account ON {table} FOR ALL "
                "USING (account_id = NULLIF(current_setting('app.account_id', true), '')::uuid)"
            )
        )
    with owner_engine.connect() as connection:
        assert unprotected_tables(connection, [scratch_schema], {table: BY_ACCOUNT}) == [table]


def test_a_select_policy_without_a_condition_is_not_the_by_account_exception(
    owner_engine: Engine, scratch_schema: str
) -> None:
    table = f"{scratch_schema}.t"
    with owner_engine.begin() as connection:
        _protect(connection, table)
        connection.execute(text(f"CREATE POLICY bare ON {table} FOR INSERT WITH CHECK (true)"))
        connection.execute(text(f"CREATE POLICY bare_read ON {table} FOR SELECT USING (true)"))
    with owner_engine.connect() as connection:
        assert unprotected_tables(connection, [scratch_schema]) == [table]

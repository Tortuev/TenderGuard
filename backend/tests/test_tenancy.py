import os
from uuid import uuid4

import psycopg
import pytest
from conftest import insert
from psycopg import sql
from psycopg.errors import InsufficientPrivilege

from app.db.migrate import load_migrations, migrate
from app.db.tenancy import organization_transaction

pytestmark = pytest.mark.database


@pytest.fixture
def runtime(db):
    schema = db.execute("SELECT current_schema()").fetchone()[0]
    login = "tg_runtime_test_" + uuid4().hex
    password = uuid4().hex
    role = sql.Identifier(login)
    db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))
    try:
        db.execute(sql.SQL("GRANT tenderguard_runtime TO {} WITH INHERIT TRUE").format(role))
        with psycopg.connect(
            os.environ["TEST_DATABASE_URL"],
            user=login,
            password=password,
            autocommit=True,
            connect_timeout=5,
        ) as conn:
            conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            yield conn
    finally:
        db.execute(sql.SQL("DROP ROLE {}").format(role))


@pytest.fixture
def tenants(db, tenant_factory):
    tenant_a, tenant_b = tenant_factory(), tenant_factory()
    for tenant in (tenant_a, tenant_b):
        insert(
            db,
            "processing_jobs",
            organization_id=tenant.organization,
            kind="ingestion",
            document_version_id=tenant.version,
            idempotency_key="synthetic-upload",
        )
    return tenant_a, tenant_b


def test_all_organization_tables_enforce_rls(db, runtime, tenants):
    tenant_a, tenant_b = tenants
    # Find all tenant tables independently of the migration's explicit allowlist.
    tables = db.execute(
        """
        SELECT c.relname, a.attname, c.relrowsecurity, c.relforcerowsecurity,
               pg_has_role('tenderguard_runtime', c.relowner, 'MEMBER')
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        JOIN pg_attribute AS a ON a.attrelid = c.oid
        WHERE n.nspname = current_schema() AND c.relkind = 'r' AND NOT a.attisdropped
          AND (a.attname = 'organization_id' OR (c.relname = 'organizations' AND a.attname = 'id'))
        """
    ).fetchall()
    assert len(tables) >= 15

    for table, column, enabled, forced, owns_table in tables:
        assert enabled and forced and not owns_table, table
        select_orgs = sql.SQL("SELECT DISTINCT {} FROM {}").format(
            sql.Identifier(column), sql.Identifier(table)
        )
        assert set(db.execute(select_orgs)) == {(tenant_a.organization,), (tenant_b.organization,)}
        assert runtime.execute(select_orgs).fetchall() == [], table
        for tenant in (tenant_a, tenant_b):
            with organization_transaction(runtime, tenant.organization):
                assert runtime.execute(select_orgs).fetchall() == [(tenant.organization,)], table


def test_runtime_role_has_no_elevated_privileges(db, runtime):
    assert (
        db.execute(
            "SELECT rolcanlogin, rolsuper, rolbypassrls, "
            "rolcreaterole, rolcreatedb, rolreplication "
            "FROM pg_roles WHERE rolname = 'tenderguard_runtime'"
        ).fetchone()
        == (False,) * 6
    )
    for statement in (
        "SELECT * FROM users",
        "SELECT * FROM schema_migrations",
        "CREATE TABLE unexpected_table (id uuid)",
        "TRUNCATE tenders",
        "ALTER TABLE tenders DISABLE ROW LEVEL SECURITY",
    ):
        with pytest.raises(InsufficientPrivilege):
            runtime.execute(statement)


def test_tender_reads_are_scoped(runtime, tenants):
    tenant_a, tenant_b = tenants
    with organization_transaction(runtime, tenant_a.organization):
        assert runtime.execute("SELECT id FROM tenders").fetchall() == [(tenant_a.tender,)]
        foreign_tender = runtime.execute("SELECT id FROM tenders WHERE id = %s", (tenant_b.tender,))
        assert foreign_tender.fetchone() is None


def test_tender_writes_cannot_cross_organizations(runtime, tenants):
    tenant_a, tenant_b = tenants
    with organization_transaction(runtime, tenant_a.organization):
        own_tender = insert(
            runtime, "tenders", organization_id=tenant_a.organization, title="Own tender"
        )
        assert (
            runtime.execute(
                "UPDATE tenders SET title = 'Updated' WHERE id = %s", (own_tender,)
            ).rowcount
            == 1
        )
        assert (
            runtime.execute(
                "UPDATE tenders SET title = 'Foreign update' WHERE id = %s", (tenant_b.tender,)
            ).rowcount
            == 0
        )
        foreign_delete = runtime.execute("DELETE FROM tenders WHERE id = %s", (tenant_b.tender,))
        assert foreign_delete.rowcount == 0
        with pytest.raises(InsufficientPrivilege), runtime.transaction():
            insert(
                runtime, "tenders", organization_id=tenant_b.organization, title="Foreign insert"
            )
        with pytest.raises(InsufficientPrivilege), runtime.transaction():
            runtime.execute(
                "UPDATE tenders SET organization_id = %s WHERE id = %s",
                (tenant_b.organization, own_tender),
            )
    with organization_transaction(runtime, tenant_b.organization):
        assert runtime.execute("SELECT id, title FROM tenders").fetchall() == [
            (tenant_b.tender, "Synthetic tender")
        ]


def test_reused_connection_clears_context_after_commit_and_rollback(runtime, tenants):
    tenant_a, tenant_b = tenants
    with organization_transaction(runtime, tenant_a.organization):
        assert runtime.execute("SELECT id FROM tenders").fetchall() == [(tenant_a.tender,)]
        with pytest.raises(ValueError, match="idle autocommit"):
            with organization_transaction(runtime, tenant_b.organization):
                pytest.fail("Nested organization context should not start")
    assert runtime.execute("SELECT id FROM tenders").fetchall() == []
    with pytest.raises(InsufficientPrivilege):
        insert(runtime, "tenders", organization_id=tenant_a.organization, title="Missing context")

    with (
        pytest.raises(RuntimeError, match="synthetic rollback"),
        organization_transaction(runtime, tenant_b.organization),
    ):
        assert runtime.execute("SELECT id FROM tenders").fetchall() == [(tenant_b.tender,)]
        raise RuntimeError("synthetic rollback")
    assert runtime.execute("SELECT id FROM tenders").fetchall() == []


def test_migration_protects_existing_rows(connection, tmp_path):
    for migration in load_migrations()[:2]:
        (tmp_path / migration.filename).write_text(migration.sql, encoding="utf-8")
    migrate(connection, tmp_path)
    organization = insert(connection, "organizations", name="Existing organization")
    assert migrate(connection) == ["0003_organization_rls.sql"]
    try:
        connection.execute("SET ROLE tenderguard_runtime")
        assert connection.execute("SELECT id FROM organizations").fetchall() == []
        with organization_transaction(connection, organization):
            rows = connection.execute("SELECT id FROM organizations").fetchall()
            assert rows == [(organization,)]
    finally:
        connection.execute("RESET ROLE")

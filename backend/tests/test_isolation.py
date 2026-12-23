"""TG-C14: acceptance checks for the currently available isolation boundaries.

File, report, retrieval and cache API cases must be added when those services exist.
These tests do not claim complete AC-01 through AC-05 coverage.
"""

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from app import auth
from app.db.tenancy import organization_transaction
from app.main import CSRF_HEADER, SESSION_COOKIE, Settings, create_app
from app.oidc import OIDCSettings, OpenIDConnect

pytestmark = pytest.mark.database
ORIGIN = "https://app.tenderguard.test"


@pytest.fixture
def two_organizations(tenant_factory):
    return tenant_factory(), tenant_factory()


@pytest.fixture
def isolation_client(db, database_login):
    identity_dsn = database_login("tenderguard_identity")
    runtime_dsn = database_login("tenderguard_runtime")
    settings = Settings(ORIGIN, identity_dsn, runtime_dsn)
    oidc = OpenIDConnect(
        OIDCSettings(
            "https://issuer.tenderguard.test",
            "synthetic-client",
            "synthetic-oidc-secret",
            ORIGIN + "/auth/callback",
        )
    )
    with TestClient(create_app(settings, oidc), base_url=ORIGIN) as client:

        def sign_in(user_id):
            # Provision a real opaque session, without exercising the OIDC exchange again.
            subject = db.execute(
                "SELECT external_subject FROM users WHERE id = %s", (user_id,)
            ).fetchone()[0]
            with psycopg.connect(identity_dsn, autocommit=True) as identity:
                token = auth.create_session(identity, subject, None)
            assert token is not None
            client.cookies.set(SESSION_COOKIE, token)
            return {"Origin": ORIGIN, CSRF_HEADER: auth.csrf_token(token)}

        yield client, sign_in


@pytest.mark.parametrize(
    ("table", "attribute"),
    [
        ("documents", "document"),
        ("document_versions", "version"),
        ("chunks", "chunk"),
        ("analysis_runs", "run"),
        ("requirements", "requirement"),
        ("findings", "finding"),
    ],
)
def test_ac01_ac05_foreign_object_ids_are_invisible(
    two_organizations, database_login, table, attribute
):
    """Database portion: foreign and nonexistent IDs produce the same empty result."""
    first, second = two_organizations
    query = sql.SQL("SELECT id FROM {} WHERE id = %s").format(sql.Identifier(table))
    with psycopg.connect(database_login("tenderguard_runtime"), autocommit=True) as runtime:
        for own, other in ((first, second), (second, first)):
            with organization_transaction(runtime, own.organization):
                own_id, foreign_id = getattr(own, attribute), getattr(other, attribute)
                assert runtime.execute(query, (own_id,)).fetchone() == (own_id,)
                foreign = runtime.execute(query, (foreign_id,)).fetchone()
                absent = runtime.execute(query, (uuid4(),)).fetchone()
                assert foreign is None and absent is None
        assert runtime.execute(query, (getattr(first, attribute),)).fetchone() is None


def test_ac02_nonmember_cannot_read_or_write_organization(db, two_organizations, isolation_client):
    first, second = two_organizations
    client, sign_in = isolation_client
    headers = sign_in(first.user)
    base = "/api/v1/organizations"
    assert client.get(f"{base}/{first.organization}").status_code == 200

    before = db.execute("SELECT id, organization_id, title FROM tenders ORDER BY id").fetchall()
    foreign = client.get(f"{base}/{second.organization}")
    absent = client.get(f"{base}/{uuid4()}")
    assert foreign.status_code == absent.status_code == 404
    assert foreign.json() == absent.json()
    foreign_write = client.post(
        f"{base}/{second.organization}/tenders", json={"title": "Blocked"}, headers=headers
    )
    absent_write = client.post(
        f"{base}/{uuid4()}/tenders", json={"title": "Blocked"}, headers=headers
    )
    assert foreign_write.status_code == absent_write.status_code == 404
    assert foreign_write.json() == absent_write.json()
    assert db.execute("SELECT id, organization_id, title FROM tenders ORDER BY id").fetchall() == (
        before
    )


def test_ac03_viewer_cannot_create_tender(db, two_organizations, isolation_client):
    first, second = two_organizations
    client, sign_in = isolation_client
    db.execute(
        "INSERT INTO memberships (organization_id, user_id, role) VALUES (%s, %s, 'viewer')",
        (second.organization, first.user),
    )
    headers = sign_in(first.user)
    path = f"/api/v1/organizations/{second.organization}"
    assert client.get(path).json()["role"] == "viewer"
    before = db.execute("SELECT id, organization_id, title FROM tenders ORDER BY id").fetchall()
    rejected = client.post(
        path + "/tenders",
        json={"title": "Blocked viewer write"},
        headers={**headers, "X-Role": "owner", "X-Organization-Id": str(first.organization)},
    )
    assert rejected.status_code == 403
    assert db.execute("SELECT id, organization_id, title FROM tenders ORDER BY id").fetchall() == (
        before
    )

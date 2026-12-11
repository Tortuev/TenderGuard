import base64
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
import psycopg
import pytest
from conftest import insert
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege

from app.auth import subject_key, token_digest
from app.main import CSRF_HEADER, LOGIN_COOKIE, SESSION_COOKIE, Settings, create_app
from app.oidc import OIDCSettings, OpenIDConnect

pytestmark = pytest.mark.database
ORIGIN = "https://app.tenderguard.test"
ISSUER = "https://issuer.tenderguard.test"
CLIENT_ID = "tenderguard-fixture"
SUBJECT = "synthetic-user"


class SyntheticIssuer:
    def __init__(self, signing_key):
        self.signing_key = signing_key
        self.claims = {}
        self.authorization = {}
        self.code_exchanges = 0
        self.subject = SUBJECT
        self.break_signature = False

    def request(self, request):
        path = request.url.path
        if path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": ISSUER + "/authorize",
                    "token_endpoint": ISSUER + "/token",
                    "jwks_uri": ISSUER + "/keys",
                },
            )
        if path == "/keys":
            key = jwt.algorithms.RSAAlgorithm.to_jwk(self.signing_key.public_key(), as_dict=True)
            return httpx.Response(200, json={"keys": [{**key, "kid": "fixture", "use": "sig"}]})

        assert path == "/token" and request.method == "POST"
        assert request.headers["Authorization"].startswith("Basic ")
        params = parse_qs(request.content.decode())
        assert params["grant_type"] == ["authorization_code"]
        assert params["code"] == ["synthetic-authorization-code"]
        assert params["redirect_uri"] == [ORIGIN + "/auth/callback"]
        challenge = base64.urlsafe_b64encode(sha256(params["code_verifier"][0].encode()).digest())
        assert self.authorization["code_challenge"] == challenge.rstrip(b"=").decode()
        self.code_exchanges += 1
        now = datetime.now(UTC)
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": self.subject,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "nonce": self.authorization["nonce"],
            **self.claims,
        }
        token = jwt.encode(claims, self.signing_key, algorithm="RS256", headers={"kid": "fixture"})
        if self.break_signature:
            header, payload, signature = token.split(".")
            replacement = "B" if signature[0] == "A" else "A"
            token = ".".join((header, payload, replacement + signature[1:]))
        return httpx.Response(200, json={"id_token": token, "access_token": "unused-fixture-token"})


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def issuer(signing_key):
    return SyntheticIssuer(signing_key)


@pytest.fixture
def settings(database_login):
    return Settings(
        ORIGIN, database_login("tenderguard_identity"), database_login("tenderguard_runtime")
    )


@pytest.fixture
def client(settings, issuer):
    oidc = OpenIDConnect(
        OIDCSettings(ISSUER, CLIENT_ID, "synthetic-oidc-secret", ORIGIN + "/auth/callback"),
        transport=httpx.MockTransport(issuer.request),
    )
    with TestClient(create_app(settings, oidc), base_url=ORIGIN, follow_redirects=False) as client:
        yield client


@pytest.fixture
def account(db):
    user = insert(db, "users", external_subject=subject_key(ISSUER, SUBJECT))
    other_user = insert(db, "users", external_subject=subject_key(ISSUER, "another-user"))
    first = insert(db, "organizations", name="Synthetic A")
    second = insert(db, "organizations", name="Synthetic B")
    db.execute(
        "INSERT INTO memberships (organization_id, user_id, role) "
        "VALUES (%s, %s, 'owner'), (%s, %s, 'viewer'), (%s, %s, 'owner')",
        (first, user, second, user, second, other_user),
    )
    return user, first, second


def start_login(client, issuer):
    response = client.get("/auth/login")
    assert response.status_code == 303
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(LOGIN_COOKIE + "=") and "Secure" in cookie and "HttpOnly" in cookie
    assert "SameSite=lax" in cookie and "Domain=" not in cookie
    redirect = urlsplit(response.headers["location"])
    assert f"{redirect.scheme}://{redirect.netloc}{redirect.path}" == ISSUER + "/authorize"
    issuer.authorization = {key: value[0] for key, value in parse_qs(redirect.query).items()}
    assert issuer.authorization["code_challenge_method"] == "S256"
    assert issuer.authorization["scope"] == "openid"
    return {"state": issuer.authorization["state"], "code": "synthetic-authorization-code"}


def sign_in(client, issuer):
    response = client.get("/auth/callback", params=start_login(client, issuer))
    assert response.status_code == 303
    assert response.headers["location"] == "/auth/session"
    session_cookie = next(
        value
        for value in response.headers.get_list("set-cookie")
        if value.startswith(SESSION_COOKIE)
    )
    for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/", "Max-Age=28800"):
        assert flag in session_cookie
    assert "Domain=" not in session_cookie
    return client.cookies[SESSION_COOKIE]


def csrf_headers(client):
    response = client.get("/auth/session")
    assert response.status_code == 200
    return {"Origin": ORIGIN, CSRF_HEADER: response.json()["csrf_token"]}


def organization_path(organization):
    return f"/api/v1/organizations/{organization}"


def test_sign_in_and_current_roles_for_two_organizations(db, client, issuer, account):
    user, first, second = account
    assert client.get(organization_path(first)).status_code == 401
    assert client.get("/auth/session").status_code == 401
    token = sign_in(client, issuer)
    session_row = db.execute("SELECT session_digest, user_id FROM auth_sessions").fetchone()
    assert session_row == (token_digest(token), user)
    identity = client.get("/auth/session").json()
    assert identity["user_id"] == str(user)
    assert [(item["organization_id"], item["role"]) for item in identity["organizations"]] == [
        (str(first), "owner"),
        (str(second), "viewer"),
    ]
    assert client.get(organization_path(first)).json()["role"] == "owner"
    assert client.get(organization_path(second)).json()["role"] == "viewer"

    headers = csrf_headers(client)
    rejected = client.post(
        organization_path(second) + "/tenders",
        json={"title": "Blocked tender"},
        headers={**headers, "X-Role": "owner", "X-Organization-Id": str(first)},
    )
    assert rejected.status_code == 403
    created = client.post(
        organization_path(first) + "/tenders", json={"title": "Allowed tender"}, headers=headers
    )
    assert created.status_code == 201
    assert db.execute("SELECT organization_id FROM tenders").fetchall() == [(first,)]

    db.execute(
        "UPDATE memberships SET role = 'member' WHERE user_id = %s AND organization_id = %s",
        (user, second),
    )
    assert client.get(organization_path(second)).json()["role"] == "member"
    member_write = client.post(
        organization_path(second) + "/tenders", json={"title": "Member tender"}, headers=headers
    )
    assert member_write.status_code == 201
    assert set(db.execute("SELECT organization_id FROM tenders")) == {(first,), (second,)}

    db.execute(
        "UPDATE memberships SET active = false WHERE user_id = %s AND organization_id = %s",
        (user, second),
    )
    hidden = client.get(organization_path(second))
    absent = client.get(organization_path(uuid4()))
    assert hidden.status_code == absent.status_code == 404
    assert hidden.json() == absent.json()
    assert len(client.get("/auth/session").json()["organizations"]) == 1

    db.execute(
        "UPDATE memberships SET role = 'viewer' WHERE user_id = %s AND organization_id = %s",
        (user, first),
    )
    assert (
        client.post(
            organization_path(first) + "/tenders", json={"title": "Now blocked"}, headers=headers
        ).status_code
        == 403
    )
    assert db.execute("SELECT count(*) FROM tenders").fetchone() == (2,)


def test_csrf_origin_and_logout_invalidate_session(db, client, issuer, account):
    _, organization, _ = account
    token = sign_in(client, issuer)
    headers = csrf_headers(client)
    url = organization_path(organization) + "/tenders"
    assert (
        client.post(url, json={"title": "Missing token"}, headers={"Origin": ORIGIN}).status_code
        == 403
    )
    assert (
        client.post(
            url, json={"title": "Other origin"}, headers={**headers, "Origin": ISSUER}
        ).status_code
        == 403
    )
    assert client.post("/auth/logout", headers={"Origin": ORIGIN}).status_code == 403
    assert db.execute("SELECT count(*) FROM tenders").fetchone() == (0,)

    response = client.post("/auth/logout", headers=headers)
    assert response.status_code == 204 and "Max-Age=0" in response.headers["set-cookie"]
    assert SESSION_COOKIE not in client.cookies
    client.cookies.set(SESSION_COOKIE, token)
    assert client.get("/auth/session").status_code == 401
    assert db.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)


def test_login_rotation_and_server_side_expiry(db, client, issuer, account):
    initial = sign_in(client, issuer)
    rotated = sign_in(client, issuer)
    assert rotated != initial
    assert db.execute("SELECT session_digest FROM auth_sessions").fetchall() == [
        (token_digest(rotated),)
    ]
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, initial)
    assert client.get("/auth/session").status_code == 401
    db.execute("UPDATE auth_sessions SET expires_at = now()")
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, rotated)
    assert client.get("/auth/session").status_code == 401


def test_callback_binds_browser_and_state_and_consumes_attempt(client, issuer, account):
    params = start_login(client, issuer)
    browser = client.cookies[LOGIN_COOKIE]
    assert client.get("/auth/callback", params={**params, "state": "wrong"}).status_code == 401
    client.cookies.clear()
    assert client.get("/auth/callback", params=params).status_code == 401
    assert issuer.code_exchanges == 0

    client.cookies.set(LOGIN_COOKIE, browser)
    assert client.get("/auth/callback", params=params).status_code == 303
    client.cookies.set(LOGIN_COOKIE, browser)
    assert client.get("/auth/callback", params=params).status_code == 401
    assert issuer.code_exchanges == 1


def test_expired_login_attempt_is_rejected(db, client, issuer, account):
    params = start_login(client, issuer)
    db.execute("UPDATE auth_login_attempts SET expires_at = now()")
    assert client.get("/auth/callback", params=params).status_code == 401
    assert issuer.code_exchanges == 0


@pytest.mark.parametrize("fault", ["issuer", "audience", "nonce", "expiry", "signature", "azp"])
def test_callback_rejects_invalid_signed_identity(db, client, issuer, account, fault):
    invalid_claims = {
        "issuer": {"iss": "https://other-issuer.test"},
        "audience": {"aud": "other-client"},
        "nonce": {"nonce": "wrong-nonce"},
        "expiry": {"exp": 0},
        "azp": {"aud": [CLIENT_ID, "other-client"], "azp": "other-client"},
    }
    issuer.claims = invalid_claims.get(fault, {})
    issuer.break_signature = fault == "signature"
    response = client.get("/auth/callback", params=start_login(client, issuer))
    assert response.status_code == 401
    assert SESSION_COOKIE not in client.cookies
    assert db.execute("SELECT count(*) FROM auth_sessions").fetchone() == (0,)


def test_verified_but_unprovisioned_subject_cannot_sign_in(client, issuer, account):
    issuer.subject = "not-enrolled"
    response = client.get("/auth/callback", params=start_login(client, issuer))
    assert response.status_code == 403
    assert SESSION_COOKIE not in client.cookies


def test_identity_role_cannot_touch_tenders_or_administer_memberships(settings):
    with psycopg.connect(settings.identity_database_url, autocommit=True) as conn:
        for statement in (
            "SELECT * FROM tenders",
            "UPDATE memberships SET role = 'owner'",
            "INSERT INTO users (external_subject) VALUES ('untrusted')",
            "SELECT * FROM schema_migrations",
        ):
            with pytest.raises(InsufficientPrivilege):
                conn.execute(statement)


def test_api_rejects_migration_credentials(settings, issuer):
    oidc = OpenIDConnect(
        OIDCSettings(ISSUER, CLIENT_ID, "synthetic-oidc-secret", ORIGIN + "/auth/callback"),
        transport=httpx.MockTransport(issuer.request),
    )
    invalid = Settings(ORIGIN, settings.identity_database_url, os.environ["TEST_DATABASE_URL"])
    with (
        pytest.raises(RuntimeError, match="dedicated, unprivileged tenderguard_runtime login"),
        TestClient(create_app(invalid, oidc), base_url=ORIGIN),
    ):
        pytest.fail("The API accepted migration credentials")

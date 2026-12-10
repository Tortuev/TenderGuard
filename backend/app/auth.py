"""Opaque sessions, OIDC login attempts, and current membership lookups."""

import json
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from uuid import UUID

import psycopg

LOGIN_LIFETIME = timedelta(minutes=10)
SESSION_LIFETIME = timedelta(hours=8)
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class Membership:
    organization_id: UUID
    name: str
    role: str


def new_token() -> str:
    return secrets.token_urlsafe(32)


def subject_key(issuer: str, subject: str) -> str:
    """Canonical key for provisioning an account with a verified provider subject."""
    pair = json.dumps([issuer, subject], separators=(",", ":")).encode("ascii")
    return "oidc:" + sha256(pair).hexdigest()


def token_digest(token: str | None) -> bytes | None:
    if token is None or TOKEN_PATTERN.fullmatch(token) is None:
        return None
    return sha256(token.encode("ascii")).digest()


def csrf_token(session: str) -> str:
    return sha256(b"tenderguard-csrf\x00" + session.encode("ascii")).hexdigest()


def csrf_matches(session: str, supplied: str | None) -> bool:
    return supplied is not None and secrets.compare_digest(
        csrf_token(session).encode("ascii"), supplied.encode("utf-8")
    )


def create_login_attempt(
    conn: psycopg.Connection, browser: str, state: str, nonce: str, verifier: str
) -> None:
    with conn.transaction():
        conn.execute("DELETE FROM auth_login_attempts WHERE expires_at <= now()")
        conn.execute(
            "INSERT INTO auth_login_attempts "
            "(browser_digest, state_digest, nonce, code_verifier, expires_at) "
            "VALUES (%s, %s, %s, %s, now() + %s)",
            (token_digest(browser), token_digest(state), nonce, verifier, LOGIN_LIFETIME),
        )


def consume_login_attempt(
    conn: psycopg.Connection, browser: str | None, state: str | None
) -> tuple[str, str] | None:
    return conn.execute(
        "DELETE FROM auth_login_attempts WHERE browser_digest = %s AND state_digest = %s "
        "AND expires_at > now() RETURNING nonce, code_verifier",
        (token_digest(browser), token_digest(state)),
    ).fetchone()


def create_session(
    conn: psycopg.Connection, identity: str, previous_session: str | None
) -> str | None:
    token = new_token()
    with conn.transaction():
        user = conn.execute(
            "SELECT id FROM users WHERE external_subject = %s", (identity,)
        ).fetchone()
        if user is None:
            return None
        conn.execute("DELETE FROM auth_sessions WHERE expires_at <= now()")
        revoke_session(conn, previous_session)
        conn.execute(
            "INSERT INTO auth_sessions (session_digest, user_id, expires_at) "
            "VALUES (%s, %s, now() + %s)",
            (token_digest(token), user[0], SESSION_LIFETIME),
        )
    return token


def session_user(conn: psycopg.Connection, token: str | None) -> UUID | None:
    digest = token_digest(token)
    if digest is None:
        return None
    row = conn.execute(
        "SELECT user_id FROM auth_sessions WHERE session_digest = %s AND expires_at > now()",
        (digest,),
    ).fetchone()
    return row[0] if row else None


def revoke_session(conn: psycopg.Connection, token: str | None) -> None:
    conn.execute("DELETE FROM auth_sessions WHERE session_digest = %s", (token_digest(token),))


def memberships(conn: psycopg.Connection, user: UUID) -> list[Membership]:
    rows = conn.execute(
        "SELECT m.organization_id, o.name, m.role FROM memberships m "
        "JOIN organizations o ON o.id = m.organization_id "
        "WHERE m.user_id = %s AND m.active ORDER BY o.name, o.id",
        (user,),
    )
    return [Membership(*row) for row in rows]


def organization_role(conn: psycopg.Connection, user: UUID, organization: UUID) -> str | None:
    row = conn.execute(
        "SELECT role FROM memberships WHERE user_id = %s AND organization_id = %s AND active",
        (user, organization),
    ).fetchone()
    return row[0] if row else None

"""TenderGuard authentication and organization-scoped API entry points."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from app import auth
from app.db.tenancy import organization_transaction
from app.oidc import OIDCSettings, OpenIDConnect, ProviderUnavailable, SignInRejected, is_https_url

SESSION_COOKIE = "__Host-tg_session"
LOGIN_COOKIE = "__Host-tg_oidc"
CSRF_HEADER = "X-CSRF-Token"


@dataclass(frozen=True)
class Settings:
    origin: str
    identity_database_url: str = field(repr=False)
    runtime_database_url: str = field(repr=False)

    def __post_init__(self) -> None:
        if not is_https_url(self.origin):
            raise ValueError("APP_ORIGIN must be the public HTTPS origin")
        url = urlsplit(self.origin)
        if self.origin != f"https://{url.netloc}" or url.port == 443:
            raise ValueError("APP_ORIGIN must be an origin without a path or default port")


@dataclass(frozen=True)
class OrganizationAccess:
    organization_id: UUID
    role: str


class TenderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Set {name} before starting the API")
    return value


def db_connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(
        dsn, autocommit=True, connect_timeout=5, application_name="tenderguard-api"
    )


def check_database_login(dsn: str, required: str, forbidden: str) -> None:
    with db_connect(dsn) as conn:
        allowed = conn.execute(
            "SELECT pg_has_role(current_user, %s, 'USAGE') "
            "AND NOT pg_has_role(current_user, %s, 'MEMBER') "
            "AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication) "
            "AND NOT EXISTS (SELECT FROM pg_tables WHERE schemaname = current_schema() "
            "                AND pg_has_role(current_user, tableowner, 'MEMBER')) "
            "FROM pg_roles WHERE rolname = current_user",
            (required, forbidden),
        ).fetchone()
    if allowed != (True,):
        raise RuntimeError(f"The API requires a dedicated, unprivileged {required} login")


def set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name, value, max_age=max_age, secure=True, httponly=True, samesite="lax", path="/"
    )


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, secure=True, httponly=True, samesite="lax", path="/")


def create_app(settings: Settings | None = None, oidc: OpenIDConnect | None = None) -> FastAPI:
    if settings is None:
        settings = Settings(
            origin=required_env("APP_ORIGIN"),
            identity_database_url=required_env("IDENTITY_DATABASE_URL"),
            runtime_database_url=required_env("RUNTIME_DATABASE_URL"),
        )
    if oidc is None:
        oidc = OpenIDConnect(
            OIDCSettings(
                issuer=required_env("OIDC_ISSUER"),
                client_id=required_env("OIDC_CLIENT_ID"),
                client_secret=required_env("OIDC_CLIENT_SECRET"),
                redirect_uri=f"{settings.origin}/auth/callback",
            )
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        check_database_login(
            settings.identity_database_url, "tenderguard_identity", "tenderguard_runtime"
        )
        check_database_login(
            settings.runtime_database_url, "tenderguard_runtime", "tenderguard_identity"
        )
        yield

    app = FastAPI(title="TenderGuard", lifespan=lifespan)

    @app.middleware("http")
    async def private_response(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def current_user(conn: psycopg.Connection, request: Request) -> tuple[UUID, str]:
        token = request.cookies.get(SESSION_COOKIE)
        if token is None or (user := auth.session_user(conn, token)) is None:
            raise HTTPException(401, "Sign in required")
        return user, token

    def require_csrf(request: Request, token: str) -> None:
        if request.headers.get("origin") != settings.origin or not auth.csrf_matches(
            token, request.headers.get(CSRF_HEADER)
        ):
            raise HTTPException(403, "Request verification failed")

    def organization_access(
        request: Request, organization_id: UUID, *, write: bool
    ) -> OrganizationAccess:
        with db_connect(settings.identity_database_url) as conn:
            user, token = current_user(conn, request)
            role = auth.organization_role(conn, user, organization_id)
        if role is None:
            raise HTTPException(404, "Organization not found")
        if write:
            if role not in ("owner", "member"):
                raise HTTPException(403, "This role cannot make changes")
            require_csrf(request, token)
        return OrganizationAccess(organization_id, role)

    def read_access(request: Request, organization_id: UUID) -> OrganizationAccess:
        return organization_access(request, organization_id, write=False)

    def write_access(request: Request, organization_id: UUID) -> OrganizationAccess:
        return organization_access(request, organization_id, write=True)

    @app.get("/auth/login")
    def login():
        browser, state, nonce, verifier = (auth.new_token() for _ in range(4))
        try:
            provider_url = oidc.authorization_url(state, nonce, verifier)
        except ProviderUnavailable:
            raise HTTPException(502, "Sign-in provider unavailable") from None
        with db_connect(settings.identity_database_url) as conn:
            auth.create_login_attempt(conn, browser, state, nonce, verifier)
        response = RedirectResponse(provider_url, status_code=303)
        set_cookie(response, LOGIN_COOKIE, browser, int(auth.LOGIN_LIFETIME.total_seconds()))
        return response

    @app.get("/auth/callback")
    def callback(request: Request):
        query = request.query_params
        with db_connect(settings.identity_database_url) as conn:
            attempt = auth.consume_login_attempt(
                conn, request.cookies.get(LOGIN_COOKIE), query.get("state")
            )
        code = query.get("code", "")
        if (
            attempt is None
            or "error" in query
            or not 0 < len(code) <= 4096
            or query.get("iss", oidc.settings.issuer) != oidc.settings.issuer
        ):
            raise HTTPException(401, "Sign-in verification failed")
        try:
            subject = oidc.verified_subject(code, *attempt)
        except SignInRejected:
            raise HTTPException(401, "Sign-in verification failed") from None
        except ProviderUnavailable:
            raise HTTPException(502, "Sign-in provider unavailable") from None

        with db_connect(settings.identity_database_url) as conn:
            token = auth.create_session(
                conn,
                auth.subject_key(oidc.settings.issuer, subject),
                request.cookies.get(SESSION_COOKIE),
            )
        if token is None:
            raise HTTPException(403, "Account has not been provisioned")
        response = RedirectResponse("/auth/session", status_code=303)
        clear_cookie(response, LOGIN_COOKIE)
        set_cookie(response, SESSION_COOKIE, token, int(auth.SESSION_LIFETIME.total_seconds()))
        return response

    @app.get("/auth/session")
    def account(request: Request):
        with db_connect(settings.identity_database_url) as conn:
            user, token = current_user(conn, request)
            organizations = auth.memberships(conn, user)
        return {
            "user_id": user,
            "organizations": organizations,
            "csrf_token": auth.csrf_token(token),
        }

    @app.post("/auth/logout", status_code=204)
    def logout(request: Request):
        with db_connect(settings.identity_database_url) as conn:
            _, token = current_user(conn, request)
            require_csrf(request, token)
            auth.revoke_session(conn, token)
        response = Response(status_code=204)
        clear_cookie(response, SESSION_COOKIE)
        return response

    @app.get("/api/v1/organizations/{organization_id}")
    def organization(access: Annotated[OrganizationAccess, Depends(read_access)]):
        with (
            db_connect(settings.runtime_database_url) as conn,
            organization_transaction(conn, access.organization_id),
        ):
            row = conn.execute(
                "SELECT name FROM organizations WHERE id = %s", (access.organization_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Organization not found")
        return {"id": access.organization_id, "name": row[0], "role": access.role}

    @app.post("/api/v1/organizations/{organization_id}/tenders", status_code=201)
    def create_tender(
        tender: TenderCreate, access: Annotated[OrganizationAccess, Depends(write_access)]
    ):
        with (
            db_connect(settings.runtime_database_url) as conn,
            organization_transaction(conn, access.organization_id),
        ):
            row = conn.execute(
                "INSERT INTO tenders (organization_id, title) VALUES (%s, %s) RETURNING id",
                (access.organization_id, tender.title),
            ).fetchone()
        return {"id": row[0]}

    return app

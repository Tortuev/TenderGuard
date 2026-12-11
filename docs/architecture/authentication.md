# Run the authentication API

TG-T06 implements the [authentication decision](decisions/0002-authentication-and-sessions.md).
The API exchanges an authorization code with the configured OIDC provider, then uses
its own opaque session. PostgreSQL stores a digest of the session value. Membership
and role changes take effect on the next request.

## Configure the services

1. Register a confidential OIDC web client with an HTTPS issuer that supports issuer
   discovery, `client_secret_basic`, PKCE `S256`, and `RS256` ID tokens. Register the
   exact redirect URI `https://<app-host>/auth/callback` and allow the `openid` scope.
2. Apply the [database migrations](../database/database.md#migration-lifecycle) with the schema
   owner. If the migration owner lacks permission to create roles, an administrator
   must pre-create the non-login groups `tenderguard_runtime` and `tenderguard_identity`
   with `NOLOGIN NOINHERIT` before applying migrations `0003` and `0004`.
3. Provision separate PostgreSQL logins for runtime data and authentication. Give each
   login only its corresponding group, as shown below. Configure their authentication
   in the database deployment and keep the credentials in the deployment secret store.

```sql
CREATE ROLE tenderguard_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE tenderguard_identity_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT tenderguard_runtime TO tenderguard_app WITH INHERIT TRUE;
GRANT tenderguard_identity TO tenderguard_identity_app WITH INHERIT TRUE;
```

The identity login can read identity and membership data and manage expiring login
attempts and sessions. The runtime login accesses organization data through RLS.
Apply the migrations before starting the API and keep owner credentials for migrations
and authorized provisioning.

Set `APP_ORIGIN` to the public HTTPS origin, without a trailing slash. Set
`OIDC_ISSUER`, `OIDC_CLIENT_ID`, and `OIDC_CLIENT_SECRET` from the registration. Set
`IDENTITY_DATABASE_URL` and `RUNTIME_DATABASE_URL` to the corresponding login DSNs
for the same application database and schema. Inject these settings into the API
process environment. From `backend/`, start the API behind your HTTPS proxy:

```bash
uv sync --locked
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100 --no-access-log
```

Configure the proxy to omit cookies, `X-CSRF-Token`, and callback query strings from
logs. The API sets host-only `Secure`, `HttpOnly`, `SameSite=Lax` cookies. Sign-in
attempts expire after ten minutes and sessions expire after eight hours.

## Provision an account

Use the stable `sub` value obtained through the configured issuer's administrative
interface. From `backend/`, generate the key for that issuer and subject:

```bash
uv run python -c 'from app.auth import subject_key; import os; print(subject_key(os.environ["OIDC_ISSUER"], os.environ["OIDC_SUBJECT"]))'
```

As an authorized operator, insert the key into `users.external_subject` or bind it
to the correct existing user. Add the user's organization UUID and the assigned role
to `memberships`. Sign-in requires a provisioned account, and organization access
requires an active membership. Self-registration and membership administration are
outside this API slice.

## Use the endpoints

| Method and path | Behavior |
| --- | --- |
| `GET /auth/login` | Redirects the browser to the configured issuer. |
| `GET /auth/callback` | Verifies the browser-bound callback and replaces the session. |
| `GET /auth/session` | Returns the signed-in user, active organizations and roles, and a CSRF token. |
| `GET /api/v1/organizations/{organization_id}` | Selects an organization by URL and returns its current role. |
| `POST /api/v1/organizations/{organization_id}/tenders` | Creates a tender for an `owner` or `member` using a JSON `title`. |
| `POST /auth/logout` | Revokes the current server-side session and clears its cookie. |

For browser writes, send the `csrf_token` from `/auth/session` in `X-CSRF-Token`
on same-origin requests. A missing or expired session returns `401`, a viewer write
returns `403`, and an unknown or inaccessible organization returns `404`.

The PostgreSQL integration suite exercises these endpoints with a signed local test
issuer and two synthetic organizations. Before deployment, verify sign-in with the
selected provider and run the NFR-05 workload against the deployment environment.

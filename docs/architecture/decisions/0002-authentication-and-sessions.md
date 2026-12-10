# ADR-02 — Authentication and sessions

**Status** — Proposed for review, 10 December 2026
**Feedback** — SR1-09 and TG-B3

## Context

TenderGuard's [request context contract](../contracts.md#request-context-and-roles)
requires a verified session and current membership for every organization-scoped
request. The [database foundation](../../database/database.md) already separates
external user identity from organization memberships. The browser selects an
organization and the server verifies access.

The decision must satisfy SEC-01 through SEC-03 for identity, isolation and
roles, SEC-12 and SEC-13 for log and secret handling, and NFR-05 for the latency
of ordinary API requests. Revocation must take effect on the next request.

## Alternatives

| Approach | Fit against the criteria |
| --- | --- |
| OIDC sign-in with an opaque server-side session | Keeps password and recovery flows with a configured identity provider, supports server-side expiry and revocation, and adds a session lookup. The deployment needs a trusted issuer and an available sign-in service. |
| Application-managed passwords with server-side sessions | Provides the same revocation behavior but adds password storage, reset, brute-force controls and account recovery to the project scope. |
| Self-contained bearer tokens used as application sessions | Can reduce session storage, but claims can outlive membership changes. Immediate revocation and fresh tenant roles still require server-side checks, and browser token handling adds exposure. |

## Decision

Use OpenID Connect authorization code flow with PKCE for sign-in and a random,
opaque TenderGuard session for browser requests. Configure the issuer and
redirect callback on the server. Verify state and nonce, signature, issuer,
audience and expiry before establishing an identity. Bind the account to the
issuer and stable subject pair. Keep organization roles in TenderGuard membership
records. A provider choice remains subject to deployment availability and
configuration review.

Send only the opaque session in an HttpOnly, Secure, SameSite=Lax cookie with
host scope. Store a digest of the session identifier and server-side expiry.
Rotate the identifier on sign-in and invalidate it server-side on logout. Reject
expired or revoked sessions even when the browser still sends a cookie. Protect
state-changing requests with a CSRF token and verify the request origin.
Credentials and session values are excluded from logs, prompts and provider calls.

Resolve current membership and role on every scoped request. The organization in
the route is a selection to validate. Use the resulting organization only in the
current database transaction under the runtime role. Missing or expired sessions
return 401. A viewer attempting a write returns 403. An inaccessible organization
or resource returns the same 404 as a nonexistent one. Test identity providers or
session fixtures are confined to the isolated test environment.

## Verification

- Cover valid sign-in, invalid callback claims, expired sessions, logout, session
  rotation and CSRF rejection using local fixtures and a test issuer.
- Check 401, 403 and 404 outcomes with two synthetic organizations. Verify that
  removed memberships and role changes apply on the next request and that a reused
  database connection never carries context to another tenant.
- Measure authenticated API latency under the recorded NFR-05 workload. Scan logs
  and errors for synthetic session and token canaries.

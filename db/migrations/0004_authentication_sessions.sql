-- TG-T06: keep identity and session operations separate from tenant runtime data.
DO $$
DECLARE
    app_schema name := current_schema();
    identity_oid oid;
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'tenderguard_identity') THEN
        CREATE ROLE tenderguard_identity NOLOGIN NOINHERIT;
    END IF;

    SELECT oid INTO identity_oid
    FROM pg_catalog.pg_roles
    WHERE rolname = 'tenderguard_identity'
      AND NOT (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication);

    IF identity_oid IS NULL
        OR EXISTS (SELECT FROM pg_catalog.pg_auth_members WHERE member = identity_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_database
                   WHERE datname = current_database() AND datdba = identity_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_namespace
                   WHERE nspname = app_schema AND nspowner = identity_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_class c
                   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname = app_schema AND c.relowner = identity_oid)
    THEN
        RAISE EXCEPTION 'tenderguard_identity must be an unprivileged role without ownership or login';
    END IF;

    EXECUTE format('GRANT USAGE ON SCHEMA %I TO tenderguard_identity', app_schema);
END;
$$;

CREATE TABLE auth_login_attempts (
    browser_digest bytea PRIMARY KEY CHECK (octet_length(browser_digest) = 32),
    state_digest bytea NOT NULL CHECK (octet_length(state_digest) = 32),
    nonce text NOT NULL,
    code_verifier text NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX auth_login_attempts_expiry_idx ON auth_login_attempts (expires_at);

CREATE TABLE auth_sessions (
    session_digest bytea PRIMARY KEY CHECK (octet_length(session_digest) = 32),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX auth_sessions_expiry_idx ON auth_sessions (expires_at);
CREATE INDEX auth_sessions_user_idx ON auth_sessions (user_id);

GRANT SELECT (id, external_subject) ON users TO tenderguard_identity;
GRANT SELECT (organization_id, user_id, role, active) ON memberships TO tenderguard_identity;
GRANT SELECT (id, name) ON organizations TO tenderguard_identity;
GRANT SELECT, INSERT, DELETE ON auth_login_attempts, auth_sessions TO tenderguard_identity;

-- Identity lookup precedes tenant selection. The identity login has no grants on business data.
CREATE POLICY identity_memberships ON memberships FOR SELECT TO tenderguard_identity USING (true);
CREATE POLICY identity_organizations ON organizations FOR SELECT TO tenderguard_identity USING (true);

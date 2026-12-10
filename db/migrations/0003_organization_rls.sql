-- TG-T07: PostgreSQL row-level security for organization data.
-- The role is shared across the cluster. Grants and policies apply to this schema only.
DO $$
DECLARE
    app_schema name := current_schema();
    runtime_oid oid;
    target record;
    qualified_table text;
    organization_matches text;
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'tenderguard_runtime') THEN
        CREATE ROLE tenderguard_runtime NOLOGIN NOINHERIT;
    END IF;

    SELECT oid INTO runtime_oid
    FROM pg_catalog.pg_roles
    WHERE rolname = 'tenderguard_runtime'
      AND NOT (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication);

    IF runtime_oid IS NULL
        OR EXISTS (SELECT FROM pg_catalog.pg_auth_members WHERE member = runtime_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_database
                   WHERE datname = current_database() AND datdba = runtime_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_namespace
                   WHERE nspname = app_schema AND nspowner = runtime_oid)
        OR EXISTS (SELECT FROM pg_catalog.pg_class c
                   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname = app_schema AND c.relowner = runtime_oid)
    THEN
        RAISE EXCEPTION 'tenderguard_runtime must be an unprivileged role without ownership or login';
    END IF;

    EXECUTE format('GRANT USAGE ON SCHEMA %I TO tenderguard_runtime', app_schema);

    -- Explicitly list tenant tables and their application operations.
    -- Membership and organization provisioning use a separate authorized path.
    FOR target IN
        SELECT * FROM (VALUES
            ('organizations', 'id', 'SELECT'),
            ('memberships', 'organization_id', 'SELECT'),
            ('tenders', 'organization_id', 'SELECT, INSERT, UPDATE, DELETE'),
            ('documents', 'organization_id', 'SELECT, INSERT, UPDATE, DELETE'),
            ('document_versions', 'organization_id', 'SELECT, INSERT'),
            ('tender_documents', 'organization_id', 'SELECT, INSERT, DELETE'),
            ('company_profiles', 'organization_id', 'SELECT, INSERT, UPDATE, DELETE'),
            ('company_profile_versions', 'organization_id', 'SELECT, INSERT'),
            ('company_evidence', 'organization_id', 'SELECT, INSERT'),
            ('chunks', 'organization_id', 'SELECT, INSERT'),
            ('analysis_runs', 'organization_id', 'SELECT, INSERT'),
            ('analysis_run_documents', 'organization_id', 'SELECT, INSERT'),
            ('requirements', 'organization_id', 'SELECT, INSERT'),
            ('findings', 'organization_id', 'SELECT, INSERT'),
            ('processing_jobs', 'organization_id', 'SELECT, INSERT, UPDATE')
        ) AS rules(table_name, scope_column, privileges)
    LOOP
        qualified_table := format('%I.%I', app_schema, target.table_name);
        -- An unset setting is NULL on fresh connections and may be empty on reused connections.
        organization_matches := format(
            '%I = nullif(pg_catalog.current_setting(''tenderguard.organization_id'', true), '''')::uuid',
            target.scope_column
        );
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', qualified_table);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', qualified_table);
        EXECUTE format(
            'CREATE POLICY organization_scope ON %s TO tenderguard_runtime USING (%s) WITH CHECK (%s)',
            qualified_table, organization_matches, organization_matches
        );
        EXECUTE format('GRANT %s ON TABLE %s TO tenderguard_runtime', target.privileges, qualified_table);
    END LOOP;
END;
$$;

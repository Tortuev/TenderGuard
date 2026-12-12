-- TG-C10: legacy labels do not establish verified public provenance.
-- A column rewrite replaces the old labels without opening an UPDATE path through RLS
-- or changing the immutable snapshot triggers.
ALTER TABLE document_versions DROP CONSTRAINT document_versions_data_class_check;
ALTER TABLE document_versions
    ALTER COLUMN data_class TYPE text USING 'C2'::text,
    ALTER COLUMN data_class SET DEFAULT 'C2',
    ADD CONSTRAINT document_versions_data_class_check CHECK (data_class IN ('C0', 'C1', 'C2', 'C3'));

-- Run after schema migrations on a disposable CI database or read-only on a deployed database.
BEGIN READ ONLY;
SET LOCAL search_path = pg_catalog;

DO $gate$
DECLARE
    api_roles oid[] := ARRAY(SELECT oid FROM pg_roles
        WHERE rolname IN ('anon', 'authenticated', 'service_role'));
    unsafe text;
BEGIN
    IF cardinality(api_roles) <> 3 THEN
        RAISE EXCEPTION 'Provision all three Supabase API roles in the test database';
    END IF;

    SELECT string_agg(format('%I', c.relname), ', ' ORDER BY c.relname)
      INTO unsafe
      FROM pg_class c
     WHERE c.relnamespace = 'public'::regnamespace
       AND CASE
           WHEN c.relkind IN ('r','p') THEN NOT c.relrowsecurity OR EXISTS (
               SELECT FROM unnest(api_roles) AS r
                WHERE has_any_column_privilege(r,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')
                   OR has_table_privilege(r,c.oid,'DELETE,TRUNCATE,TRIGGER,MAINTAIN'))
           WHEN c.relkind = 'S' THEN EXISTS (
               SELECT FROM unnest(api_roles) AS r
                WHERE has_sequence_privilege(r,c.oid,'SELECT,USAGE,UPDATE'))
           WHEN c.relkind IN ('v','m','f') THEN true
           ELSE false
       END;
    IF unsafe IS NOT NULL THEN
        RAISE EXCEPTION 'Review public relation security: %', unsafe;
    END IF;

    IF EXISTS (SELECT FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace
                 AND EXISTS (SELECT FROM unnest(api_roles) AS r
                              WHERE has_function_privilege(r,p.oid,'EXECUTE'))) THEN
        RAISE EXCEPTION 'An API role can execute a public routine';
    END IF;

    IF EXISTS (
        SELECT FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a
         WHERE d.defaclnamespace IN (0, 'public'::regnamespace)
           AND pg_get_userbyid(d.defaclrole) <> 'supabase_admin'
           AND CASE WHEN a.grantee = 0 THEN true ELSE EXISTS (
               SELECT FROM unnest(api_roles) AS r WHERE pg_has_role(r,a.grantee,'USAGE')
           ) END
    ) THEN
        RAISE EXCEPTION 'Unsafe application default privileges in global or public ACLs';
    END IF;

    IF EXISTS (
        SELECT FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a
         WHERE d.defaclnamespace IN (0, 'public'::regnamespace)
           AND pg_get_userbyid(d.defaclrole) = 'supabase_admin'
           AND CASE WHEN a.grantee = 0 THEN true ELSE EXISTS (
               SELECT FROM unnest(api_roles) AS r WHERE pg_has_role(r,a.grantee,'USAGE')
           ) END
    ) THEN
        RAISE NOTICE 'Supabase-managed defaults still require a dashboard review';
    END IF;
END
$gate$;
ROLLBACK;


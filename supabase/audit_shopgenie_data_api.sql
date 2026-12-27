-- Metadata only. Safe before and after deployment.
BEGIN READ ONLY;

SELECT n.nspname AS schema_name, c.relname AS object_name, c.relkind,
       c.relrowsecurity AS rls_enabled, c.relforcerowsecurity AS rls_forced,
       c.reloptions, r.rolname,
       CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(r.oid,c.oid,'SELECT')
            ELSE has_any_column_privilege(r.oid,c.oid,'SELECT') END AS can_read,
       CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(r.oid,c.oid,'USAGE,UPDATE')
            ELSE has_any_column_privilege(r.oid,c.oid,'INSERT,UPDATE,REFERENCES')
                 OR has_table_privilege(r.oid,c.oid,'DELETE,TRUNCATE,TRIGGER') END AS can_write
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN pg_roles r
WHERE c.relkind IN ('r','p','v','m','f','S')
  AND n.nspname = 'public'
  AND r.rolname IN ('anon','authenticated','service_role','shopgenie_ai_local_ro')
ORDER BY 1,2,6;

SELECT schemaname, tablename, policyname, permissive, roles, cmd
FROM pg_policies WHERE schemaname = 'public' ORDER BY 1,2,3;

SELECT p.oid::regprocedure AS routine, p.prosecdef AS security_definer,
       EXISTS (SELECT 1 FROM unnest(p.proconfig) AS cfg WHERE cfg LIKE 'search_path=%') AS fixed_search_path,
       r.rolname, has_function_privilege(r.oid,p.oid,'EXECUTE') AS can_execute
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace CROSS JOIN pg_roles r
WHERE n.nspname = 'public' AND r.rolname IN ('anon','authenticated','service_role')
ORDER BY 1,4;

SELECT pg_get_userbyid(d.defaclrole) AS creator,
       COALESCE(n.nspname,'<global>') AS schema_name,
       d.defaclobjtype AS object_kind, COALESCE(r.rolname,'PUBLIC') AS grantee, a.privilege_type
FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
CROSS JOIN LATERAL aclexplode(d.defaclacl) a LEFT JOIN pg_roles r ON r.oid = a.grantee
WHERE (n.nspname = 'public' OR n.oid IS NULL)
  AND (a.grantee = 0 OR r.rolname IN ('anon','authenticated','service_role'))
ORDER BY 1,2,3,4,5;

ROLLBACK;


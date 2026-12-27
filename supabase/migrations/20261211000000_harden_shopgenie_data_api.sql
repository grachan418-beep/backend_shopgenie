BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = pg_catalog;

DO $hardening$
DECLARE
    table_names text[] := ARRAY[
        'auth_group', 'auth_group_permissions', 'auth_permission',
        'customer_activity_customerpresentationprofile',
        'customer_activity_followedannouncementreceipt', 'customer_activity_followedshop',
        'customer_activity_notificationpreference', 'customer_activity_platformannouncement',
        'customer_activity_savedlocation', 'customer_activity_savedproduct',
        'customer_activity_shoppinglistitem', 'django_admin_log', 'django_content_type',
        'django_migrations', 'django_session', 'shopgenie_admin_audit_log',
        'shopgenie_announcements', 'shopgenie_app_settings', 'shopgenie_cache',
        'shopgenie_email_verification_challenges', 'shopgenie_invoice_items',
        'shopgenie_invoices', 'shopgenie_notifications', 'shopgenie_offers',
        'shopgenie_product_images', 'shopgenie_products', 'shopgenie_profiles',
        'shopgenie_shops', 'shopgenie_stock_adjustments', 'shopgenie_users',
        'shopgenie_users_groups', 'shopgenie_users_user_permissions'
    ];
    api_roles constant text[] := ARRAY['anon', 'authenticated', 'service_role'];
    ai_role constant text := 'shopgenie_ai_local_ro';
    ai_tables constant text[] := ARRAY['shopgenie_products', 'shopgenie_product_images', 'shopgenie_shops'];
    entry record;
    role_name text;
    column_list text;
BEGIN
    -- Django renamed the challenge table after the currently deployed schema.
    IF to_regclass('public.shopgenie_auth_code_challenges') IS NOT NULL
        AND to_regclass('public.shopgenie_email_verification_challenges') IS NULL THEN
        table_names := array_replace(table_names, 'shopgenie_email_verification_challenges',
            'shopgenie_auth_code_challenges');
    END IF;

    -- Fail closed if the application schema has changed since review.
    IF (SELECT array_agg(relname::text ORDER BY relname::text COLLATE "C")
          FROM pg_class
         WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r','p','v','m','f'))
        IS DISTINCT FROM (SELECT array_agg(name ORDER BY name COLLATE "C") FROM unnest(table_names) AS name)
        OR EXISTS (SELECT FROM pg_proc WHERE pronamespace = 'public'::regnamespace)
        OR EXISTS (SELECT FROM pg_policy WHERE polrelid IN (
            SELECT oid FROM pg_class WHERE relnamespace = 'public'::regnamespace
        ) AND (polname <> 'shopgenie_ai_catalog_read' OR polrelid NOT IN (
            SELECT oid FROM pg_class WHERE relnamespace = 'public'::regnamespace
                AND relname = ANY(ai_tables)
        ))) THEN
        RAISE EXCEPTION 'Public schema differs from the security review';
    END IF;

    FOR entry IN
        SELECT oid, relname, relkind, relowner, relforcerowsecurity FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'S')
        ORDER BY relkind DESC, relname
    LOOP
        IF NOT pg_has_role(entry.relowner, 'USAGE') OR entry.relforcerowsecurity THEN
            RAISE EXCEPTION 'Unexpected object owner or forced RLS: %', entry.relname;
        END IF;
        IF entry.relkind = 'r' THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', entry.relname);
            IF row_security_active(entry.oid) THEN
                RAISE EXCEPTION 'Migration login cannot bypass RLS for %', entry.relname;
            END IF;
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC, anon, authenticated, service_role', entry.relname);
            SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum) INTO column_list
              FROM pg_attribute WHERE attrelid = entry.oid AND attnum > 0 AND NOT attisdropped;
            EXECUTE format('REVOKE ALL (%s) ON TABLE public.%I FROM PUBLIC, anon, authenticated, service_role',
                column_list, entry.relname);
            IF entry.relname = ANY(ai_tables) AND to_regrole(ai_role) IS NOT NULL THEN
                IF NOT has_table_privilege(ai_role, entry.oid, 'SELECT') OR
                    has_any_column_privilege(ai_role, entry.oid, 'INSERT,UPDATE,REFERENCES') OR
                    has_table_privilege(ai_role, entry.oid, 'DELETE,TRUNCATE,TRIGGER') THEN
                    RAISE EXCEPTION 'Unexpected AI privileges on %', entry.relname;
                END IF;
                EXECUTE format('DROP POLICY IF EXISTS shopgenie_ai_catalog_read ON public.%I', entry.relname);
                EXECUTE format('CREATE POLICY shopgenie_ai_catalog_read ON public.%I FOR SELECT TO %I USING (true)',
                    entry.relname, ai_role);
            END IF;
        ELSE
            EXECUTE format('REVOKE ALL ON SEQUENCE public.%I FROM PUBLIC, anon, authenticated, service_role', entry.relname);
        END IF;

        FOREACH role_name IN ARRAY api_roles LOOP
            IF (CASE WHEN entry.relkind = 'S'
                THEN has_sequence_privilege(role_name, entry.oid, 'SELECT,USAGE,UPDATE')
                ELSE has_any_column_privilege(role_name, entry.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                    OR has_table_privilege(role_name, entry.oid, 'DELETE,TRUNCATE,TRIGGER,MAINTAIN')
                END) THEN
                RAISE EXCEPTION 'Effective grant remains for % on %', role_name, entry.relname;
            END IF;
        END LOOP;
    END LOOP;

    -- Scope default ACL changes to public and to reviewed object creators only.
    FOR role_name IN
        SELECT DISTINCT pg_get_userbyid(relowner) FROM pg_class
         WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r','S')
    LOOP
        EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated, service_role', role_name);
        EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated, service_role', role_name);
        EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM PUBLIC, anon, authenticated, service_role', role_name);
    END LOOP;
END
$hardening$;
COMMIT;

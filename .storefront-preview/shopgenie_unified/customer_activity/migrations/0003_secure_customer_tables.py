from django.db import migrations


API_ROLES = ("anon", "authenticated")
TABLES = (
    "customer_activity_followedannouncementreceipt",
    "customer_activity_followedshop",
    "customer_activity_notificationpreference",
    "customer_activity_platformannouncement",
    "customer_activity_savedlocation",
    "customer_activity_savedproduct",
    "customer_activity_shoppinglistitem",
)


def verify_customer_security(cursor):
    for table in TABLES:
        name = f"public.{table}"
        cursor.execute(
            """
            SELECT c.relrowsecurity, row_security_active(c.oid),
                   NOT EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = c.oid),
                   has_table_privilege(current_user, c.oid, 'SELECT')
                     AND has_table_privilege(current_user, c.oid, 'INSERT')
                     AND has_table_privilege(current_user, c.oid, 'UPDATE')
                     AND has_table_privilege(current_user, c.oid, 'DELETE'),
                   pg_get_serial_sequence(%s, 'id')
            FROM pg_class c WHERE c.oid = to_regclass(%s)
            """,
            [name, name],
        )
        row = cursor.fetchone()
        if not row or row[:4] != (True, False, True, True) or not row[4]:
            raise RuntimeError(f"Unsafe RLS or Django access on {table}")
        sequence = row[4]
        cursor.execute(
            """
            SELECT has_sequence_privilege(current_user, %s, 'USAGE'),
                   NOT EXISTS (
                       SELECT 1 FROM pg_class c
                       CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault(
                           CASE WHEN c.relkind = 'S' THEN 'S' ELSE 'r' END::"char", c.relowner
                       ))) a
                       WHERE c.oid IN (to_regclass(%s), to_regclass(%s)) AND a.grantee = 0
                   )
            """,
            [sequence, name, sequence],
        )
        if cursor.fetchone() != (True, True):
            raise RuntimeError(f"Unsafe public or Django sequence access on {table}")
        cursor.execute(
            """
            SELECT r.rolname FROM pg_roles r
            WHERE r.rolname IN ('anon', 'authenticated')
              AND (
                  has_table_privilege(r.oid, %s, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
                  OR has_any_column_privilege(r.oid, %s, 'SELECT, INSERT, UPDATE, REFERENCES')
                  OR has_sequence_privilege(r.oid, %s, 'USAGE, SELECT, UPDATE')
                  OR EXISTS (
                      SELECT 1 FROM pg_class c
                      CROSS JOIN LATERAL aclexplode(c.relacl) a
                      WHERE c.oid IN (to_regclass(%s), to_regclass(%s))
                        AND CASE WHEN a.grantee = 0 THEN true
                                 ELSE pg_has_role(r.oid, a.grantee, 'MEMBER') END
                  )
              )
            """,
            [name, name, sequence, name, sequence],
        )
        if cursor.fetchone():
            raise RuntimeError(f"Effective API role grants remain on {table}")


def harden_customer_tables(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return

    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        roles = ", ".join(["PUBLIC", *(quote(row[0]) for row in cursor.fetchall())])
        for table in TABLES:
            name = f"public.{quote(table)}"
            cursor.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            cursor.execute(f"REVOKE ALL PRIVILEGES ON TABLE {name} FROM {roles}")
            cursor.execute(
                """
                SELECT n.nspname, c.relname FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.oid = to_regclass(pg_get_serial_sequence(%s, 'id'))
                """,
                [name],
            )
            sequence = cursor.fetchone()
            if not sequence:
                raise RuntimeError(f"Missing Customer sequence for {table}")
            qualified = ".".join(quote(part) for part in sequence)
            cursor.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE {qualified} FROM {roles}")
        verify_customer_security(cursor)


class Migration(migrations.Migration):
    dependencies = [("customer_activity", "0002_platformannouncement_and_more")]
    operations = [migrations.RunPython(harden_customer_tables)]

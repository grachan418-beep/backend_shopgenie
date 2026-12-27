import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


TABLE = "public.customer_activity_customerpresentationprofile"


def verify_profile_security(cursor):
    cursor.execute(
        """
        SELECT c.relrowsecurity, row_security_active(c.oid),
               NOT EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = c.oid),
               has_table_privilege(current_user, c.oid, 'SELECT')
                 AND has_table_privilege(current_user, c.oid, 'INSERT')
                 AND has_table_privilege(current_user, c.oid, 'UPDATE'),
               pg_get_serial_sequence(%s, 'id')
        FROM pg_class c WHERE c.oid = to_regclass(%s)
        """,
        [TABLE, TABLE],
    )
    row = cursor.fetchone()
    if not row or row[:4] != (True, False, True, True) or not row[4]:
        raise RuntimeError("Unsafe Customer profile table access.")
    sequence = row[4]
    cursor.execute(
        """
        SELECT has_sequence_privilege(current_user, %s, 'USAGE'),
               NOT EXISTS (
                   SELECT 1 FROM pg_class c
                   CROSS JOIN LATERAL aclexplode(c.relacl) a
                   WHERE c.oid IN (to_regclass(%s), to_regclass(%s))
                     AND CASE WHEN a.grantee = 0 THEN true ELSE EXISTS (
                         SELECT 1 FROM pg_roles r
                         WHERE r.rolname IN ('anon','authenticated')
                            AND pg_has_role(r.oid, a.grantee, 'MEMBER')
                     ) END
               ),
               NOT EXISTS (
                   SELECT 1 FROM pg_roles r
                   WHERE r.rolname IN ('anon','authenticated')
                     AND (
                         has_any_column_privilege(r.oid, %s, 'SELECT, INSERT, UPDATE, REFERENCES')
                         OR has_table_privilege(r.oid, %s, 'DELETE, TRUNCATE, TRIGGER')
                         OR has_sequence_privilege(r.oid, %s, 'USAGE, SELECT, UPDATE')
                     )
               )
        """,
        [sequence, TABLE, sequence, TABLE, TABLE, sequence],
    )
    if cursor.fetchone() != (True, True, True):
        raise RuntimeError("Direct or inherited API-role access to Customer profiles remains.")


def harden_profile_table(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        roles = ", ".join(["PUBLIC", *(quote(row[0]) for row in cursor.fetchall())])
        cursor.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
        cursor.execute(f"REVOKE ALL PRIVILEGES ON TABLE {TABLE} FROM {roles}")
        cursor.execute(
            """
            SELECT n.nspname, c.relname FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.oid = to_regclass(pg_get_serial_sequence(%s, 'id'))
            """,
            [TABLE],
        )
        sequence = cursor.fetchone()
        if not sequence:
            raise RuntimeError("Missing Customer profile sequence.")
        qualified = ".".join(quote(part) for part in sequence)
        cursor.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE {qualified} FROM {roles}")
        verify_profile_security(cursor)


class Migration(migrations.Migration):
    dependencies = [("customer_activity", "0003_secure_customer_tables")]
    operations = [
        migrations.CreateModel(
            name="CustomerPresentationProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("full_name", models.CharField(max_length=60)),
                ("phone_number", models.CharField(blank=True, default="", max_length=30)),
                ("account", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.RunPython(harden_profile_table),
    ]

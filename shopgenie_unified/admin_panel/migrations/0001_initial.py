from django.db import migrations, models


class Migration(migrations.Migration):
    """
    admin_panel 0001: Create AuditLog and AppSettings tables.
    """

    initial = True

    dependencies = [
        ("accounts", "0004_developer_role"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuditLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("actor_email", models.CharField(db_index=True, max_length=254)),
                ("actor_role", models.CharField(default="UNKNOWN", max_length=20)),
                ("event_type", models.CharField(
                    choices=[
                        ("ACTION", "Admin Action"),
                        ("LOGIN_OK", "Login Success"),
                        ("LOGIN_FAIL", "Login Failure"),
                    ],
                    db_index=True,
                    default="ACTION",
                    max_length=15,
                )),
                ("action", models.CharField(db_index=True, max_length=200)),
                ("target_model", models.CharField(blank=True, default="", max_length=100)),
                ("target_id", models.CharField(blank=True, default="", max_length=64)),
                ("details", models.JSONField(blank=True, default=dict)),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("timestamp", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={
                "db_table": "shopgenie_admin_audit_log",
                "ordering": ["-timestamp"],
            },
        ),
        migrations.CreateModel(
            name="AppSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("app_key", models.CharField(db_index=True, max_length=50, unique=True)),
                ("maintenance_mode", models.BooleanField(default=False)),
                ("maintenance_message", models.TextField(
                    blank=True,
                    default="The app is temporarily unavailable for maintenance. Please try again soon.",
                )),
                ("feature_flags", models.JSONField(blank=True, default=dict)),
                ("min_supported_version", models.CharField(blank=True, default="1.0.0", max_length=20)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("updated_by", models.CharField(blank=True, default="", max_length=254)),
            ],
            options={
                "db_table": "shopgenie_app_settings",
            },
        ),
    ]

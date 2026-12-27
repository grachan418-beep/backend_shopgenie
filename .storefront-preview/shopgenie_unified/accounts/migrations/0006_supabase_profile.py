import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_auth_verification_and_profile_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="customuser",
            name="supabase_user_id",
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
        migrations.CreateModel(
            name="Profile",
            fields=[
                (
                    "supabase_user_id",
                    models.UUIDField(primary_key=True, serialize=False, editable=False),
                ),
                ("full_name", models.CharField(blank=True, default="", max_length=150)),
                ("phone_number", models.CharField(blank=True, default="", max_length=30)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="supabase_profile",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"db_table": "shopgenie_profiles"},
        ),
    ]

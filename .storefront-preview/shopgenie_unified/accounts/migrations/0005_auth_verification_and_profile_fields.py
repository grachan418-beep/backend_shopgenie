import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Lower


def validate_existing_user_identifiers(apps, schema_editor):
    user_model = apps.get_model("accounts", "CustomUser")
    using = schema_editor.connection.alias
    email_ids = {}
    username_ids = {}
    for user_id, email, username in (
        user_model.objects.using(using)
        .values_list("id", "email", "username")
        .iterator()
    ):
        email_ids.setdefault(email.strip().lower(), []).append(user_id)
        username_ids.setdefault(username.strip().lower(), []).append(user_id)

    duplicates = [ids for groups in (email_ids, username_ids) for ids in groups.values() if len(ids) > 1]
    if duplicates:
        conflicting_ids = sorted({user_id for ids in duplicates for user_id in ids})
        raise RuntimeError(
            "Auth verification migration found case-insensitive email/username "
            "duplicates. Resolve without deleting accounts; "
            f"conflicting account IDs: {conflicting_ids}"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_developer_role"),
        ("shops", "0001_initial"),
        ("admin_panel", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="customuser",
            name="email_verification_required",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="customuser",
            name="is_email_verified",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="customuser",
            name="verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="shop",
            name="pincode",
            field=models.CharField(blank=True, default="", max_length=6),
        ),
        migrations.CreateModel(
            name="AuthCodeChallenge",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "purpose",
                    models.CharField(
                        choices=[
                            ("EMAIL_VERIFICATION", "Email verification"),
                            ("PASSWORD_RESET", "Password reset"),
                        ],
                        default="EMAIL_VERIFICATION",
                        max_length=24,
                    ),
                ),
                ("code_hash", models.CharField(max_length=256)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                ("invalidated_at", models.DateTimeField(blank=True, null=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="auth_code_challenges",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "shopgenie_auth_code_challenges",
                "indexes": [
                    models.Index(
                        fields=["user", "purpose", "-created_at"],
                        name="auth_code_user_purpose_idx",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            validate_existing_user_identifiers,
            migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.UniqueConstraint(
                Lower("email"),
                name="unique_customuser_email_ci",
            ),
        ),
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.UniqueConstraint(
                Lower("username"),
                name="unique_customuser_username_ci",
            ),
        ),
    ]

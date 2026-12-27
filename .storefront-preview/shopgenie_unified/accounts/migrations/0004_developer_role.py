from django.db import migrations


class Migration(migrations.Migration):
    """
    accounts 0004: Add DEVELOPER to CustomUser.Role choices.

    This is a choices-only change — no new column is added, so no data migration
    is needed. Existing rows with role='DEVELOPER' are not possible (no user had
    this role before), so the migration is safe to apply to a live database.
    """

    dependencies = [
        ("accounts", "0003_worker_access"),
    ]

    operations = [
        migrations.AlterField(
            model_name="customuser",
            name="role",
            field=__import__("django.db.models", fromlist=["CharField"]).CharField(
                choices=[
                    ("CUSTOMER", "Customer"),
                    ("SHOP_OWNER", "Shop Owner"),
                    ("SHOP_WORKER", "Shop Worker"),
                    ("DEVELOPER", "Developer"),
                ],
                db_index=True,
                default="CUSTOMER",
                max_length=20,
            ),
        ),
    ]

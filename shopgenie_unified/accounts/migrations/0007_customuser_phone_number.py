from django.db import migrations, models


def ensure_phone_number_column(apps, schema_editor):
    user_model = apps.get_model("accounts", "CustomUser")
    connection = schema_editor.connection
    table_name = user_model._meta.db_table

    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(
                cursor, table_name
            )
        }
        if "phone_number" not in columns:
            table = schema_editor.quote_name(table_name)
            column = schema_editor.quote_name("phone_number")
            schema_editor.execute(
                f"ALTER TABLE {table} "
                f"ADD COLUMN {column} varchar(30) NOT NULL DEFAULT ''"
            )
        else:
            table = schema_editor.quote_name(table_name)
            column = schema_editor.quote_name("phone_number")
            schema_editor.execute(
                f"UPDATE {table} SET {column} = '' WHERE {column} IS NULL"
            )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_supabase_profile"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    ensure_phone_number_column,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="customuser",
                    name="phone_number",
                    field=models.CharField(
                        blank=True,
                        default="",
                        max_length=30,
                    ),
                ),
            ],
        ),
    ]

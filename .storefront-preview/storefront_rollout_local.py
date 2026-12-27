import hashlib
import importlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(r"R:\shopgenie backend\shopgenie_unified\.env")
os.environ["DJANGO_SETTINGS_MODULE"] = "shopgenie.settings"
import django

django.setup()
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor

project = "aneyburinqdegcbrllbc"
db = connection.settings_dict
assert connection.vendor == "postgresql"
assert db["HOST"] == f"db.{project}.supabase.co" or (
    db["HOST"].endswith(".pooler.supabase.com") and db["USER"].endswith(f".{project}")
)
root = Path(os.environ["LOCALAPPDATA"]) / "ShopGenie" / "DatabaseBackups"
backup = max(root.glob("storefront-rollout-*/public-recovery.sha256"))
archive = backup.with_name("public-recovery.dump")
assert datetime.now(timezone.utc) - datetime.fromtimestamp(archive.stat().st_mtime, timezone.utc) < timedelta(hours=1)
with archive.open("rb") as file:
    assert hashlib.file_digest(file, "sha256").hexdigest() == backup.read_text().strip()
targets = [
    ("accounts", "0010_shop_business_timezone_shop_closed_until_and_more"),
    ("shops", "0002_offer_banner_offer_draft_offer_terms_and_more"),
]
security = importlib.import_module(f"shops.migrations.{targets[1][1]}")

with transaction.atomic(durable=True):
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute("SET LOCAL statement_timeout = '60s'")
        cursor.execute("SELECT pg_advisory_xact_lock(202612190010)")
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role')")
        assert len(cursor.fetchall()) == 3
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
        initial_tables = [row[0] for row in cursor.fetchall()]
        assert len(initial_tables) == 32
        def counts():
            result = {}
            for name in initial_tables:
                cursor.execute("SELECT count(*) FROM public." + connection.ops.quote_name(name))
                result[name] = cursor.fetchone()[0]
            return result
        expected = counts()
        executor = MigrationExecutor(connection)
        plan = executor.migration_plan(targets)
        assert [(m.app_label, m.name, reverse) for m, reverse in plan] == [
            (app, name, False) for app, name in targets
        ]
        applied = executor.loader.applied_migrations
        for app, prefix in (("accounts","0009_"),("shops","0001_"),("products","0005_")):
            assert max(name for label, name in applied if label == app).startswith(prefix)
        executor.migrate(targets)
        security.verify_storefront_security(cursor)
        expected["django_migrations"] += 2
        assert counts() == expected
        assert not MigrationExecutor(connection).migration_plan(targets)
        print("Verified exact migration plan, 32 preserved row counts, and five hardened tables", flush=True)

with connection.cursor() as cursor:
    security.verify_storefront_security(cursor)
assert not MigrationExecutor(connection).migration_plan(targets)
print("COMMITTED and reverified: accounts.0010 and shops.0002")

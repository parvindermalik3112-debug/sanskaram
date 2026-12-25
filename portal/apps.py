"""Portal app configuration and automatic SQLite pragma/schema initialization."""

from pathlib import Path
from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _configure_sqlite(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.execute("PRAGMA busy_timeout = 5000;")


def ensure_schema():
    from django.db import connection
    from django.conf import settings

    schema_path = Path(settings.BASE_DIR) / "portal" / "schema.sql"
    if schema_path.exists() and connection.vendor == "sqlite":
        sql = schema_path.read_text(encoding="utf-8")
        with connection.cursor() as cursor:
            cursor.connection.executescript(sql)


class PortalConfig(AppConfig):
    default_auto_field = "django.db.models.AutoField"
    name = "portal"

    def ready(self):
        connection_created.connect(_configure_sqlite)

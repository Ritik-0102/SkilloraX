from django.apps import AppConfig
from django.conf import settings
from django.db.backends.signals import connection_created


def _set_postgres_search_path(sender, connection, **kwargs):
    if connection.vendor != "postgresql":
        return
    schemas = getattr(settings, "DB_SEARCH_PATH_SCHEMAS", None)
    if not schemas:
        return
    quoted = ", ".join(connection.ops.quote_name(name) for name in schemas)
    with connection.cursor() as cursor:
        cursor.execute(f"SET search_path TO {quoted};")


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        connection_created.connect(
            _set_postgres_search_path,
            dispatch_uid="skillorax_postgres_search_path",
        )

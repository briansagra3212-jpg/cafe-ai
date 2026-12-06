from django.apps import AppConfig


class DiagnosticoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "diagnostico"

    def ready(self):
        from . import limpieza  # noqa: F401  (registra las señales que borran las fotos al borrar registros)

from django.core.management.base import BaseCommand

from diagnostico import precios


class Command(BaseCommand):
    help = "Descarga los precios oficiales de insumos del DANE (SIPSA-I) y los guarda para usarlos sin conexión."

    def handle(self, *args, **opciones):
        ok, mensaje = precios.actualizar()
        (self.stdout.write if ok else self.stderr.write)(mensaje)

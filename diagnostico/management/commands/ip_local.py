"""Imprime la IP del computador en la red local (Wi-Fi) para abrir Café AI desde el celular."""
import socket

from django.core.management.base import BaseCommand


def ip_local():
    """IP de la interfaz que se usaría para salir a otra red. No envía paquetes: UDP «connect» sólo elige la ruta."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Command(BaseCommand):
    help = "Muestra la IP local del equipo para conectarse desde el celular en la misma red Wi-Fi."

    def handle(self, *args, **opciones):
        self.stdout.write(ip_local())

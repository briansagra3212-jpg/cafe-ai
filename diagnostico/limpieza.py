"""Privacidad: al borrar un registro se borran también sus fotos del disco (y los mapas de calor generados)."""
import logging
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from .models import DiagnosticoHoja, Finca, FotoMuestra, SeguimientoFoto

registro = logging.getLogger("seguridad")


def _borrar(campo):
    """Borra el archivo del ImageField cuando la transacción termina bien (si se revierte, la foto se conserva)."""
    if not campo or not campo.name:
        return
    almacenamiento, nombre = campo.storage, campo.name
    transaction.on_commit(lambda: _quitar(almacenamiento, nombre))


def _quitar(almacenamiento, nombre):
    try:
        almacenamiento.delete(nombre)
    except OSError:                       # Windows: archivo abierto por otra respuesta; no debe impedir el borrado del registro
        registro.warning("no se pudo borrar el archivo %s", nombre)


@receiver(post_delete, sender=DiagnosticoHoja)
def borrar_foto_de_diagnostico(sender, instance, **kwargs):
    _borrar(instance.foto)
    carpeta = Path(settings.MEDIA_ROOT) / "mapas"
    if carpeta.exists():
        for archivo in carpeta.glob(f"{int(instance.pk)}-*.jpg"):
            transaction.on_commit(lambda a=archivo: a.unlink(missing_ok=True))


@receiver(post_delete, sender=FotoMuestra)
def borrar_foto_de_muestra(sender, instance, **kwargs):
    _borrar(instance.foto)


@receiver(post_delete, sender=SeguimientoFoto)
def borrar_foto_de_seguimiento(sender, instance, **kwargs):
    _borrar(instance.foto)


@receiver(post_delete, sender=Finca)
def borrar_foto_de_finca(sender, instance, **kwargs):
    _borrar(instance.foto)


@receiver(pre_save, sender=Finca)
def borrar_foto_reemplazada(sender, instance, **kwargs):
    """Si la finca cambia o quita su foto, la anterior no debe quedar en disco."""
    if not instance.pk:
        return
    anterior = Finca.objects.filter(pk=instance.pk).values_list("foto", flat=True).first()
    if anterior and anterior != (instance.foto.name or ""):
        transaction.on_commit(lambda: _quitar(instance.foto.storage, anterior))

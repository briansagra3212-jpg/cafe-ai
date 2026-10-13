"""Validación y nombres seguros para las imágenes que suben los usuarios (ver README, sección Seguridad)."""
import time
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELES = 50_000_000
FORMATOS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "MPO": ".jpg"}
Image.MAX_IMAGE_PIXELS = MAX_PIXELES  # Pillow rechaza bombas de descompresión


def validar_imagen(archivo):
    """Comprueba el CONTENIDO real (no el tipo que declara el navegador): tamaño, formato, dimensiones e integridad."""
    if not isinstance(archivo, UploadedFile):
        return archivo  # sin archivo nuevo (edición que conserva la foto ya guardada)
    if archivo.size > MAX_BYTES:
        raise ValidationError("La imagen no puede superar los 8 MB.")
    try:
        archivo.seek(0)
        with Image.open(archivo) as img:
            formato, (ancho, alto) = img.format, img.size
            if formato not in FORMATOS:
                raise ValidationError("Usa una imagen JPG, PNG o WebP.")
            if ancho < 32 or alto < 32 or ancho * alto > MAX_PIXELES:
                raise ValidationError("Las dimensiones de la imagen no son válidas.")
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, ValueError):
        raise ValidationError("El archivo no es una imagen válida.")
    finally:
        archivo.seek(0)
    archivo._formato_detectado = formato
    return archivo


def _ruta(carpeta, nombre_original):
    """Nombre impredecible (uuid) con extensión permitida; nunca el nombre que manda el usuario."""
    import uuid
    extension = Path(nombre_original).suffix.lower()
    extension = extension if extension in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
    return f"{carpeta}/{time.strftime('%Y/%m')}/{uuid.uuid4().hex}{extension}"


# Funciones con nombre propio: las migraciones de Django las referencian por ruta de importación.
def ruta_hojas(instancia, nombre):
    return _ruta("hojas", nombre)


def ruta_seguimientos(instancia, nombre):
    return _ruta("seguimientos", nombre)


def ruta_fincas(instancia, nombre):
    return _ruta("fincas", nombre)

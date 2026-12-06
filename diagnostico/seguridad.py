"""Seguridad de la aplicación: cabeceras (CSP), límite de intentos, validación de imágenes y medios privados.

Ver la sección «Seguridad» del README para el modelo de amenazas y la lista de controles.
"""
import logging
import mimetypes
import secrets
import time
from pathlib import Path

from django.conf import settings
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils._os import safe_join

registro = logging.getLogger("seguridad")

# ---------------------------------------------------------------------------
# Cabeceras de seguridad
# ---------------------------------------------------------------------------
def politica_csp(nonce):
    """Content-Security-Policy: sólo scripts propios (Chart.js y Leaflet van incluidos en static/vendor) o con nonce."""
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",                      # IBM Plex va incluida en static/vendor/fonts
        # Mosaicos del mapa: satélite de Esri y la vista «Mapa» de OpenStreetMap
        "img-src 'self' data: blob: https://server.arcgisonline.com https://*.tile.openstreetmap.org",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


class CabecerasSeguridad:
    """Agrega CSP con nonce por petición, Permissions-Policy y no-store a las páginas autenticadas."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        respuesta = self.get_response(request)
        if not respuesta.get("Content-Security-Policy") and not request.path.startswith("/admin/"):
            respuesta["Content-Security-Policy"] = politica_csp(request.csp_nonce)
        # La cámara se permite al propio sitio: el teléfono la usa para fotografiar las hojas.
        respuesta.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), payment=(), usb=()")
        if getattr(request, "user", None) is not None and request.user.is_authenticated and "Cache-Control" not in respuesta:
            respuesta["Cache-Control"] = "no-store"  # nada de datos del usuario en cachés compartidas ni «atrás» tras cerrar sesión
        return respuesta


def contexto_csp(request):
    return {"csp_nonce": getattr(request, "csp_nonce", "")}


# ---------------------------------------------------------------------------
# Límite de intentos (fuerza bruta, registros masivos, consultas costosas)
# ---------------------------------------------------------------------------

def ip_cliente(request):
    """IP de la petición. Sólo se confía en X-Forwarded-For si se declaró un proxy propio (DJANGO_PROXY=1)."""
    if getattr(settings, "CONFIAR_EN_PROXY", False):
        adelante = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if adelante:
            return adelante.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "desconocida")


def _clave(nombre, *partes):
    return "lim:" + nombre + ":" + ":".join(str(p).lower()[:80] for p in partes)


def bloqueado(nombre, *partes, maximo, ventana):
    """True si ya se alcanzó el máximo de eventos de `nombre` en `ventana` segundos."""
    registros = [t for t in cache.get(_clave(nombre, *partes), []) if time.time() - t < ventana]
    return len(registros) >= maximo


def anotar(nombre, *partes, ventana):
    clave = _clave(nombre, *partes)
    registros = [t for t in cache.get(clave, []) if time.time() - t < ventana]
    registros.append(time.time())
    cache.set(clave, registros, ventana)


def olvidar(nombre, *partes):
    cache.delete(_clave(nombre, *partes))


def limitar(nombre, *partes, maximo, ventana):
    """Cuenta el evento y devuelve True si excede el límite (para usar en vistas costosas)."""
    if bloqueado(nombre, *partes, maximo=maximo, ventana=ventana):
        return True
    anotar(nombre, *partes, ventana=ventana)
    return False


INTENTOS_LOGIN, VENTANA_LOGIN = 5, 15 * 60


class LoginSeguro(LoginView):
    """Inicio de sesión con bloqueo temporal tras 5 fallos por usuario+IP y por IP (15 minutos)."""
    template_name = "registration/login.html"

    def post(self, request, *args, **kwargs):
        usuario = request.POST.get("username", "")
        ip = ip_cliente(request)
        if (bloqueado("login", ip, usuario, maximo=INTENTOS_LOGIN, ventana=VENTANA_LOGIN)
                or bloqueado("login_ip", ip, maximo=INTENTOS_LOGIN * 4, ventana=VENTANA_LOGIN)):
            registro.warning("login bloqueado usuario=%s ip=%s", usuario[:40], ip)
            formulario = self.get_form()
            formulario.add_error(None, "Demasiados intentos fallidos. Espera 15 minutos e inténtalo de nuevo.")
            respuesta = self.render_to_response(self.get_context_data(form=formulario))
            respuesta.status_code = 429
            return respuesta
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        usuario, ip = self.request.POST.get("username", ""), ip_cliente(self.request)
        anotar("login", ip, usuario, ventana=VENTANA_LOGIN)
        anotar("login_ip", ip, ventana=VENTANA_LOGIN)
        registro.warning("login fallido usuario=%s ip=%s", usuario[:40], ip)
        return super().form_invalid(form)

    def form_valid(self, form):
        olvidar("login", ip_cliente(self.request), self.request.POST.get("username", ""))
        registro.info("login correcto usuario=%s ip=%s", form.get_user().get_username(), ip_cliente(self.request))
        return super().form_valid(form)


# ---------------------------------------------------------------------------
# Integridad de los modelos de IA
# ---------------------------------------------------------------------------

def verificar_modelo(ruta):
    """Compara el SHA-256 del archivo .pth con modelos.sha256 (si el archivo lo lista). Evita cargar un modelo alterado."""
    import hashlib
    ruta = Path(ruta)
    lista = Path(settings.BASE_DIR) / "modelos.sha256"
    if not lista.exists():
        return
    esperado = {}
    for linea in lista.read_text(encoding="utf-8").splitlines():
        partes = linea.split()
        if len(partes) == 2:
            esperado[partes[1].lstrip("*")] = partes[0].lower()
    if ruta.name not in esperado:
        return
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    if h.hexdigest() != esperado[ruta.name]:
        registro.error("modelo alterado o distinto al registrado: %s", ruta.name)
        raise RuntimeError(f"El modelo {ruta.name} no coincide con modelos.sha256; no se carga. "
                           "Si lo reentrenaste a propósito, actualiza esa lista con sha256sum.")


# ---------------------------------------------------------------------------
# Medios privados: las fotos sólo las ve su dueño
# ---------------------------------------------------------------------------

def servir_media(request, ruta):
    """/media/<ruta>: exige sesión y que la foto sea del usuario (o superusuario). 404 para todo lo demás."""
    from django.contrib.auth.decorators import login_required

    @login_required
    def _vista(request):
        from .models import DiagnosticoHoja, Finca, FotoMuestra, SeguimientoFoto
        ruta_limpia = ruta.replace("\\", "/")
        if ".." in ruta_limpia.split("/") or ruta_limpia.startswith("/"):
            raise Http404
        try:
            archivo = Path(safe_join(settings.MEDIA_ROOT, ruta_limpia))
        except Exception:
            raise Http404
        if not archivo.is_file():
            raise Http404
        u = request.user
        dueño = (u.is_superuser
                 or DiagnosticoHoja.objects.filter(foto=ruta_limpia, usuario=u).exists()
                 or SeguimientoFoto.objects.filter(foto=ruta_limpia, diagnostico__usuario=u).exists()
                 or FotoMuestra.objects.filter(foto=ruta_limpia, diagnostico__usuario=u).exists()
                 # Agrónomo asesor de la finca: ve las fotos de sus diagnósticos (solo lectura)
                 or DiagnosticoHoja.objects.filter(foto=ruta_limpia, finca__asesorias__agronomo=u, finca__asesorias__activa=True).exists()
                 or SeguimientoFoto.objects.filter(foto=ruta_limpia, diagnostico__finca__asesorias__agronomo=u,
                                                   diagnostico__finca__asesorias__activa=True).exists()
                 or FotoMuestra.objects.filter(foto=ruta_limpia, diagnostico__finca__asesorias__agronomo=u,
                                               diagnostico__finca__asesorias__activa=True).exists()
                 or Finca.objects.filter(foto=ruta_limpia, usuario=u).exists())
        if not dueño:
            registro.warning("acceso a media denegado usuario=%s ruta=%s", u.pk, ruta_limpia[:100])
            raise Http404
        tipo = mimetypes.guess_type(archivo.name)[0] or ""
        if not tipo.startswith("image/"):
            raise Http404
        respuesta = FileResponse(open(archivo, "rb"), content_type=tipo)
        respuesta["Content-Disposition"] = "inline"
        respuesta["Cache-Control"] = "private, max-age=3600"
        respuesta["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return respuesta

    return _vista(request)

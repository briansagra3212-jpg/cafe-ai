"""Pruebas del uso desde el teléfono: foto sin hoja, imagen ilegible, cámara, aplicación instalable y uso sin internet."""
import io
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import inference
from .models import DiagnosticoHoja, SeguimientoFoto

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-movil-")


def foto(color, nombre="foto.jpg", tamano=(320, 240)):
    b = io.BytesIO()
    Image.new("RGB", tamano, color).save(b, "JPEG")
    return SimpleUploadedFile(nombre, b.getvalue(), content_type="image/jpeg")


class TonoDeHojaTest(SimpleTestCase):
    def test_fotos_sin_tonos_de_hoja_se_rechazan(self):
        for color in ((255, 255, 255), (128, 128, 128), (120, 170, 230), (224, 172, 140)):  # blanco, gris, cielo, piel
            with self.assertRaises(inference.SinHojaError):
                inference.classify_leaf(foto(color), "aislada")

    def test_hoja_palida_no_se_rechaza_por_color(self):
        # Hojas con deficiencia de hierro o manganeso son muy pálidas; el umbral de EfficientNet es bajo a propósito.
        analisis = {"cobertura_hoja": 40.0, "composicion": {"sano": 3.0, "clorosis": 2.0, "necrosis": 0.0}}
        self.assertGreaterEqual(inference.tono_de_hoja(analisis), inference.TONO_HOJA_MINIMO)


@override_settings(MEDIA_ROOT=MEDIA)
class SubidaDesdeElTelefonoTest(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.usuario = User.objects.create_user("celular", password=CLAVE)
        self.client.login(username="celular", password=CLAVE)

    def test_sin_hoja_responde_mensaje_y_no_error_500(self):
        r = self.client.post(reverse("subir"), {"titulo": "pared", "modelo": "aislada", "foto": foto((255, 255, 255))},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)   # respuesta esperada: no ensucia la consola del navegador
        self.assertFalse(r.json()["ok"])
        self.assertTrue(r.json()["sin_hoja"])
        self.assertIn("No se detectó una hoja", r.json()["mensaje"])
        self.assertFalse(DiagnosticoHoja.objects.exists())

    def test_sin_hoja_sin_javascript_muestra_el_mensaje_en_el_formulario(self):
        r = self.client.post(reverse("subir"), {"titulo": "pared", "modelo": "aislada", "foto": foto((128, 128, 128))})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "No se detectó una hoja")

    def test_falla_del_modelo_no_da_error_500(self):
        from unittest import mock
        with mock.patch("diagnostico.views.classify_leaf", side_effect=RuntimeError("modelo dañado")):
            r = self.client.post(reverse("subir"), {"titulo": "x", "modelo": "aislada", "foto": foto((40, 140, 60))},
                                 HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["ok"])
        self.assertIn("No se pudo analizar", r.json()["mensaje"])

    def test_archivo_que_no_es_imagen_explica_el_error(self):
        falso = SimpleUploadedFile("hoja.jpg", b"esto no es una imagen", content_type="image/jpeg")
        r = self.client.post(reverse("subir"), {"titulo": "x", "modelo": "aislada", "foto": falso}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["ok"])
        self.assertIn("no es una imagen válida", r.json()["mensaje"])

    def test_seguimiento_sin_hoja_no_se_guarda_y_avisa(self):
        d = DiagnosticoHoja.objects.create(usuario=self.usuario, titulo="t", foto="hojas/x.jpg", deficiencia="Deficiencia de potasio",
                                           plan_accion="-", modelo="aislada", confianza=90)
        r = self.client.post(reverse("detalle", args=[d.pk]), {"accion": "add_followup", "foto": foto((255, 255, 255))})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(SeguimientoFoto.objects.exists())
        r = self.client.get(reverse("detalle", args=[d.pk]))
        self.assertContains(r, "No se detectó una hoja")

    def test_pagina_de_subida_ofrece_la_camara(self):
        r = self.client.get(reverse("subir"))
        self.assertContains(r, 'capture="environment"')
        self.assertContains(r, 'data-camara-para="#id_foto"')
        self.assertIn("camera=(self)", r["Permissions-Policy"])


class AplicacionInstalableTest(TestCase):
    def test_service_worker_en_la_raiz_y_publico(self):
        r = self.client.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r["Content-Type"])
        self.assertIn("caches.open", r.content.decode())

    def test_pagina_sin_conexion_es_publica(self):
        r = self.client.get(reverse("sin_conexion"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "misma red Wi-Fi")

    def test_paginas_enlazan_el_manifiesto_y_no_dependen_de_cdn(self):
        User.objects.create_user("app", password=CLAVE)
        self.client.login(username="app", password=CLAVE)
        for nombre in ("panel", "subir"):
            r = self.client.get(reverse(nombre))
            self.assertContains(r, "manifest.webmanifest")
            self.assertNotContains(r, "cdnjs.cloudflare.com")   # Chart.js y Leaflet van incluidos: funciona sin internet


class ConsolaLimpiaTest(TestCase):
    """Lo que antes dejaba errores en la consola del navegador o del servidor."""

    def setUp(self):
        self.usuario = User.objects.create_user("consola", password=CLAVE)
        self.client.login(username="consola", password=CLAVE)

    def test_favicon_existe(self):
        r = self.client.get("/favicon.ico")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")

    @override_settings(DEBUG=False)
    def test_pagina_no_encontrada_propia(self):
        r = self.client.get("/esta-pagina-no-existe/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "No encontramos esta página", status_code=404)

    def test_pronostico_sin_coordenadas_no_es_error_http(self):
        from .models import Finca
        f = Finca.objects.create(usuario=self.usuario, nombre="Sin mapa", area_ha=1, lotes=1)
        r = self.client.get(reverse("plan_pronostico", args=[f.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["error"], "sin_coordenadas")

    def test_fuentes_y_librerias_locales(self):
        r = self.client.get(reverse("panel"))
        csp = r["Content-Security-Policy"]
        self.assertNotIn("googleapis", csp)
        self.assertNotIn("gstatic", csp)
        self.assertIn("tile.openstreetmap.org", csp)   # la vista «Mapa» del mapa no queda bloqueada
        from django.conf import settings
        estilos = (settings.BASE_DIR / "static" / "css" / "styles.css").read_text(encoding="utf-8")
        self.assertTrue(estilos.startswith("@import url('../vendor/fonts/plex.css')"))
        self.assertTrue((settings.BASE_DIR / "static" / "vendor" / "fonts" / "plex.css").exists())

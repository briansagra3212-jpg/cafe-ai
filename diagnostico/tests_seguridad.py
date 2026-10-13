"""Pruebas de seguridad: acceso sin sesión, aislamiento entre usuarios (IDOR), medios privados, subidas, límites y cabeceras."""
import io
import shutil
import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import AnalisisSuelo, DiagnosticoHoja, Finca, PlanNutricional, SeguimientoFoto
from .subidas import validar_imagen

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-prueba-")


def png(ancho=64, alto=64, formato="PNG"):
    b = io.BytesIO()
    Image.new("RGB", (ancho, alto), (30, 120, 60)).save(b, formato)
    return b.getvalue()


@override_settings(MEDIA_ROOT=MEDIA)
class SeguridadBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.a = User.objects.create_user("ana", password=CLAVE)
        self.b = User.objects.create_user("beto", password=CLAVE)
        self.finca = Finca.objects.create(usuario=self.a, nombre="Finca de Ana", area_ha=2, lotes=2)
        self.finca.sincronizar_lotes()
        self.suelo = AnalisisSuelo.objects.create(finca=self.finca, ph=5.0)
        self.plan = PlanNutricional.objects.create(finca=self.finca)
        self.diag = DiagnosticoHoja.objects.create(usuario=self.a, finca=self.finca, titulo="hoja", foto="hojas/2026/10/aaa.png",
                                                   deficiencia="Deficiencia de potasio", confianza=90)
        Path(MEDIA, "hojas/2026/10").mkdir(parents=True, exist_ok=True)
        Path(MEDIA, "hojas/2026/10/aaa.png").write_bytes(png())
        Path(MEDIA, "secreto.txt").write_text("no debe salir")

    def rutas_de_ana(self):
        f, d = self.finca.pk, self.diag.pk
        return [("detalle", [d]), ("eliminar", [d]), ("reporte", [d]), ("finca_detalle", [f]), ("finca_editar", [f]),
                ("finca_eliminar", [f]), ("lote_actualizar", [f, 1]), ("suelo_nuevo", [f]), ("suelo_editar", [f, self.suelo.pk]),
                ("plan_nutricional", [f]), ("plan_pronostico", [f]), ("plan_registrar", [f]), ("plan_pdf", [f]),
                ("precios_actualizar", [f]), ("plan_precios", [f])]


class AccesoSinSesionTest(SeguridadBase):
    def test_todas_las_rutas_privadas_redirigen_al_login(self):
        privadas = self.rutas_de_ana() + [("subir", []), ("panel", []), ("fincas", []), ("finca_nueva", []), ("historial", []),
                                          ("nutricion", []), ("guia_ciclo", []), ("geocodificar", []), ("inicio", []), ("finca", [])]
        for nombre, args in privadas:
            url = reverse(nombre, args=args)
            for metodo in (self.client.get, self.client.post):
                r = metodo(url)
                self.assertEqual(r.status_code, 302, f"{metodo.__name__} {nombre}")
                self.assertIn(reverse("login"), r["Location"], nombre)
        self.assertEqual(self.client.get("/media/hojas/2026/10/aaa.png").status_code, 302)

    def test_el_admin_exige_ser_staff(self):
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.client.login(username="ana", password=CLAVE)
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)   # un usuario normal no entra al admin
        self.assertIn("/admin/login/", r["Location"])

    def test_cerrar_sesion_solo_por_post(self):
        self.client.login(username="ana", password=CLAVE)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)


class AislamientoEntreUsuariosTest(SeguridadBase):
    def test_otro_usuario_recibe_404_en_todo(self):
        self.client.login(username="beto", password=CLAVE)
        for nombre, args in self.rutas_de_ana():
            for metodo in (self.client.get, self.client.post):
                r = metodo(reverse(nombre, args=args))
                self.assertEqual(r.status_code, 404, f"{metodo.__name__} {nombre} → {r.status_code}")
        self.assertTrue(Finca.objects.filter(pk=self.finca.pk).exists())
        self.assertTrue(DiagnosticoHoja.objects.filter(pk=self.diag.pk).exists())

    def test_la_guia_no_revela_fincas_ajenas(self):
        self.client.login(username="beto", password=CLAVE)
        r = self.client.get(reverse("guia_ciclo") + f"?finca={self.finca.pk}")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Finca de Ana")

    def test_no_se_puede_asociar_un_diagnostico_a_la_finca_de_otro(self):
        from .forms import DiagnosticoHojaForm
        f = DiagnosticoHojaForm({"titulo": "x", "finca": self.finca.pk, "modelo": "aislada"},
                                {"foto": SimpleUploadedFile("a.png", png(), "image/png")}, usuario=self.b)
        self.assertFalse(f.is_valid())
        self.assertIn("finca", f.errors)


class MediaPrivadaTest(SeguridadBase):
    def test_dueno_si_otro_no(self):
        url = "/media/hojas/2026/10/aaa.png"
        self.client.login(username="ana", password=CLAVE)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertIn("private", r["Cache-Control"])
        otro = Client()
        otro.login(username="beto", password=CLAVE)
        self.assertEqual(otro.get(url).status_code, 404)

    def test_no_sale_nada_fuera_de_las_fotos(self):
        self.client.login(username="ana", password=CLAVE)
        for ruta in ("secreto.txt", "../db.sqlite3", "hojas/../../.secret_key", "%2e%2e/%2e%2e/.secret_key", "hojas/2026/10/", "/etc/passwd"):
            self.assertEqual(self.client.get("/media/" + ruta).status_code, 404, ruta)

    def test_seguimiento_tambien_es_privado(self):
        Path(MEDIA, "seguimientos").mkdir(exist_ok=True)
        Path(MEDIA, "seguimientos/s.png").write_bytes(png())
        SeguimientoFoto.objects.create(diagnostico=self.diag, foto="seguimientos/s.png")
        self.client.login(username="beto", password=CLAVE)
        self.assertEqual(self.client.get("/media/seguimientos/s.png").status_code, 404)
        self.client.login(username="ana", password=CLAVE)
        self.assertEqual(self.client.get("/media/seguimientos/s.png").status_code, 200)


class SubidasTest(SeguridadBase):
    def test_acepta_imagenes_reales(self):
        for formato, tipo in (("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")):
            validar_imagen(SimpleUploadedFile("x", png(formato=formato), tipo))

    def test_rechaza_lo_que_no_es_imagen_aunque_diga_serlo(self):
        from django.core.exceptions import ValidationError
        casos = [b"<?php system($_GET['c']); ?>", b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>", b"GIF89a" + b"\0" * 20,
                 b"MZ\x90\x00" + b"\0" * 100, b"x", png()[:40]]
        for contenido in casos:
            with self.assertRaises(ValidationError, msg=contenido[:20]):
                validar_imagen(SimpleUploadedFile("foto.jpg", contenido, "image/jpeg"))

    def test_rechaza_tamano_y_dimensiones_absurdas(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            validar_imagen(SimpleUploadedFile("g.png", b"\x89PNG" + b"0" * (9 * 1024 * 1024), "image/png"))
        with self.assertRaises(ValidationError):
            validar_imagen(SimpleUploadedFile("p.png", png(8, 8), "image/png"))

    def test_los_archivos_se_guardan_con_nombre_aleatorio(self):
        from .subidas import ruta_hojas
        a = ruta_hojas(None, "../../etc/passwd.php")
        self.assertTrue(a.startswith("hojas/") and a.endswith(".jpg") and ".." not in a and "passwd" not in a)
        self.assertNotEqual(ruta_hojas(None, "foto.JPG"), ruta_hojas(None, "foto.JPG"))


class LoginYRegistroTest(SeguridadBase):
    def test_bloqueo_tras_cinco_fallos_incluso_con_la_clave_correcta(self):
        for _ in range(5):
            r = self.client.post(reverse("login"), {"username": "ana", "password": "mala"})
            self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("login"), {"username": "ana", "password": CLAVE})
        self.assertEqual(r.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_correcto_reinicia_el_contador(self):
        for _ in range(3):
            self.client.post(reverse("login"), {"username": "ana", "password": "mala"})
        r = self.client.post(reverse("login"), {"username": "ana", "password": CLAVE})
        self.assertEqual(r.status_code, 302)

    def test_no_hay_redireccion_abierta(self):
        r = self.client.post(reverse("login") + "?next=https://evil.example/", {"username": "ana", "password": CLAVE})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(r["Location"].startswith("http"))

    def test_contrasenas_debiles_se_rechazan(self):
        for clave in ("12345678", "password", "ana12345", "corta"):
            r = self.client.post(reverse("registro"), {"username": "nuevo", "password1": clave, "password2": clave})
            self.assertEqual(r.status_code, 200, clave)
            self.assertFalse(User.objects.filter(username="nuevo").exists(), clave)
        r = self.client.post(reverse("registro"), {"username": "nuevo", "password1": "Cafe-Cenicafe-2026", "password2": "Cafe-Cenicafe-2026"})
        self.assertEqual(r.status_code, 302)

    @override_settings(REGISTRO_ABIERTO=False)
    def test_registro_se_puede_cerrar(self):
        self.assertEqual(self.client.get(reverse("registro")).status_code, 404)
        self.assertEqual(self.client.post(reverse("registro"), {"username": "x"}).status_code, 404)

    def test_limite_de_registros_por_ip(self):
        for i in range(5):
            self.client.post(reverse("registro"), {"username": f"u{i}", "password1": "Cafe-Cenicafe-2026", "password2": "Cafe-Cenicafe-2026"})
            self.client.logout()
        r = self.client.post(reverse("registro"), {"username": "u9", "password1": "Cafe-Cenicafe-2026", "password2": "Cafe-Cenicafe-2026"})
        self.assertEqual(r.status_code, 429)


class CabecerasYCsrfTest(SeguridadBase):
    def test_cabeceras(self):
        self.client.login(username="ana", password=CLAVE)
        r = self.client.get(reverse("panel"))
        csp = r["Content-Security-Policy"]
        for parte in ("default-src 'self'", "object-src 'none'", "frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'", "nonce-"):
            self.assertIn(parte, csp)
        self.assertNotIn("unsafe-eval", csp)
        script_src = [p for p in csp.split(";") if "script-src" in p][0]
        self.assertNotIn("unsafe-inline", script_src)
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["Referrer-Policy"], "same-origin")
        self.assertEqual(r["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertIn("no-store", r["Cache-Control"])
        nonce = csp.split("nonce-")[1].split("'")[0]
        self.assertContains(r, f'nonce="{nonce}"')

    def test_sin_scripts_externos(self):
        """Chart.js y Leaflet se sirven desde static/vendor (copias verificadas con su SHA-384): ningún script de terceros."""
        self.client.login(username="ana", password=CLAVE)
        r = self.client.get(reverse("finca_detalle", args=[self.finca.pk]))
        html = r.content.decode()
        self.assertNotRegex(html, r'<script[^>]+src="https?://')
        self.assertIn("vendor/chartjs/chart.umd.min.js", html)
        self.assertIn("vendor/leaflet/leaflet.min.js", html)
        self.assertNotIn("cdnjs", r["Content-Security-Policy"])

    def test_csrf_obligatorio(self):
        c = Client(enforce_csrf_checks=True)
        c.login(username="ana", password=CLAVE)
        self.assertEqual(c.post(reverse("finca_eliminar", args=[self.finca.pk])).status_code, 403)
        self.assertEqual(c.post(reverse("eliminar", args=[self.diag.pk])).status_code, 403)
        self.assertEqual(c.post(reverse("plan_precios", args=[self.finca.pk]), {"precio_urea": "1"}).status_code, 403)
        self.assertTrue(Finca.objects.filter(pk=self.finca.pk).exists())

    def test_xss_los_nombres_se_escapan(self):
        self.finca.nombre = "<script>alert(1)</script>"
        self.finca.save()
        self.client.login(username="ana", password=CLAVE)
        for nombre, args in (("finca_detalle", [self.finca.pk]), ("plan_nutricional", [self.finca.pk]), ("fincas", []), ("guia_ciclo", [])):
            r = self.client.get(reverse(nombre, args=args) + ("?finca=%d" % self.finca.pk if nombre == "guia_ciclo" else ""))
            self.assertNotContains(r, "<script>alert(1)</script>", msg_prefix=nombre)

    def test_debug_apagado_y_clave_propia(self):
        from django.conf import settings
        self.assertFalse(settings.DEBUG)
        self.assertNotIn("insecure", settings.SECRET_KEY)
        self.assertGreaterEqual(len(settings.SECRET_KEY), 50)
        self.assertTrue(settings.AUTH_PASSWORD_VALIDATORS)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)


class LimitesDeConsultasTest(SeguridadBase):
    def test_geocodificar_tiene_limite(self):
        from unittest import mock
        self.client.login(username="ana", password=CLAVE)
        with mock.patch("diagnostico.views.geocoding.buscar", return_value=([], [])):
            for _ in range(60):
                self.client.get(reverse("geocodificar") + "?q=chinchina")
            self.assertEqual(self.client.get(reverse("geocodificar") + "?q=chinchina").status_code, 429)

    def test_actualizar_precios_tiene_limite(self):
        from unittest import mock
        self.client.login(username="ana", password=CLAVE)
        with mock.patch("diagnostico.views.precios.actualizar", return_value=(False, "sin red")) as act:
            for _ in range(6):
                self.client.post(reverse("precios_actualizar", args=[self.finca.pk]))
        self.assertEqual(act.call_count, 3)


class ModelosTest(SeguridadBase):
    def test_modelo_alterado_no_se_carga(self):
        from django.conf import settings
        from .seguridad import verificar_modelo
        with tempfile.TemporaryDirectory() as t:
            falso = Path(t, "cafe_ai_efficientnet_b0_v3_best.pth")
            falso.write_bytes(b"no soy el modelo")
            with self.assertRaises(RuntimeError):
                verificar_modelo(falso)
        # los modelos reales del proyecto coinciden con lo registrado
        for ruta in (settings.MODEL_PATH, settings.MODEL_CAMPO_PATH):
            if Path(ruta).exists():
                verificar_modelo(ruta)

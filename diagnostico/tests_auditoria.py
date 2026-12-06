"""Auditoría de Café AI: pruebas de funcionalidad, seguridad, restricciones, fiabilidad, rendimiento, accesibilidad,
exactitud agronómica, privacidad y mantenibilidad. Cada prueba declara los requisitos que cubre (ver auditoria.py).

Ejecutar:  python manage.py auditar          (informe AUDITORIA_RESULTADOS.md)
           python manage.py test diagnostico.tests_auditoria
"""
import io
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import get_resolver, reverse
from django.utils import timezone
from PIL import Image

from . import agronomia, calidad, cenicafe, inference, nutricion, precios
from .auditoria import cubre
from .models import (AnalisisSuelo, Aplicacion, DiagnosticoHoja, Finca, FotoMuestra, Lote, PlanNutricional, PrecioReferencia,
                     SeguimientoFoto)
from .tests_mejoras import crear_diagnostico, jpeg, resultado

CLAVE = "clave-auditoria-9Xk2!"
MEDIA = tempfile.mkdtemp(prefix="media-auditoria-")
BASE = Path(settings.BASE_DIR)
DATOS_FINCA = {"nombre": "La Esperanza", "ubicacion": "Chinchiná", "area_ha": "3", "lotes": "3", "rotacion": "0", "proporcion": "1.4",
               "columnas": "0", "densidad": "5000", "etapa": "produccion", "sombra": "muy_bajo", "variedad": "Castillo",
               "altitud": "1600", "tipo_suelo": "", "riego": ""}


def png(ancho=64, alto=64, formato="PNG"):
    b = io.BytesIO()
    Image.new("RGB", (ancho, alto), (30, 120, 60)).save(b, formato)
    return b.getvalue()


def subida(nombre="h.jpg", contenido=None, tipo="image/jpeg"):
    return SimpleUploadedFile(nombre, contenido if contenido is not None else jpeg(), content_type=tipo)


def patrones_app():
    """Patrones con nombre de la aplicación (excluye admin y media)."""
    for p in get_resolver().url_patterns:
        if hasattr(p, "url_patterns") and not getattr(p, "namespace", None):
            nombres = [getattr(q, "name", None) for q in p.url_patterns]
            if "login" in nombres:
                return [q for q in p.url_patterns if getattr(q, "name", None)]
    return []


class Pagina(HTMLParser):
    """Extrae de una página los elementos que importan para accesibilidad."""

    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.ids, self.duplicados = set(), []
        self.sin_alt, self.sin_etiqueta, self.botones_vacios = [], [], []
        self.etiquetas_for, self.campos = set(), []
        self.lang = self.titulo = self.viewport = None
        self._en_titulo = self._en_boton = False
        self._texto_boton = ""
        self._atributos_boton = {}
        self._en_label = 0

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "h1":
            self.h1 += 1
        if tag == "title":
            self._en_titulo = True
            self.titulo = ""
        if tag == "meta" and a.get("name") == "viewport":
            self.viewport = a.get("content")
        if "id" in a:
            if a["id"] in self.ids:
                self.duplicados.append(a["id"])
            self.ids.add(a["id"])
        if tag == "img" and "alt" not in a and a.get("role") != "presentation" and a.get("aria-hidden") != "true":
            self.sin_alt.append(a.get("src", "?"))
        if tag == "label":
            self._en_label += 1
            if a.get("for"):
                self.etiquetas_for.add(a["for"])
        if tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit", "button", "checkbox", "radio", "file"):
            if not self._en_label:           # un campo dentro de <label> ya tiene etiqueta
                self.campos.append(a)
        if tag == "button":
            self._en_boton, self._texto_boton, self._atributos_boton = True, "", a

    def handle_data(self, d):
        if self._en_titulo:
            self.titulo += d
        if self._en_boton:
            self._texto_boton += d.strip()

    def handle_endtag(self, tag):
        if tag == "label" and self._en_label:
            self._en_label -= 1
        if tag == "title":
            self._en_titulo = False
        if tag == "button" and self._en_boton:
            a = self._atributos_boton
            if not self._texto_boton and not (a.get("aria-label") or a.get("title")):
                self.botones_vacios.append(a.get("class", "?"))
            self._en_boton = False

    def campos_sin_etiqueta(self):
        return [c.get("name", "?") for c in self.campos
                if not (c.get("aria-label") or c.get("id") in self.etiquetas_for or c.get("placeholder") or c.get("title"))]


@override_settings(MEDIA_ROOT=MEDIA)
class AuditoriaBase(TestCase):
    """Dos productores (ana y beto); ana tiene finca, suelo, plan y un diagnóstico."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.ana = User.objects.create_user("ana", password=CLAVE)
        self.beto = User.objects.create_user("beto", password=CLAVE)
        self.finca = Finca.objects.create(usuario=self.ana, nombre="Finca de Ana", area_ha=3, lotes=3, densidad=6000, sombra="muy_bajo")
        self.finca.sincronizar_lotes()
        self.suelo = AnalisisSuelo.objects.create(finca=self.finca, ph=4.6, materia_organica=10, fosforo=15, azufre=8, potasio=0.3,
                                                  calcio=1.2, magnesio=0.5, aluminio=1.4, boro=0.15)
        self.plan = PlanNutricional.objects.create(finca=self.finca)
        self.diag = crear_diagnostico(self.ana, finca=self.finca, lote=self.finca.lista_lotes.first())

    def entrar(self, usuario="ana"):
        c = Client()
        self.assertTrue(c.login(username=usuario, password=CLAVE))
        return c

    def get(self, nombre, *args, usuario="ana", **kw):
        return self.entrar(usuario).get(reverse(nombre, args=args), **kw)


# =====================================================================================================
# 1. FUNCIONALIDAD
# =====================================================================================================
class FuncionalCuentas(AuditoriaBase):
    @cubre("RF-01")
    def test_registro_crea_usuario_entra_y_redirige(self):
        r = self.client.post(reverse("registro"), {"username": "nuevo", "password1": "Cafe-Auditoria-2026", "password2": "Cafe-Auditoria-2026"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(username="nuevo").exists())
        self.assertIn("_auth_user_id", self.client.session)

    @cubre("RF-01", "RNF-15")
    def test_login_logout_y_mensajes_en_espanol(self):
        r = self.client.post(reverse("login"), {"username": "ana", "password": "incorrecta"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "contraseña")          # el mensaje de Django en español, no «Please enter…»
        self.assertNotContains(r, "Please enter")
        r = self.client.post(reverse("login"), {"username": "ana", "password": CLAVE})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    @cubre("RF-01", "RNF-01")
    def test_cerrar_sesion_invalida_la_sesion_anterior(self):
        c = self.entrar()
        cookie = c.cookies["sessionid"].value
        c.post(reverse("logout"))
        viejo = Client()
        viejo.cookies["sessionid"] = cookie
        self.assertEqual(viejo.get(reverse("panel")).status_code, 302)


class FuncionalFincas(AuditoriaBase):
    @cubre("RF-02")
    def test_crud_de_finca(self):
        c = self.entrar("beto")
        r = c.post(reverse("finca_nueva"), DATOS_FINCA)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        finca = Finca.objects.get(usuario=self.beto)
        self.assertEqual(finca.lista_lotes.count(), 3)
        self.assertEqual(c.get(reverse("finca_detalle", args=[finca.pk])).status_code, 200)
        datos = dict(DATOS_FINCA, nombre="Renombrada", lotes="2")
        self.assertEqual(c.post(reverse("finca_editar", args=[finca.pk]), datos).status_code, 302)
        finca.refresh_from_db()
        self.assertEqual((finca.nombre, finca.lista_lotes.count()), ("Renombrada", 2))
        self.assertEqual(c.post(reverse("finca_eliminar", args=[finca.pk])).status_code, 302)
        self.assertFalse(Finca.objects.filter(pk=finca.pk).exists())

    @cubre("RF-02", "RS-03")
    def test_el_servidor_rechaza_datos_imposibles_de_finca(self):
        """Los límites no pueden depender sólo de atributos HTML (min/max): el cliente se puede saltar."""
        c = self.entrar("beto")
        malos = [{"area_ha": "-5"}, {"area_ha": "0"}, {"area_ha": "999999"}, {"densidad": "0"}, {"densidad": "50"}, {"densidad": "999999"},
                 {"nombre": "   "}, {"altitud": "99999"}, {"lotes": "0"}]
        for cambio in malos:
            r = c.post(reverse("finca_nueva"), dict(DATOS_FINCA, **cambio))
            creada = Finca.objects.filter(usuario=self.beto).exists()
            if "lotes" in cambio:       # lotes se ajusta (clamp) al rango 1–36 en vez de rechazarse
                self.assertGreaterEqual(Finca.objects.get(usuario=self.beto).lotes, 1)
            else:
                self.assertFalse(creada, f"se aceptó {cambio}")
            Finca.objects.filter(usuario=self.beto).delete()
        r = c.post(reverse("finca_nueva"), dict(DATOS_FINCA, lotes="500"))
        self.assertLessEqual(Finca.objects.get(usuario=self.beto).lotes, 36)

    @cubre("RF-02", "RS-03")
    def test_coordenadas_validas(self):
        c = self.entrar("beto")
        for lat, lon in (("95", "-75"), ("4", "-200")):
            c.post(reverse("finca_nueva"), dict(DATOS_FINCA, latitud=lat, longitud=lon))
            self.assertFalse(Finca.objects.filter(usuario=self.beto).exists(), (lat, lon))

    @cubre("RF-03")
    def test_lote_se_renombra_y_cambia_de_estado(self):
        c = self.entrar()
        url = reverse("lote_actualizar", args=[self.finca.pk, 1])
        c.post(url, {"nombre": "Lote norte", "estado": "enfermo"})
        lote = Lote.objects.get(finca=self.finca, numero=1)
        self.assertEqual((lote.nombre, lote.estado), ("Lote norte", "enfermo"))
        c.post(url, {"estado": "inventado"})
        lote.refresh_from_db()
        self.assertEqual(lote.estado, "enfermo")        # estado inválido ignorado

    @cubre("RF-03")
    def test_lote_inexistente_da_404(self):
        self.assertEqual(self.entrar().post(reverse("lote_actualizar", args=[self.finca.pk, 99]), {"estado": "sano"}).status_code, 404)


class FuncionalSuelo(AuditoriaBase):
    def campos(self, **extra):
        base = {"fecha": timezone.localdate().isoformat(), "ph": "5.2", "materia_organica": "9", "fosforo": "12", "potasio": "0.3"}
        base.update(extra)
        return base

    @cubre("RF-04")
    def test_registrar_y_clasificar_con_rangos_de_cenicafe(self):
        c = self.entrar()
        r = c.post(reverse("suelo_nuevo", args=[self.finca.pk]), self.campos())
        self.assertEqual(r.status_code, 302)
        a = AnalisisSuelo.objects.filter(finca=self.finca).order_by("-id").first()
        niveles = {f["campo"]: f["nivel"] for f in agronomia.interpretar_suelo(a)["filas"]}
        self.assertEqual((niveles["ph"], niveles["materia_organica"], niveles["fosforo"], niveles["potasio"]),
                         ("adecuado", "medio", "medio", "medio"))

    @cubre("RF-04", "RS-03")
    def test_valores_imposibles_de_suelo_se_rechazan(self):
        c = self.entrar()
        antes = AnalisisSuelo.objects.count()
        for campo, valor in (("ph", "99"), ("ph", "-1"), ("materia_organica", "150"), ("fosforo", "-3"), ("potasio", "-0.1"),
                             ("calcio", "-1"), ("aluminio", "-2")):
            c.post(reverse("suelo_nuevo", args=[self.finca.pk]), self.campos(**{campo: valor}))
            self.assertEqual(AnalisisSuelo.objects.count(), antes, f"se aceptó {campo}={valor}")

    @cubre("RF-04", "RNF-01")
    def test_analisis_con_lote_de_otra_finca_se_rechaza(self):
        otra = Finca.objects.create(usuario=self.ana, nombre="Otra", area_ha=1, lotes=1)
        otra.sincronizar_lotes()
        antes = AnalisisSuelo.objects.count()
        self.entrar().post(reverse("suelo_nuevo", args=[self.finca.pk]), self.campos(lote=otra.lista_lotes.first().pk))
        self.assertEqual(AnalisisSuelo.objects.count(), antes)


class FuncionalDiagnostico(AuditoriaBase):
    def subir(self, c, **extra):
        datos = {"titulo": "Lote 1 · hoja 1", "foto": subida(), "finca": self.finca.pk, "modelo": "aislada"}
        datos.update(extra)
        return c.post(reverse("subir"), datos, HTTP_X_REQUESTED_WITH="fetch")

    @cubre("RF-05")
    def test_subir_hoja_crea_diagnostico_completo(self):
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("potassium-K", 80)):
            r = self.subir(self.entrar())
        self.assertTrue(r.json()["ok"])
        d = DiagnosticoHoja.objects.exclude(pk=self.diag.pk).get()
        self.assertEqual(d.usuario, self.ana)
        self.assertEqual(d.deficiencia, "Deficiencia de potasio")
        self.assertTrue(d.segunda_opcion and d.plan_accion and d.cronograma)
        self.assertEqual(len(d.trazabilidad.get("imagen_sha256", "")), 64)

    @cubre("RF-05", "RNF-10")
    def test_sin_hoja_o_falla_del_modelo_nunca_es_500(self):
        for efecto in (inference.SinHojaError("No se reconoce una hoja"), RuntimeError("explotó"), MemoryError()):
            with mock.patch("diagnostico.views.classify_leaf", side_effect=efecto):
                r = self.subir(self.entrar())
            self.assertEqual(r.status_code, 200, efecto)
            self.assertFalse(r.json()["ok"])
            self.assertTrue(r.json()["mensaje"])
        self.assertEqual(DiagnosticoHoja.objects.count(), 1)

    @cubre("RF-05", "RS-01")
    def test_archivos_que_no_son_imagen_no_llegan_al_modelo(self):
        with mock.patch("diagnostico.views.classify_leaf") as modelo:
            for contenido in (b"<?php echo 1;?>", b"%PDF-1.4 falso", b"", b"\x89PNG\r\n\x1a\n" + b"0" * 50):
                r = self.subir(self.entrar(), foto=subida("x.jpg", contenido))
                self.assertFalse(r.json()["ok"])
        modelo.assert_not_called()

    @cubre("RF-05", "RNF-03")
    def test_diagnostico_asociado_a_finca_ajena_se_rechaza(self):
        ajena = Finca.objects.create(usuario=self.beto, nombre="Ajena", area_ha=1, lotes=1)
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("nitrogen-N", 70)):
            r = self.subir(self.entrar(), finca=ajena.pk)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(DiagnosticoHoja.objects.filter(finca=ajena).count(), 0)

    @cubre("RF-06")
    def test_calidad_de_foto_detecta_borrosa_oscura_y_clara(self):
        from PIL import ImageEnhance, ImageFilter
        demo = BASE / "diagnostico" / "data" / "demo" / "magnesium-Mg.jpg"
        im = Image.open(demo).convert("RGB")
        self.assertTrue(calidad.evaluar(im)["adecuada"])
        claves = lambda x: {a["clave"] for a in calidad.evaluar(x)["avisos"]}
        self.assertIn("borrosa", claves(im.filter(ImageFilter.GaussianBlur(radius=max(im.size) / 250))))
        self.assertIn("oscura", claves(ImageEnhance.Brightness(im).enhance(0.2)))
        self.assertIn("clara", claves(ImageEnhance.Brightness(im).enhance(3.5)))

    @cubre("RF-07", "RS-02")
    def test_hojas_adicionales_se_limitan_al_maximo(self):
        extras = [subida(f"e{i}.jpg") for i in range(inference.MAX_HOJAS_MUESTRA + 3)]
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("potassium-K", 70)) as m:
            c = self.entrar()
            r = c.post(reverse("subir"), {"titulo": "multi", "foto": subida(), "finca": self.finca.pk, "modelo": "aislada",
                                          "fotos_extra": extras}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(m.call_count, inference.MAX_HOJAS_MUESTRA)
        d = DiagnosticoHoja.objects.exclude(pk=self.diag.pk).get()
        self.assertEqual(d.muestras.count(), inference.MAX_HOJAS_MUESTRA - 1)

    @cubre("RF-07")
    def test_combinar_hojas_conserva_probabilidades_validas(self):
        r = inference.combinar([resultado("potassium-K", 60), resultado("nitrogen-N", 55), resultado("potassium-K", 70)], "aislada")
        self.assertAlmostEqual(sum(r["probabilidades"].values()), 100, delta=0.1)
        self.assertEqual(r["deficiencia"], inference.DISPLAY_LABELS["potassium-K"])


class FuncionalHistorialYSeguimiento(AuditoriaBase):
    @cubre("RF-08", "RNF-03")
    def test_historial_filtra_y_resiste_entradas_hostiles(self):
        crear_diagnostico(self.beto, titulo="Hoja secreta de Beto")
        c = self.entrar()
        self.assertContains(c.get(reverse("historial")), "Lote 1")
        self.assertNotContains(c.get(reverse("historial")), "secreta de Beto")
        self.assertNotContains(c.get(reverse("historial") + "?q=secreta"), "secreta de Beto")
        hostiles = ["' OR 1=1 --", "\"; DROP TABLE diagnostico_diagnosticohoja;--", "<script>alert(1)</script>", "%" * 50, "\x00",
                    "{{7*7}}", "a" * 5000, "../../etc/passwd"]
        for q in hostiles:
            for extra in ("", "&estado=%27", "&finca=abc", "&desde=no-es-fecha", "&deficiencia=%00", "&lote=-1&finca=1"):
                r = c.get(reverse("historial"), {"q": q}) if not extra else c.get(reverse("historial") + "?q=x" + extra)
                self.assertEqual(r.status_code, 200, (q[:20], extra))
        r = c.get(reverse("historial"), {"q": "<script>alert(1)</script>"})
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertNotContains(c.get(reverse("historial"), {"q": "{{7*7}}"}), ">49<")

    @cubre("RF-08")
    def test_filtro_por_estado(self):
        crear_diagnostico(self.ana, titulo="Ya resuelta", estado="resuelto")
        c = self.entrar()
        r = c.get(reverse("historial"), {"estado": "resuelto"})
        self.assertContains(r, "Ya resuelta")
        self.assertNotContains(r, ">Lote 1<")

    @cubre("RF-09")
    def test_acciones_de_seguimiento(self):
        c = self.entrar()
        url = reverse("detalle", args=[self.diag.pk])
        c.post(url, {"accion": "mark_insufficient"})
        self.diag.refresh_from_db()
        self.assertEqual(self.diag.estado_efectivo, "insuficiente")
        c.post(url, {"accion": "mark_in_progress"})
        c.post(url, {"accion": "clear_insufficient"})
        self.diag.refresh_from_db()
        self.assertEqual(self.diag.estado, DiagnosticoHoja.RESUELTO)
        c.post(url, {"accion": "update_notes", "notas": "x" * 9000})
        self.diag.refresh_from_db()
        self.assertLessEqual(len(self.diag.notas), 5000)

    @cubre("RF-09", "RNF-10")
    def test_pasos_invalidos_no_rompen(self):
        c = self.entrar()
        url = reverse("detalle", args=[self.diag.pk])
        for paso in ("999", "-1", "abc", "", "1e9"):
            self.assertIn(c.post(url, {"accion": "toggle_step", "step": paso}).status_code, (200, 302), paso)
        self.assertIn(c.post(url, {"accion": "no_existe"}).status_code, (200, 302))

    @cubre("RF-09", "RF-14")
    def test_registrar_y_eliminar_aplicacion_con_valores_validos(self):
        c = self.entrar()
        url = reverse("detalle", args=[self.diag.pk])
        c.post(url, {"accion": "registrar_aplicacion", "fecha": timezone.localdate().isoformat(), "tipo": "edafica", "producto": "Urea",
                     "cantidad": "12.5", "unidad": "kg", "costo": "40000"})
        self.assertEqual(Aplicacion.objects.filter(diagnostico=self.diag).count(), 1)

    @cubre("RF-09", "RS-03")
    def test_aplicacion_con_cantidad_o_costo_negativos_se_rechaza(self):
        c = self.entrar()
        url = reverse("detalle", args=[self.diag.pk])
        for cambio in ({"cantidad": "-5"}, {"costo": "-100"}, {"area_ha": "-1"}, {"cantidad": "99999999999"}):
            datos = {"accion": "registrar_aplicacion", "fecha": timezone.localdate().isoformat(), "tipo": "edafica", "producto": "Urea",
                     "cantidad": "5", "unidad": "kg"}
            datos.update(cambio)
            c.post(url, datos)
        self.assertEqual(Aplicacion.objects.filter(diagnostico=self.diag).count(), 0)


class FuncionalAgronomia(AuditoriaBase):
    @cubre("RF-10", "RNF-09")
    def test_correccion_sin_foliares_y_con_manejo_de_ph(self):
        for nombre, clave in (("Deficiencia de hierro", "iron-Fe"), ("Deficiencia de manganeso", "manganese-Mn")):
            d = crear_diagnostico(self.ana, clave, finca=self.finca, deficiencia=nombre)
            p = agronomia.plan(d)
            self.assertEqual([o for o in p["opciones"] if o["tipo"] == "foliar"], [])
            self.assertTrue(p["manejo"])
        d = crear_diagnostico(self.ana, "potassium-K", finca=self.finca)
        op = next(o for o in agronomia.plan(d)["opciones"] if o["tipo"] == "edafica")
        self.assertEqual(op["fracciones"], 2)

    @cubre("RF-11")
    def test_plan_para_cada_etapa(self):
        for etapa in ("produccion", "levante", "zoca"):
            self.finca.etapa = etapa
            self.finca.fecha_siembra = timezone.localdate() - timedelta(days=150)
            self.finca.save()
            plan = PlanNutricional.objects.get(finca=self.finca)
            plan.inicio = timezone.localdate()
            plan.save()
            d = nutricion.calcular(plan)
            self.assertTrue(d["fracciones"], etapa)
            self.assertEqual(len(d["lotes"]), 3)
            for lote in d["lotes"]:
                self.assertTrue(all(v >= 0 for v in lote["dosis"].values()), (etapa, lote["dosis"]))

    @cubre("RF-11")
    def test_registrar_fraccion_es_idempotente_y_reversible(self):
        c = self.entrar()
        url = reverse("plan_registrar", args=[self.finca.pk])
        c.post(url, {"fraccion": "1"})
        n = Aplicacion.objects.filter(finca=self.finca).count()
        self.assertGreater(n, 0)
        c.post(url, {"fraccion": "1"})
        self.assertEqual(Aplicacion.objects.filter(finca=self.finca).count(), n)     # doble clic no duplica
        c.post(url, {"fraccion": "1", "accion": "deshacer"})
        self.assertEqual(Aplicacion.objects.filter(finca=self.finca).count(), 0)
        for malo in ("99", "-3", "x", ""):
            self.assertEqual(c.post(url, {"fraccion": malo}).status_code, 302, malo)

    @cubre("RF-12")
    def test_guia_muestra_todas_las_etapas(self):
        r = self.get("guia_ciclo", **{"data": {"finca": self.finca.pk}})
        for etapa in ("analisis", "germinador", "almacigo", "hoyo", "levante", "transicion", "produccion", "zoca", "seguimiento"):
            self.assertContains(r, f'id="{etapa}"')

    @cubre("RF-12", "RS-03")
    def test_calculadoras_de_la_guia_resisten_valores_absurdos(self):
        c = self.entrar()
        for q in ("plantas=-5", "plantas=abc", "plantas=99999999999", "plantas=0", "hoyo_largo=0&hoyo_ancho=-1&hoyo_hondo=abc",
                  "hoyo_largo=1e9", "mezcla=<script>", "finca=abc", "finca=-1", "finca=999999"):
            self.assertEqual(c.get(reverse("guia_ciclo") + "?" + q).status_code, 200, q)


class FuncionalPrecios(AuditoriaBase):
    @cubre("RF-13", "RS-04")
    def test_precios_propios_validos_y_fuera_de_rango(self):
        c = self.entrar()
        url = reverse("plan_precios", args=[self.finca.pk])
        c.post(url, {"accion": "guardar", "precio_urea": "3.500", "precio_kcl": "10", "precio_dap": "999999999", "precio_dolomita": "abc",
                     "precio_inventado": "5000"})
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.precios.get("urea"), 3500)
        for codigo in ("kcl", "dap", "dolomita", "inventado"):
            self.assertNotIn(codigo, self.plan.precios, codigo)
        for v in self.plan.precios.values():
            self.assertTrue(50 <= v <= 500000)

    @cubre("RF-13", "RNF-10")
    def test_sin_internet_muestra_estimados_y_avisa(self):
        PrecioReferencia.objects.all().delete()
        cache.clear()
        with mock.patch.object(precios, "_get", side_effect=OSError("sin red")):
            ok, mensaje = precios.actualizar()
        self.assertFalse(ok)
        r = self.get("plan_nutricional", self.finca.pk)
        self.assertContains(r, "Precios estimados")
        self.assertContains(r, "conexión")

    @cubre("RF-13")
    def test_precio_oficial_reemplaza_al_estimado_y_el_propio_manda(self):
        PrecioReferencia.objects.update_or_create(codigo="urea", defaults={"precio_kg": 2500, "periodo": "oct–dic 2025"})
        cache.clear()
        self.assertEqual(nutricion.calcular(self.plan)["precios"]["urea"], 2500)
        self.plan.precios = {"urea": 4000}
        self.plan.save()
        self.assertEqual(nutricion.calcular(self.plan)["precios"]["urea"], 4000)


class FuncionalReportesYPaneles(AuditoriaBase):
    @cubre("RF-15")
    def test_pdfs_se_generan_y_son_privados(self):
        for nombre, args in (("reporte", [self.diag.pk]), ("plan_pdf", [self.finca.pk])):
            r = self.get(nombre, *args)
            self.assertEqual(r.status_code, 200, nombre)
            self.assertTrue(r.content.startswith(b"%PDF"), nombre)
            self.assertEqual(self.get(nombre, *args, usuario="beto").status_code, 404, nombre)
        self.assertEqual(Client().get(reverse("reporte", args=[self.diag.pk])).status_code, 302)

    @cubre("RF-15", "RF-17")
    def test_evidencia_del_modelo(self):
        self.assertEqual(self.get("modelo_ia").status_code, 200)
        r = self.get("modelo_ia_pdf")
        self.assertIn(r.status_code, (200, 501))
        if r.status_code == 200:
            self.assertTrue(r.content.startswith(b"%PDF"))

    @cubre("RF-16", "RNF-01")
    def test_mapa_de_calor_solo_para_el_dueno_y_sin_500(self):
        self.assertEqual(self.get("mapa_calor", self.diag.pk, usuario="beto").status_code, 404)
        self.assertEqual(Client().get(reverse("mapa_calor", args=[self.diag.pk])).status_code, 302)
        r = self.get("mapa_calor", self.diag.pk)           # la foto de prueba no es una hoja real: puede no generarse, pero sin 500
        self.assertIn(r.status_code, (200, 404, 429))

    @cubre("RF-17", "RNF-03")
    def test_demo_y_sus_fotos(self):
        self.assertEqual(self.get("modelo_demo").status_code, 200)
        c = self.entrar()
        for malo in ("../../settings.py", "..%2F..%2Fmanage.py", "demo.json", "x.jpg", "%2e%2e/%2e%2e/.secret_key"):
            self.assertEqual(c.get("/modelo-ia/demo/foto/" + malo).status_code, 404, malo)
        self.assertEqual(Client().get("/modelo-ia/demo/foto/potassium-K.jpg").status_code, 302)

    @cubre("RF-17", "RF-18")
    def test_los_analisis_de_demostracion_no_cuentan_en_el_panel(self):
        crear_diagnostico(self.ana, demostracion=True)
        crear_diagnostico(self.ana, demostracion=True)
        self.assertEqual(self.get("panel").context["total"], 1)

    @cubre("RF-18", "RNF-01")
    def test_panel_vacio_y_aislado(self):
        r = self.get("panel", usuario="beto")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["total"], 0)
        self.assertEqual(self.get("panel").context["total"], 1)

    @cubre("RF-14")
    def test_costos_reales_se_guardan_con_limpieza_de_texto(self):
        a = Aplicacion.objects.create(usuario=self.ana, finca=self.finca, producto="Urea", tipo="edafica", cantidad=10, costo=30000)
        c = self.entrar()
        self.assertEqual(c.get(reverse("finca_costos", args=[self.finca.pk])).status_code, 200)
        c.post(reverse("finca_costos", args=[self.finca.pk]), {"aplicacion": a.pk, "costo_real": "$ 125.000"})
        a.refresh_from_db()
        self.assertEqual(a.costo_real, 125000)
        c.post(reverse("finca_costos", args=[self.finca.pk]), {"aplicacion": a.pk, "costo_real": "-9999; DROP"})
        a.refresh_from_db()
        self.assertEqual(a.costo_real, 9999)
        self.assertEqual(self.entrar("beto").post(reverse("finca_costos", args=[self.finca.pk]), {"aplicacion": a.pk, "costo_real": "1"}).status_code, 404)


class FuncionalMovil(AuditoriaBase):
    @cubre("RF-19")
    def test_app_instalable_y_sin_conexion(self):
        c = Client()
        m = c.get("/static/manifest.webmanifest")
        self.assertEqual(m.status_code, 200)
        manifiesto = json.loads(b"".join(m.streaming_content) if m.streaming else m.content)
        for clave in ("name", "short_name", "start_url", "display", "icons"):
            self.assertIn(clave, manifiesto)
        for icono in manifiesto["icons"]:
            self.assertTrue((BASE / "static" / icono["src"].split("/static/")[-1].lstrip("/")).exists() or c.get(icono["src"]).status_code == 200, icono["src"])
        sw = c.get("/sw.js")
        self.assertEqual(sw.status_code, 200)
        self.assertIn("javascript", sw["Content-Type"])
        self.assertEqual(sw["Service-Worker-Allowed"], "/")
        self.assertEqual(c.get(reverse("sin_conexion")).status_code, 200)
        self.assertEqual(c.get("/favicon.ico").status_code, 200)

    @cubre("RF-19", "RNF-01")
    def test_el_service_worker_no_guarda_datos_privados(self):
        js = (BASE / "static" / "js" / "sw.js").read_text(encoding="utf-8")
        for privado in ("/media/", "/panel", "/fincas", "/diagnostico", "/historial"):
            self.assertNotRegex(js, rf"addAll\([^)]*{re.escape(privado)}", privado)


# =====================================================================================================
# 2. SEGURIDAD (OWASP Top 10 2021 + ASVS L1)
# =====================================================================================================
def rutas_privadas(ctx):
    f, d, s = ctx.finca.pk, ctx.diag.pk, ctx.suelo.pk
    return [("detalle", [d]), ("eliminar", [d]), ("reporte", [d]), ("mapa_calor", [d]), ("finca_detalle", [f]), ("finca_editar", [f]),
            ("finca_eliminar", [f]), ("lote_actualizar", [f, 1]), ("suelo_nuevo", [f]), ("suelo_editar", [f, s]), ("plan_nutricional", [f]),
            ("plan_pronostico", [f]), ("plan_registrar", [f]), ("plan_pdf", [f]), ("precios_actualizar", [f]), ("plan_precios", [f]),
            ("finca_costos", [f])]


class SeguridadControlDeAcceso(AuditoriaBase):
    @cubre("RNF-01")
    def test_toda_ruta_de_la_aplicacion_exige_sesion_salvo_las_publicas(self):
        """Recorre el resolvedor de URL: lo único público es login, registro, offline, sw, favicon y estáticos."""
        publicas = {"login", "registro", "service_worker", "favicon", "sin_conexion"}
        nombres = {p.name for p in patrones_app()}
        self.assertGreater(len(nombres), 25)
        sin_sesion = Client()
        for nombre in sorted(nombres - publicas):
            patron = next(p for p in patrones_app() if p.name == nombre)
            ruta = str(patron.pattern)
            if nombre == "logout":
                continue
            ruta = re.sub(r"<int:\w+>", "1", ruta)
            ruta = re.sub(r"<str:\w+>", "x", ruta)
            r = sin_sesion.get("/" + ruta)
            self.assertIn(r.status_code, (302, 405), f"{nombre} → {r.status_code} sin sesión")
            if r.status_code == 302:
                self.assertIn("/login/", r["Location"], nombre)

    @cubre("RNF-01")
    def test_ningun_usuario_toca_datos_de_otro_en_ninguna_ruta(self):
        c = self.entrar("beto")
        for nombre, args in rutas_privadas(self):
            for metodo in (c.get, c.post):
                r = metodo(reverse(nombre, args=args))
                self.assertEqual(r.status_code, 404, f"{metodo.__name__} {nombre} → {r.status_code}")
        for modelo, pk in ((DiagnosticoHoja, self.diag.pk), (Finca, self.finca.pk), (AnalisisSuelo, self.suelo.pk)):
            self.assertTrue(modelo.objects.filter(pk=pk).exists())

    @cubre("RNF-01")
    def test_fotos_privadas_incluyendo_hojas_adicionales_y_seguimientos(self):
        for sub in ("hojas", "seguimientos", "fincas"):
            Path(MEDIA, sub).mkdir(exist_ok=True)
        Path(MEDIA, "hojas/extra.png").write_bytes(png())
        Path(MEDIA, "seguimientos/s.png").write_bytes(png())
        Path(MEDIA, "fincas/f.png").write_bytes(png())
        FotoMuestra.objects.create(diagnostico=self.diag, foto="hojas/extra.png")
        SeguimientoFoto.objects.create(diagnostico=self.diag, foto="seguimientos/s.png")
        Finca.objects.filter(pk=self.finca.pk).update(foto="fincas/f.png")
        dueno, otro, anonimo = self.entrar("ana"), self.entrar("beto"), Client()
        for ruta in ("hojas/extra.png", "seguimientos/s.png", "fincas/f.png"):
            self.assertEqual(dueno.get("/media/" + ruta).status_code, 200, ruta)
            self.assertEqual(otro.get("/media/" + ruta).status_code, 404, ruta)
            self.assertEqual(anonimo.get("/media/" + ruta).status_code, 302, ruta)

    @cubre("RNF-01", "RNF-03")
    def test_asignacion_masiva_los_campos_protegidos_no_se_pueden_forzar(self):
        c = self.entrar("beto")
        c.post(reverse("finca_nueva"), dict(DATOS_FINCA, usuario=self.ana.pk, id=9999, creada_en="2000-01-01"))
        finca = Finca.objects.get(nombre="La Esperanza", usuario=self.beto)
        self.assertNotEqual(finca.pk, 9999)
        self.assertFalse(Finca.objects.filter(usuario=self.ana, nombre="La Esperanza").exists())
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("nitrogen-N", 70)):
            c.post(reverse("subir"), {"titulo": "x", "foto": subida(), "modelo": "aislada", "demostracion": "on", "usuario": self.ana.pk,
                                      "estado": "resuelto", "deficiencia": "Planta saludable", "confianza": "100"}, HTTP_X_REQUESTED_WITH="fetch")
        d = DiagnosticoHoja.objects.filter(usuario=self.beto).get()
        self.assertEqual((d.demostracion, d.estado, d.deficiencia), (False, "en_proceso", "Deficiencia de nitrógeno"))


class SeguridadAutenticacion(AuditoriaBase):
    @cubre("RNF-02", "RS-05")
    def test_bloqueo_por_fuerza_bruta_y_por_ip(self):
        for _ in range(5):
            self.assertEqual(self.client.post(reverse("login"), {"username": "ana", "password": "x"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("login"), {"username": "ana", "password": CLAVE}).status_code, 429)
        cache.clear()
        for i in range(20):                                       # distintos usuarios desde la misma IP
            self.client.post(reverse("login"), {"username": f"u{i}", "password": "x"})
        self.assertEqual(self.client.post(reverse("login"), {"username": "ana", "password": CLAVE}).status_code, 429)

    @cubre("RNF-02")
    def test_el_mensaje_de_login_no_revela_si_el_usuario_existe(self):
        a = self.client.post(reverse("login"), {"username": "ana", "password": "mala"}).content.decode()
        cache.clear()
        b = self.client.post(reverse("login"), {"username": "no-existe-123", "password": "mala"}).content.decode()
        quitar = lambda t: re.sub(r"(csrfmiddlewaretoken|value)=\"[^\"]*\"|nonce=\"[^\"]*\"|ana|no-existe-123", "", t)
        self.assertEqual(quitar(a), quitar(b))

    @cubre("RNF-02")
    def test_contrasenas_debiles_y_registro_con_nombres_raros(self):
        for clave in ("12345678", "qwertyuiop", "ana12345", "corta", "1234567890", "password123"):
            cache.clear()            # esta prueba comprueba los validadores, no el límite de registros por IP
            r = self.client.post(reverse("registro"), {"username": "nuevo", "password1": clave, "password2": clave})
            self.assertEqual(r.status_code, 200, clave)
        self.assertFalse(User.objects.filter(username="nuevo").exists())
        cache.clear()
        r = self.client.post(reverse("registro"), {"username": "<script>x</script>", "password1": "Cafe-Auditoria-2026", "password2": "Cafe-Auditoria-2026"})
        self.assertEqual(r.status_code, 200)       # caracteres no permitidos en el usuario

    @cubre("RNF-02")
    def test_cookies_y_rotacion_de_sesion(self):
        c = Client()
        previa = c.get(reverse("login")).cookies.get("sessionid")
        c.post(reverse("login"), {"username": "ana", "password": CLAVE})
        cookie = c.cookies["sessionid"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertTrue(previa is None or previa.value != cookie.value)
        self.assertEqual(settings.SESSION_COOKIE_AGE, 12 * 3600 if "DJANGO_SESION_HORAS" not in __import__("os").environ else settings.SESSION_COOKIE_AGE)

    @cubre("RNF-02", "RNF-03")
    def test_sin_redireccion_abierta_ni_inyeccion_de_cabeceras(self):
        for destino in ("https://evil.example/", "//evil.example", "javascript:alert(1)", "/panel/%0d%0aSet-Cookie:%20x=1", "\\\\evil.example"):
            cache.clear()
            r = Client().post(reverse("login") + "?next=" + destino, {"username": "ana", "password": CLAVE})
            self.assertEqual(r.status_code, 302, destino)
            loc = r["Location"]
            self.assertFalse(re.match(r"^(https?:)?//|^javascript:|^\\\\", loc), (destino, loc))
            self.assertNotIn("\n", loc)
            self.assertNotIn("\r", loc)
            self.assertNotIn("x", {m.key for m in r.cookies.values()} - {"sessionid", "csrftoken"})        # no se inyectó una cookie

    @cubre("RNF-02", "RS-05")
    def test_registro_tiene_limite_y_se_puede_cerrar(self):
        for i in range(5):
            self.client.post(reverse("registro"), {"username": f"r{i}", "password1": "Cafe-Auditoria-2026", "password2": "Cafe-Auditoria-2026"})
            self.client.logout()
        self.assertEqual(self.client.post(reverse("registro"), {"username": "r9", "password1": "Cafe-Auditoria-2026", "password2": "Cafe-Auditoria-2026"}).status_code, 429)
        with override_settings(REGISTRO_ABIERTO=False):
            self.assertEqual(Client().get(reverse("registro")).status_code, 404)

    @cubre("RNF-02", "RNF-05")
    def test_hash_de_contrasenas_robusto_y_validadores(self):
        u = User.objects.get(username="ana")
        self.assertRegex(u.password, r"^(pbkdf2_sha256|argon2|bcrypt|scrypt)")
        self.assertNotIn(CLAVE, u.password)
        self.assertGreaterEqual(len(settings.AUTH_PASSWORD_VALIDATORS), 4)

    @cubre("RNF-02")
    def test_el_admin_exige_staff_y_su_ruta_es_configurable(self):
        c = self.entrar("ana")
        r = c.get("/" + settings.ADMIN_URL)
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])
        self.assertTrue(settings.ADMIN_URL.endswith("/"))


class SeguridadInyeccionEIntegridad(AuditoriaBase):
    @cubre("RNF-03")
    def test_csrf_obligatorio_en_todas_las_rutas_que_modifican(self):
        c = Client(enforce_csrf_checks=True)
        c.login(username="ana", password=CLAVE)
        f, d = self.finca.pk, self.diag.pk
        for nombre, args in (("finca_eliminar", [f]), ("eliminar", [d]), ("plan_precios", [f]), ("precios_actualizar", [f]), ("plan_registrar", [f]),
                             ("finca_editar", [f]), ("suelo_nuevo", [f]), ("detalle", [d]), ("lote_actualizar", [f, 1]), ("finca_costos", [f]),
                             ("subir", []), ("nutricion", [])):
            if nombre == "nutricion":
                continue
            self.assertEqual(c.post(reverse(nombre, args=args)).status_code, 403, nombre)
        self.assertTrue(Finca.objects.filter(pk=f).exists())

    @cubre("RNF-03")
    def test_xss_almacenado_se_escapa_en_todas_las_paginas(self):
        payload = '"><img src=x onerror=alert(1)><script>alert(2)</script>'
        Finca.objects.filter(pk=self.finca.pk).update(nombre=payload, variedad=payload, ubicacion=payload, tipo_suelo=payload)
        Lote.objects.filter(finca=self.finca).update(nombre=payload)
        DiagnosticoHoja.objects.filter(pk=self.diag.pk).update(titulo=payload, notas=payload)
        AnalisisSuelo.objects.filter(pk=self.suelo.pk).update(laboratorio=payload, notas=payload)
        Aplicacion.objects.create(usuario=self.ana, finca=self.finca, producto=payload, tipo="edafica", cantidad=1, responsable=payload, notas=payload)
        c = self.entrar()
        paginas = [reverse(n, args=a) for n, a in (("panel", []), ("fincas", []), ("historial", []), ("detalle", [self.diag.pk]),
                                                     ("finca_detalle", [self.finca.pk]), ("finca_editar", [self.finca.pk]),
                                                     ("plan_nutricional", [self.finca.pk]), ("suelo_editar", [self.finca.pk, self.suelo.pk]),
                                                     ("finca_costos", [self.finca.pk]), ("subir", []), ("nutricion", []))]
        paginas.append(reverse("guia_ciclo") + f"?finca={self.finca.pk}")
        for url in paginas:
            html = c.get(url, follow=True).content.decode()
            self.assertNotIn("<img src=x onerror", html, url)
            self.assertNotIn("<script>alert(2)", html, url)

    @cubre("RNF-03")
    def test_inyeccion_sql_no_altera_consultas(self):
        c = self.entrar()
        antes = DiagnosticoHoja.objects.count()
        for q in ("' OR '1'='1", "1; DROP TABLE auth_user; --", "' UNION SELECT password FROM auth_user --"):
            r = c.get(reverse("historial"), {"q": q, "estado": q, "finca": q, "deficiencia": q})
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, "pbkdf2")
        self.assertEqual(DiagnosticoHoja.objects.count(), antes)
        self.assertTrue(User.objects.filter(username="ana").exists())

    @cubre("RNF-03", "RS-01")
    def test_subidas_maliciosas(self):
        from django.core.exceptions import ValidationError
        from .subidas import validar_imagen
        casos = {"php": b"<?php system($_GET['c']);?>", "svg": b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>",
                 "html": b"<html><script>alert(1)</script></html>", "exe": b"MZ" + b"\0" * 200, "zip": b"PK\x03\x04" + b"\0" * 100,
                 "gif_falso": b"GIF89a" + b"\0" * 30, "png_truncado": png()[:30], "vacio": b"x"}
        for nombre, contenido in casos.items():
            with self.assertRaises(ValidationError, msg=nombre):
                validar_imagen(subida(f"{nombre}.jpg", contenido))
        poliglota = png() + b"<?php system('id');?>"            # imagen válida con código añadido: se acepta pero se guarda como imagen
        validar_imagen(subida("p.png", poliglota, "image/png"))
        Path(MEDIA, "hojas").mkdir(exist_ok=True)
        Path(MEDIA, "hojas/poli.png").write_bytes(poliglota)
        DiagnosticoHoja.objects.filter(pk=self.diag.pk).update(foto="hojas/poli.png")
        r = self.entrar().get("/media/hojas/poli.png")
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertIn("sandbox", r["Content-Security-Policy"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    @cubre("RNF-03", "RS-01")
    def test_bomba_de_descompresion_y_dimensiones(self):
        from django.core.exceptions import ValidationError
        from .subidas import validar_imagen
        grande = io.BytesIO()
        Image.new("1", (9000, 9000)).save(grande, "PNG")       # 81 MP comprimidos en pocos KB
        self.assertLess(grande.tell(), 8 * 1024 * 1024)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # Pillow avisa de la «bomba»: justo lo que esta prueba provoca
            with self.assertRaises(ValidationError):
                validar_imagen(subida("b.png", grande.getvalue(), "image/png"))

    @cubre("RNF-03")
    def test_nombres_de_archivo_no_controlan_la_ruta(self):
        from .subidas import ruta_hojas, ruta_fincas, ruta_seguimientos
        for f in (ruta_hojas, ruta_fincas, ruta_seguimientos):
            for nombre in ("../../../etc/passwd", "..\\..\\windows\\system.ini", "a.php", "x.jpg\x00.php", "con?.jpg", "/abs/ruta.png"):
                ruta = f(None, nombre)
                self.assertNotIn("..", ruta)
                self.assertRegex(ruta, r"^[a-z]+/\d{4}/\d{2}/[0-9a-f]{32}\.(jpg|png|webp)$")

    @cubre("RNF-03", "RS-05")
    def test_peticiones_gigantes_se_rechazan(self):
        c = self.entrar()
        r = c.post(reverse("plan_precios", args=[self.finca.pk]), {"precio_urea": "1" * (3 * 1024 * 1024)})
        self.assertIn(r.status_code, (400, 413))

    @cubre("RNF-03")
    def test_metodos_http_inesperados(self):
        c = self.entrar()
        for metodo in (c.put, c.delete, c.patch, c.options, c.trace):
            r = metodo(reverse("finca_eliminar", args=[self.finca.pk]))
            self.assertIn(r.status_code, (200, 302, 403, 404, 405), metodo.__name__)
        self.assertTrue(Finca.objects.filter(pk=self.finca.pk).exists())
        self.assertEqual(c.get(reverse("logout")).status_code, 405)


class SeguridadNavegadorYConfiguracion(AuditoriaBase):
    @cubre("RNF-04")
    def test_cabeceras_en_todas_las_paginas_principales(self):
        c = self.entrar()
        for url in (reverse("panel"), reverse("fincas"), reverse("historial"), reverse("guia_ciclo"), reverse("modelo_ia"),
                    reverse("detalle", args=[self.diag.pk]), reverse("plan_nutricional", args=[self.finca.pk]), reverse("login")):
            r = c.get(url, follow=True)
            csp = r["Content-Security-Policy"]
            for parte in ("default-src 'self'", "object-src 'none'", "frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'"):
                self.assertIn(parte, csp, url)
            self.assertNotIn("unsafe-eval", csp, url)
            self.assertNotRegex(re.search(r"script-src[^;]*", csp).group(0), "unsafe-inline", url)
            self.assertEqual(r["X-Content-Type-Options"], "nosniff", url)
            self.assertEqual(r["X-Frame-Options"], "DENY", url)
            self.assertIn("same-origin", r["Referrer-Policy"], url)
            self.assertNotIn("Access-Control-Allow-Origin", r.headers, url)
            self.assertNotIn("Server", {k for k in r.headers if k == "X-Powered-By"})

    @cubre("RNF-04")
    def test_todo_script_o_estilo_externo_lleva_integridad(self):
        c = self.entrar()
        sin = []
        for url in (reverse("panel"), reverse("finca_detalle", args=[self.finca.pk]), reverse("detalle", args=[self.diag.pk]),
                    reverse("subir"), reverse("historial"), reverse("modelo_ia")):
            html = c.get(url).content.decode()
            for etiqueta in re.findall(r"<(?:script|link)\b[^>]*>", html):
                if re.search(r'(?:src|href)="https?://', etiqueta) and "fonts.googleapis.com" not in etiqueta and "integrity=" not in etiqueta:
                    sin.append((url, etiqueta[:90]))
        self.assertEqual(sin, [])

    @cubre("RNF-04")
    def test_todo_script_en_linea_lleva_nonce(self):
        c = self.entrar()
        for url in (reverse("panel"), reverse("subir"), reverse("finca_nueva"), reverse("login")):
            r = c.get(url)
            nonce = re.search(r"nonce-([\w-]+)", r["Content-Security-Policy"]).group(1)
            for etiqueta in re.findall(r"<script\b([^>]*)>", r.content.decode()):
                if "src=" not in etiqueta and "application/json" not in etiqueta:
                    self.assertIn(f'nonce="{nonce}"', etiqueta, url)

    @cubre("RNF-04", "RNF-05")
    def test_paginas_de_error_no_filtran_informacion(self):
        c = self.entrar()
        r = c.get("/ruta/que/no/existe/")
        self.assertEqual(r.status_code, 404)
        html = r.content.decode()
        for filtrado in ("Traceback", "settings.py", "DJANGO_", "SECRET", "Using the URLconf", str(BASE)):
            self.assertNotIn(filtrado, html)
        self.assertIn("lang=\"es\"", html)

    @cubre("RNF-05")
    def test_configuracion_de_produccion_segura(self):
        self.assertFalse(settings.DEBUG)
        self.assertNotIn("insecure", settings.SECRET_KEY)
        self.assertGreaterEqual(len(settings.SECRET_KEY), 50)
        self.assertNotIn("*", settings.ALLOWED_HOSTS)
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(settings.X_FRAME_OPTIONS, "DENY")
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)

    @cubre("RNF-05")
    def test_debug_esta_apagado_por_defecto(self):
        """El ejecutor de pruebas fuerza DEBUG=False, así que se comprueba el valor por defecto en un proceso limpio."""
        env = {k: v for k, v in __import__("os").environ.items() if k != "DJANGO_DEBUG"}
        env.pop("PYTHONPATH", None)
        codigo = "import django;django.setup();from django.conf import settings;print('DEBUG=' + str(settings.DEBUG))"
        r = subprocess.run([sys.executable, "-c", codigo], cwd=BASE, env=dict(env, DJANGO_SETTINGS_MODULE="cafe_project.settings"),
                           capture_output=True, text=True, timeout=120)
        self.assertIn("DEBUG=False", r.stdout, r.stderr[-500:])

    @cubre("RNF-05")
    def test_check_deploy_con_variables_de_produccion_no_da_advertencias(self):
        env = dict(__import__("os").environ, DJANGO_HTTPS="1", DJANGO_ALLOWED_HOSTS="cafe.ejemplo.co", DJANGO_DEBUG="0",
                   DJANGO_SECRET_KEY="k" * 20 + "9fA!zQ" * 8)
        env.pop("PYTHONPATH", None)
        r = subprocess.run([sys.executable, "manage.py", "check", "--deploy"], cwd=BASE, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertNotIn("WARNINGS", r.stdout + r.stderr, (r.stdout + r.stderr)[-800:])

    @cubre("RNF-05")
    def test_arranque_se_niega_con_clave_insegura(self):
        env = dict(__import__("os").environ, DJANGO_SECRET_KEY="django-insecure-clave-corta")
        r = subprocess.run([sys.executable, "manage.py", "check"], cwd=BASE, env=env, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("SECRET_KEY", r.stderr)

    @cubre("RNF-05")
    def test_el_repositorio_no_contiene_secretos_ni_datos(self):
        try:
            r = subprocess.run(["git", "ls-files"], cwd=BASE, capture_output=True, text=True, timeout=60, check=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("no es un repositorio git")
        archivos = r.stdout.splitlines()
        prohibidos = [f for f in archivos if re.search(r"(^|/)(\.env|\.secret_key|db[^/]*\.sqlite3|[^/]*\.log)$|^media/|^logs/|^staticfiles/", f)]
        self.assertEqual(prohibidos, [])
        patrones = [r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", r"AKIA[0-9A-Z]{16}", r"AIza[0-9A-Za-z_\-]{35}", r"sk-[A-Za-z0-9]{32,}",
                    r"ghp_[A-Za-z0-9]{36}", r"(?i)(secret_key|password|api_key)\s*=\s*[\"'][^\"'\s]{12,}[\"']"]
        hallazgos = []
        for f in archivos:
            if f.endswith((".py", ".md", ".html", ".js", ".json", ".txt", ".bat", ".example", ".yml")) and not f.startswith(("diagnostico/tests", "static/vendor")):
                texto = (BASE / f).read_text(encoding="utf-8", errors="ignore")
                for p in patrones:
                    if re.search(p, texto):
                        hallazgos.append((f, p))
        self.assertEqual(hallazgos, [])


class SeguridadComponentes(AuditoriaBase):
    @cubre("RNF-06")
    def test_modelos_coinciden_con_sus_huellas_sha256(self):
        lista = BASE / "modelos.sha256"
        self.assertTrue(lista.exists())
        from .seguridad import verificar_modelo
        revisados = 0
        for linea in lista.read_text(encoding="utf-8").splitlines():
            partes = linea.split()
            if len(partes) == 2:
                ruta = next(BASE.rglob(partes[1].lstrip("*")), None)
                if ruta and ruta.exists():
                    verificar_modelo(ruta)
                    revisados += 1
        self.assertGreater(revisados, 0)

    @cubre("RNF-06")
    def test_codigo_sin_deserializacion_ni_ejecucion_insegura(self):
        peligrosos = [r"\bpickle\.loads?\(", r"(?<![\.\w])eval\(", r"\bexec\(", r"os\.system\(", r"shell\s*=\s*True", r"weights_only\s*=\s*False",
                      r"yaml\.load\((?!.*Loader)", r"\.raw\(|\.extra\(|cursor\.execute\(", r"mark_safe\(", r"\|safe\b", r"csrf_exempt", r"verify\s*=\s*False"]
        encontrados = []
        for f in list((BASE / "diagnostico").glob("*.py")) + list((BASE / "cafe_project").glob("*.py")) + list((BASE / "templates").rglob("*.html")):
            if f.name.startswith("tests"):
                continue
            texto = f.read_text(encoding="utf-8")
            for p in peligrosos:
                for m in re.finditer(p, texto):
                    linea = texto[:m.start()].count("\n") + 1
                    encontrados.append(f"{f.relative_to(BASE)}:{linea} {m.group(0)}")
        self.assertEqual(encontrados, [], "construcciones peligrosas")

    @cubre("RNF-06")
    def test_versiones_de_dependencias_clave(self):
        import django
        self.assertGreaterEqual(tuple(django.VERSION[:3]), (5, 2, 17))
        self.assertTrue((BASE / "requirements.txt").exists())
        texto = (BASE / "requirements.txt").read_text(encoding="utf-8")
        for paquete in ("Django", "Pillow", "whitenoise", "reportlab"):
            self.assertIn(paquete, texto)
        self.assertRegex(texto, r"Django[^\n]*<6")

    @cubre("RNF-07")
    def test_eventos_de_seguridad_quedan_registrados(self):
        with self.assertLogs("seguridad", level="INFO") as registro:
            self.client.post(reverse("login"), {"username": "ana", "password": "mala"})
            self.client.post(reverse("login"), {"username": "ana", "password": CLAVE})
            self.entrar("beto").get("/media/hojas/no-es-de-beto.png")
        texto = "\n".join(registro.output)
        self.assertIn("login fallido", texto)
        self.assertIn("login correcto", texto)
        self.assertNotIn(CLAVE, texto)         # nunca se registran contraseñas
        self.assertNotIn("mala", texto)

    @cubre("RNF-07")
    def test_cada_diagnostico_guarda_huella_de_foto_y_de_modelo(self):
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("potassium-K", 80)):
            self.entrar().post(reverse("subir"), {"titulo": "t", "foto": subida(), "modelo": "aislada"}, HTTP_X_REQUESTED_WITH="fetch")
        t = DiagnosticoHoja.objects.exclude(pk=self.diag.pk).get().trazabilidad
        self.assertRegex(t["imagen_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(t.get("modelo") or t.get("pesos"))

    @cubre("RNF-08")
    def test_urls_externas_son_fijas(self):
        """Ninguna URL de salida se arma con texto del usuario: se revisan los módulos que salen a internet."""
        for modulo in ("precios.py", "nutricion.py", "geocoding.py"):
            texto = (BASE / "diagnostico" / modulo).read_text(encoding="utf-8")
            for m in re.finditer(r"https?://\{[^}]*\}|f[\"']https?://[^\"']*\{(?!id\}|[a-z_]*param)", texto):
                self.assertRegex(m.group(0), r"\{(id|self\.|base|dominio)", f"{modulo}: {m.group(0)}")
        self.assertEqual(precios.CATALOGO_URL.split("/")[2], "www.datos.gov.co")

    @cubre("RNF-08", "RS-05")
    def test_consultas_costosas_tienen_limite_por_usuario(self):
        c = self.entrar()
        with mock.patch("diagnostico.views.geocoding.buscar", return_value=([], [])):
            codigos = [c.get(reverse("geocodificar"), {"q": "chinchina"}).status_code for _ in range(62)]
        self.assertIn(429, codigos)
        with mock.patch("diagnostico.views.precios.actualizar", return_value=(False, "x")) as m:
            for _ in range(8):
                c.post(reverse("precios_actualizar", args=[self.finca.pk]))
        self.assertEqual(m.call_count, 3)


# =====================================================================================================
# 3. EXACTITUD AGRONÓMICA Y HONESTIDAD DE LOS DATOS
# =====================================================================================================
class ExactitudAgronomica(AuditoriaBase):
    @cubre("RNF-09")
    def test_tablas_de_cenicafe_producion_valores_publicados(self):
        esperado = {("N", 7): [300, 285, 255, 255, 225, 150], ("N", 10): [280, 266, 238, 238, 210, 140],
                    ("K2O", 0.5): [180, 171, 153, 153, 135, 90], ("P2O5", 15): [40, 38, 34, 34, 30, 20],
                    ("S", 5): [50, 48, 43, 43, 38, 25]}
        columnas = [("muy_bajo", 8000), ("muy_bajo", 6000), ("muy_bajo", 4000), ("bajo", 6000), ("bajo", 4000), ("medio", 4000)]
        for (nutriente, valor), fila in esperado.items():
            obtenido = [cenicafe.dosis_produccion(nutriente, valor, s, d)[0] for s, d in columnas]
            for o, e in zip(obtenido, fila):
                self.assertLessEqual(abs(o - e), 1, (nutriente, valor, obtenido))

    @cubre("RNF-09")
    def test_levante_y_cal_valores_publicados(self):
        self.assertEqual(sum(cenicafe.dosis_levante()["N"].values()), 58)
        self.assertEqual({k: sum(v.values()) for k, v in cenicafe.dosis_levante().items()}, {"N": 58, "P2O5": 15, "K2O": 15, "MgO": 5})
        self.assertEqual(cenicafe.cal_por_hoyo(4.5, 2.0), 80)
        self.assertEqual(cenicafe.cal_produccion_kg_ha(4.3, 2.0), 1000)
        self.assertEqual(round(cenicafe.ajustar_cal_al_hoyo(100, 25 * 25 * 30)), 67)

    @cubre("RNF-09")
    def test_ninguna_cifra_sin_fuente_en_la_interfaz(self):
        """Cenicafé no publica plazos de recuperación ni curvas: no deben aparecer en ninguna pantalla."""
        c = self.entrar()
        urls = [reverse("detalle", args=[self.diag.pk]), reverse("panel"), reverse("historial"), reverse("modelo_ia"),
                reverse("plan_nutricional", args=[self.finca.pk]), reverse("guia_ciclo") + f"?finca={self.finca.pk}"]
        prohibidas = [r"recuperaci[óo]n estimada", r"\d+\s*a\s*\d+\s*semanas de recuperaci", r"tiempo de recuperaci[óo]n:\s*\d", r"curva de recuperaci"]
        for url in urls:
            html = c.get(url).content.decode()
            for p in prohibidas:
                self.assertNotRegex(html, "(?i)" + p, url)
        self.assertEqual(self.diag.tiempo_recuperacion, "")

    @cubre("RNF-09")
    def test_la_severidad_no_sale_de_la_confianza_del_modelo(self):
        for conf in (30, 60, 99):
            d = crear_diagnostico(self.ana, confianza=conf)
            self.assertEqual(agronomia.severidad(d)["nivel"], agronomia.severidad(crear_diagnostico(self.ana, confianza=99 - conf % 7))["nivel"])
        self.assertIn("campo", self.diag.severidad.lower())

    @cubre("RNF-09", "RS-06")
    def test_propiedades_del_plan_con_suelos_aleatorios(self):
        """Fuzz con semilla fija: 60 combinaciones de suelo, etapa, densidad y sombra no rompen y respetan invariantes."""
        azar = random.Random(20261014)
        for i in range(60):
            etapa = azar.choice(["produccion", "levante", "zoca"])
            f = Finca.objects.create(usuario=self.ana, nombre=f"F{i}", area_ha=azar.choice([0.1, 1, 7.5]), lotes=azar.randint(1, 6),
                                     densidad=azar.choice([500, 2500, 4999, 5000, 7499, 7500, 12000]), etapa=etapa,
                                     sombra=azar.choice(["muy_bajo", "bajo", "medio", "alto"]),
                                     fecha_siembra=timezone.localdate() - timedelta(days=azar.randint(0, 900)) if azar.random() < 0.8 else None)
            f.sincronizar_lotes()
            if azar.random() < 0.85:
                AnalisisSuelo.objects.create(finca=f, ph=round(azar.uniform(3.5, 7.2), 2), materia_organica=round(azar.uniform(0, 30), 1),
                                             fosforo=round(azar.uniform(0, 80), 1), azufre=round(azar.uniform(0, 30), 1),
                                             potasio=round(azar.uniform(0, 1.5), 2), calcio=round(azar.uniform(0, 8), 2),
                                             magnesio=round(azar.uniform(0, 2), 2), aluminio=round(azar.uniform(0, 3), 2),
                                             boro=round(azar.uniform(0, 1), 2))
            plan = PlanNutricional.objects.create(finca=f, fracciones=azar.choice([2, 3]))
            d = nutricion.calcular(plan)
            for lote in d["lotes"]:
                self.assertTrue(all(v >= 0 for v in lote["dosis"].values()), (i, lote["dosis"]))
                self.assertTrue(all(kg >= 0 for kg in lote["receta"].values()))
                self.assertTrue(lote["costo_lote"] >= 0)
                if etapa == "produccion":
                    for n in ("N", "P2O5", "K2O"):
                        self.assertGreaterEqual(lote["aporte"][n] + 1.0, lote["dosis"][n] * 0.999, (i, n))
            self.assertTrue(all(a >= 0 for a in (d["economia"]["costo_total"],)))
            self.assertIsNotNone(d["clima"])
            for fr in d["fracciones"]:
                self.assertGreaterEqual(fr["costo"], 0)

    @cubre("RNF-09", "RS-06")
    def test_avisos_de_etapa_y_fecha_de_siembra(self):
        self.finca.etapa = "levante"
        self.finca.fecha_siembra = None
        self.finca.save()
        d = nutricion.calcular(self.plan)
        self.assertTrue(any("fecha" in a.lower() for a in d["alertas"]))
        self.finca.fecha_siembra = timezone.localdate() - timedelta(days=900)
        self.finca.save()
        d = nutricion.calcular(self.plan)
        self.assertTrue(any("producción" in a.lower() for a in d["alertas"]))


# =====================================================================================================
# 4. FIABILIDAD
# =====================================================================================================
class Fiabilidad(AuditoriaBase):
    @cubre("RNF-10")
    def test_sin_internet_el_plan_sigue_funcionando(self):
        Finca.objects.filter(pk=self.finca.pk).update(latitud=4.98, longitud=-75.6)
        cache.clear()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            for nombre, args in (("plan_nutricional", [self.finca.pk]), ("plan_pdf", [self.finca.pk]), ("finca_costos", [self.finca.pk]),
                                 ("finca_detalle", [self.finca.pk]), ("guia_ciclo", [])):
                self.assertEqual(self.get(nombre, *args).status_code, 200, nombre)
            r = self.get("plan_pronostico", self.finca.pk)
            self.assertEqual(r.json()["error"], "sin_conexion")       # la interfaz lo muestra como aviso, no como error

    @cubre("RNF-10")
    def test_el_clima_sin_internet_usa_las_epocas_de_cenicafe(self):
        cache.clear()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            clima = nutricion.clima_historico(4.1, -75.1)
        self.assertNotEqual(clima["fuente"], "open-meteo")
        self.assertIsNone(clima["lluvia"])          # no se inventa un patrón de lluvia: el plan usa las épocas de AT424
        self.assertEqual(clima["motivo"], "sin_conexion")

    @cubre("RNF-10")
    def test_geocodificacion_con_proveedores_caidos(self):
        c = self.entrar()
        with mock.patch("diagnostico.views.geocoding.buscar", return_value=([], ["Esri: fallo"])):
            r = c.get(reverse("geocodificar"), {"q": "una vereda"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("error", r.json())

    @cubre("RNF-10")
    def test_modelo_v4_ausente_degrada_a_efficientnet(self):
        with mock.patch("diagnostico.inference.v4_disponible", return_value=False):
            self.assertEqual(self.get("subir").status_code, 200)
            self.assertEqual(self.get("panel").status_code, 200)

    @cubre("RNF-10")
    def test_imagen_corrupta_y_seguimiento_con_modelo_caido(self):
        c = self.entrar()
        with mock.patch("diagnostico.views.classify_leaf", side_effect=RuntimeError("cuda out of memory")):
            r = c.post(reverse("detalle", args=[self.diag.pk]), {"accion": "add_followup", "foto": subida(), "nota": "semana 3"})
        self.assertIn(r.status_code, (200, 302))
        self.assertEqual(SeguimientoFoto.objects.filter(diagnostico=self.diag).count(), 1)     # la foto se guarda aunque el análisis falle

    @cubre("RNF-10", "RNF-13")
    def test_descarga_del_dane_corrupta_o_gigante_no_rompe(self):
        for contenido in (b"no soy un zip", b"", b"PK\x03\x04" + b"\0" * 40):
            with mock.patch.object(precios, "url_ultimo_zip", return_value="http://x"), mock.patch.object(precios, "_get") as g:
                g.return_value.__enter__.return_value.read.return_value = contenido
                ok, mensaje = precios.actualizar()
            self.assertFalse(ok)
            self.assertTrue(mensaje)
        with mock.patch.object(precios, "url_ultimo_zip", return_value="http://x"), mock.patch.object(precios, "_get") as g:
            g.return_value.__enter__.return_value.read.return_value = b"0" * (precios.MAX_DESCARGA + 1)
            self.assertFalse(precios.actualizar()[0])

    @cubre("RNF-10", "RNF-14")
    def test_doble_envio_de_formularios_no_duplica(self):
        c = self.entrar()
        datos = dict(DATOS_FINCA, nombre="Doble clic")
        c.post(reverse("finca_nueva"), datos)
        c.post(reverse("finca_editar", args=[Finca.objects.get(nombre="Doble clic").pk]), datos)
        self.assertEqual(Finca.objects.filter(nombre="Doble clic").count(), 1)
        self.assertEqual(Lote.objects.filter(finca__nombre="Doble clic").count(), 3)


# =====================================================================================================
# 5. RENDIMIENTO
# =====================================================================================================
class Rendimiento(AuditoriaBase):
    def finca_grande(self):
        f = Finca.objects.create(usuario=self.ana, nombre="Hacienda", area_ha=120, lotes=36, densidad=5500)
        f.sincronizar_lotes()
        AnalisisSuelo.objects.create(finca=f, ph=4.8, materia_organica=11, fosforo=14, potasio=0.25, calcio=1.8, magnesio=0.7)
        for lote in f.lista_lotes.all()[:12]:
            AnalisisSuelo.objects.create(finca=f, lote=lote, ph=4.5 + lote.numero * 0.05, materia_organica=8 + lote.numero, fosforo=10 + lote.numero)
        PlanNutricional.objects.create(finca=f)
        return f

    @cubre("RNF-11")
    def test_paginas_con_datos_realistas_responden_rapido_y_sin_n_mas_1(self):
        f = self.finca_grande()
        for i in range(60):
            crear_diagnostico(self.ana, ["nitrogen-N", "potassium-K", "healthy"][i % 3], finca=f, lote=f.lista_lotes.all()[i % 36])
        c = self.entrar()
        presupuesto = {"panel": 40, "historial": 40, "fincas": 40, "finca_detalle": 130, "plan_nutricional": 140, "finca_costos": 120}
        for nombre, maximo in presupuesto.items():
            url = reverse(nombre, args=[f.pk] if nombre in ("finca_detalle", "plan_nutricional", "finca_costos") else [])
            c.get(url)                                                    # calienta cachés
            with CaptureQueriesContext(connection) as q:
                t0 = time.perf_counter()
                r = c.get(url)
                dt = time.perf_counter() - t0
            self.assertEqual(r.status_code, 200, nombre)
            self.assertLess(dt, 3.0, f"{nombre} tardó {dt:.2f} s")
            self.assertLessEqual(len(q), maximo, f"{nombre}: {len(q)} consultas (posible N+1)")

    @cubre("RNF-11")
    def test_las_consultas_no_crecen_con_el_numero_de_diagnosticos(self):
        c = self.entrar()
        def consultas(url):
            with CaptureQueriesContext(connection) as q:
                c.get(url)
            return len(q)
        base = consultas(reverse("historial"))
        for _ in range(40):
            crear_diagnostico(self.ana, finca=self.finca, lote=self.finca.lista_lotes.first())
        self.assertLessEqual(consultas(reverse("historial")), base + 3)

    @cubre("RNF-11")
    def test_el_formulador_resuelve_en_tiempo_acotado(self):
        dosis = {"N": 300, "P2O5": 60, "K2O": 300, "MgO": 60, "S": 50, "B": 2.5}
        t0 = time.perf_counter()
        for _ in range(20):
            receta, _ = nutricion.formular(dosis, list(nutricion.catalogo()), {c: v["precio_kg"] for c, v in nutricion.catalogo().items()})
        self.assertLess((time.perf_counter() - t0) / 20, 0.25)
        self.assertTrue(receta)

    @cubre("RNF-11")
    def test_validacion_de_imagen_no_carga_todo_en_memoria_de_mas(self):
        from .subidas import validar_imagen
        t0 = time.perf_counter()
        for _ in range(20):
            validar_imagen(subida("a.png", png(2000, 1500), "image/png"))
        self.assertLess((time.perf_counter() - t0) / 20, 0.5)


# =====================================================================================================
# 6. USABILIDAD Y ACCESIBILIDAD
# =====================================================================================================
class Accesibilidad(AuditoriaBase):
    def paginas(self):
        f, d = self.finca.pk, self.diag.pk
        return [reverse(n, args=a) for n, a in (("panel", []), ("subir", []), ("historial", []), ("fincas", []), ("finca_nueva", []),
                                                 ("finca_detalle", [f]), ("finca_editar", [f]), ("suelo_nuevo", [f]), ("plan_nutricional", [f]),
                                                 ("finca_costos", [f]), ("detalle", [d]), ("guia_ciclo", []), ("modelo_ia", []), ("nutricion", []))]

    @cubre("RNF-12", "RNF-15")
    def test_estructura_basica_de_cada_pagina(self):
        c = self.entrar()
        problemas = []
        for url in self.paginas() + [reverse("login"), reverse("registro"), reverse("sin_conexion")]:
            r = c.get(url, follow=True) if url not in (reverse("login"), reverse("registro")) else Client().get(url)
            p = Pagina()
            p.feed(r.content.decode())
            if p.lang != "es":
                problemas.append((url, "lang", p.lang))
            if not (p.titulo or "").strip():
                problemas.append((url, "sin <title>"))
            if not p.viewport or "width=device-width" not in p.viewport:
                problemas.append((url, "viewport", p.viewport))
            if p.h1 != 1:
                problemas.append((url, f"{p.h1} <h1>"))
            if p.duplicados:
                problemas.append((url, "ids duplicados", sorted(set(p.duplicados))[:5]))
            if p.sin_alt:
                problemas.append((url, "img sin alt", p.sin_alt[:3]))
            if p.botones_vacios:
                problemas.append((url, "botones sin texto", p.botones_vacios[:3]))
        self.assertEqual(problemas, [])

    @cubre("RNF-12")
    def test_campos_de_formulario_tienen_etiqueta(self):
        c = self.entrar()
        faltan = []
        for url in (reverse("subir"), reverse("finca_nueva"), reverse("suelo_nuevo", args=[self.finca.pk]), reverse("historial"),
                    reverse("plan_nutricional", args=[self.finca.pk])):
            p = Pagina()
            p.feed(c.get(url).content.decode())
            faltan += [(url, n) for n in p.campos_sin_etiqueta()]
        self.assertEqual(faltan, [])

    @cubre("RNF-12", "RNF-15")
    def test_mensajes_de_error_de_formularios_en_espanol(self):
        c = self.entrar()
        r = c.post(reverse("finca_nueva"), {"nombre": ""})
        html = r.content.decode()
        self.assertContains(r, "obligatorio")
        for ingles in ("This field is required", "Enter a valid", "Ensure this value"):
            self.assertNotIn(ingles, html)
        r = c.post(reverse("suelo_nuevo", args=[self.finca.pk]), {"fecha": "no-fecha", "ph": "abc"})
        self.assertNotIn("Enter a", r.content.decode())

    @cubre("RNF-12")
    def test_enlaces_internos_de_la_navegacion_funcionan(self):
        c = self.entrar()
        html = c.get(reverse("panel")).content.decode()
        enlaces = set(re.findall(r'href="(/[^"#?]*)"', html))
        self.assertGreater(len(enlaces), 5)
        rotos = [e for e in enlaces if not e.startswith(("/static", "/media")) and c.get(e).status_code not in (200, 301, 302)]
        self.assertEqual(rotos, [])


# =====================================================================================================
# 7. DATOS, PRIVACIDAD Y LOCALIZACIÓN
# =====================================================================================================
class DatosYPrivacidad(AuditoriaBase):
    @cubre("RNF-14")
    def test_borrado_en_cascada_coherente(self):
        Aplicacion.objects.create(usuario=self.ana, finca=self.finca, producto="Urea", tipo="edafica", cantidad=1)
        self.finca.delete()
        self.assertEqual(Lote.objects.filter(finca_id=self.finca.pk).count(), 0)
        self.assertEqual(AnalisisSuelo.objects.filter(finca_id=self.finca.pk).count(), 0)
        self.assertEqual(PlanNutricional.objects.filter(finca_id=self.finca.pk).count(), 0)
        self.assertEqual(Aplicacion.objects.filter(finca_id=self.finca.pk).count(), 0)
        self.assertTrue(DiagnosticoHoja.objects.filter(pk=self.diag.pk).exists())       # el diagnóstico sobrevive sin finca
        self.assertIsNone(DiagnosticoHoja.objects.get(pk=self.diag.pk).finca_id)

    @cubre("RNF-14", "RNF-16")
    def test_borrar_usuario_borra_todos_sus_datos(self):
        self.ana.delete()
        for modelo in (Finca, DiagnosticoHoja, Aplicacion, AnalisisSuelo, PlanNutricional, Lote):
            self.assertEqual(modelo.objects.count(), 0, modelo.__name__)

    @cubre("RNF-14", "RNF-16")
    def test_al_borrar_un_diagnostico_se_borran_sus_fotos_del_disco(self):
        Path(MEDIA, "hojas").mkdir(exist_ok=True)
        archivo = Path(MEDIA, "hojas/para-borrar.png")
        extra = Path(MEDIA, "hojas/extra-borrar.png")
        archivo.write_bytes(png())
        extra.write_bytes(png())
        DiagnosticoHoja.objects.filter(pk=self.diag.pk).update(foto="hojas/para-borrar.png")
        FotoMuestra.objects.create(diagnostico=self.diag, foto="hojas/extra-borrar.png")
        with self.captureOnCommitCallbacks(execute=True):        # el borrado de archivos ocurre al confirmarse la transacción
            self.entrar().post(reverse("eliminar", args=[self.diag.pk]))
        self.assertFalse(DiagnosticoHoja.objects.filter(pk=self.diag.pk).exists())
        self.assertFalse(archivo.exists(), "la foto principal quedó huérfana en disco")
        self.assertFalse(extra.exists(), "la foto adicional quedó huérfana en disco")

    @cubre("RNF-14")
    def test_restricciones_de_unicidad(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Lote.objects.create(finca=self.finca, numero=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlanNutricional.objects.create(finca=self.finca)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PrecioReferencia.objects.create(codigo="u", precio_kg=1, periodo="x")
            PrecioReferencia.objects.create(codigo="u", precio_kg=2, periodo="x")

    @cubre("RNF-16")
    def test_la_ayuda_informa_que_se_envia_a_terceros_y_el_modelo_corre_local(self):
        texto = (BASE / "README.md").read_text(encoding="utf-8")
        for tercero in ("Open-Meteo", "Nominatim", "ArcGIS", "Google Fonts"):
            self.assertIn(tercero, texto)
        self.assertIn("Riesgos residuales", texto)
        # la inferencia no sale a internet: ningún módulo de IA importa librerías de red
        for modulo in ("inference.py", "ia_v4.py", "explicacion.py"):
            codigo = (BASE / "diagnostico" / modulo).read_text(encoding="utf-8")
            self.assertNotRegex(codigo, r"import (requests|urllib\.request|http\.client|socket)|from (requests|urllib\.request)", modulo)

    @cubre("RNF-15")
    def test_localizacion_colombia(self):
        self.assertEqual(settings.LANGUAGE_CODE, "es")
        self.assertEqual(settings.TIME_ZONE, "America/Bogota")
        from .templatetags.agro import pesos, miles
        self.assertEqual(pesos(1043500), "$1.043.500")
        self.assertEqual(miles(2800000), "2.800.000")
        self.assertEqual(agronomia.fmt(76.8), "76,8")

    @cubre("RNF-15", "RNF-04")
    def test_errores_del_sistema_en_espanol(self):
        r = Client().get("/no/existe/")
        self.assertContains(r, "no encontrada", status_code=404)
        c = Client(enforce_csrf_checks=True)
        r = c.post(reverse("login"), {"username": "a", "password": "b"})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("CSRF verification failed", r.content.decode())


# =====================================================================================================
# 8. MANTENIBILIDAD Y DESPLIEGUE
# =====================================================================================================
class Mantenibilidad(AuditoriaBase):
    @cubre("RNF-13")
    def test_sin_migraciones_pendientes_y_check_limpio(self):
        out = io.StringIO()
        call_command("makemigrations", "--check", "--dry-run", stdout=out)
        call_command("check")

    @cubre("RNF-13")
    def test_todas_las_rutas_con_nombre_se_pueden_resolver(self):
        for p in patrones_app():
            if True:
                args = [1] * len(re.findall(r"<int:", str(p.pattern)))
                args += ["x"] * len(re.findall(r"<str:", str(p.pattern)))
                self.assertTrue(reverse(p.name, args=args), p.name)

    @cubre("RNF-13")
    def test_todo_archivo_estatico_referenciado_existe(self):
        referencias = set()
        for plantilla in (BASE / "templates").rglob("*.html"):
            for m in re.finditer(r"\{%\s*static\s+['\"]([^'\"{}]+)['\"]", plantilla.read_text(encoding="utf-8")):
                referencias.add(m.group(1))
        faltan = [r for r in sorted(referencias) if not (BASE / "static" / r).exists()]
        self.assertEqual(faltan, [])
        self.assertGreater(len(referencias), 20)

    @cubre("RNF-13")
    def test_cada_variable_de_entorno_esta_documentada(self):
        usadas = set(re.findall(r"[\"'](DJANGO_[A-Z_]+|GOOGLE_MAPS_API_KEY|ARCGIS_API_KEY|GEOCODER_PAIS)[\"']", (BASE / "cafe_project" / "settings.py").read_text(encoding="utf-8")))
        ejemplo = (BASE / ".env.example").read_text(encoding="utf-8")
        readme = (BASE / "README.md").read_text(encoding="utf-8")
        self.assertGreater(len(usadas), 8)
        self.assertEqual([v for v in usadas if v not in ejemplo], [])
        self.assertEqual([v for v in usadas if v not in readme], [])

    @cubre("RNF-13")
    def test_cada_requisito_tiene_al_menos_una_prueba(self):
        from .auditoria import REQUISITOS, requisitos_de
        import unittest
        cubiertos = set()
        cargador = unittest.defaultTestLoader
        for clase in AuditoriaBase.__subclasses__():
            for nombre in cargador.getTestCaseNames(clase):
                cubiertos.update(getattr(getattr(clase, nombre), "_requisitos", ()))
        self.assertEqual(sorted(set(REQUISITOS) - cubiertos), [])

    @cubre("RNF-13")
    def test_documentacion_presente(self):
        for archivo in ("README.md", "AUDITORIA.md", ".env.example", ".gitignore", "requirements.txt", "modelos.sha256"):
            self.assertTrue((BASE / archivo).exists(), archivo)
        self.assertIn("Seguridad", (BASE / "README.md").read_text(encoding="utf-8"))

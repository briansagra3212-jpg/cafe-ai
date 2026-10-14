"""Pruebas de las mejoras: calidad de la foto, muestra de varias hojas, Grad-CAM, modo demostración, evidencia en PDF,
historial con filtros, bitácora de costos, inicio en el celular y estados vacíos."""
import io
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

import numpy as np
from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageEnhance, ImageFilter

from . import calidad, explicacion, inference
from .models import Aplicacion, DiagnosticoHoja, Finca, FotoMuestra, PlanNutricional

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-mejoras-")
DEMO = Path(settings.BASE_DIR) / "diagnostico" / "data" / "demo"


def jpeg(color=(40, 140, 60), tamano=(320, 240)):
    b = io.BytesIO()
    Image.new("RGB", tamano, color).save(b, "JPEG")
    return b.getvalue()


def resultado(clave, prob, ms=100):
    """Salida con la forma de classify_leaf (modelo de respaldo), sin cargar pesos."""
    resto = (100 - prob) / 8
    probs = {c: (prob if c == clave else resto) for c in inference.LABELS}
    segunda = next(c for c in inference.LABELS if c != clave)
    return {"deficiencia": inference.DISPLAY_LABELS[clave], "plan_accion": inference.PLANS[clave], "causa_probable": inference.CAUSES[clave],
            "tiempo_recuperacion": "", "cronograma": inference.build_timeline(clave), "confianza": prob,
            "segunda_opcion": inference.DISPLAY_LABELS[segunda], "severidad": "Sin evaluar en campo", "nivel_riesgo": "",
            "probabilidades": probs, "analisis_imagen": {"calidad": {"adecuada": True, "avisos": [], "nitidez": 50, "brillo": 150, "reflejos": 0}},
            "tiempo_inferencia_ms": ms}


def crear_diagnostico(usuario, clave="nitrogen-N", **extra):
    datos = dict(usuario=usuario, titulo="Lote 1", foto=SimpleUploadedFile("h.jpg", jpeg(), content_type="image/jpeg"),
                 deficiencia=inference.DISPLAY_LABELS[clave], plan_accion="-", confianza=90, modelo="aislada")
    datos.update(extra)
    return DiagnosticoHoja.objects.create(**datos)


class CalidadFotoTest(SimpleTestCase):
    def test_umbrales_separan_fotos_nitidas_de_borrosas_y_oscuras(self):
        for f in sorted(DEMO.glob("*.jpg")):
            im = Image.open(f).convert("RGB")
            self.assertTrue(calidad.evaluar(im)["adecuada"], f.name)
            borrosa = calidad.evaluar(im.filter(ImageFilter.GaussianBlur(radius=max(im.size) / 250)))
            self.assertIn("borrosa", [a["clave"] for a in borrosa["avisos"]], f.name)
        oscura = calidad.evaluar(ImageEnhance.Brightness(Image.open(DEMO / "magnesium-Mg.jpg").convert("RGB")).enhance(0.25))
        self.assertIn("oscura", [a["clave"] for a in oscura["avisos"]])

    def test_analisis_de_imagen_incluye_calidad(self):
        self.assertIn("calidad", inference.analyze_image(Image.open(DEMO / "potassium-K.jpg")))


class CombinarHojasTest(SimpleTestCase):
    def test_media_geometrica_de_varias_hojas(self):
        r = inference.combinar([resultado("potassium-K", 60), resultado("nitrogen-N", 55), resultado("potassium-K", 70)], "aislada")
        self.assertEqual(r["deficiencia"], inference.DISPLAY_LABELS["potassium-K"])
        self.assertAlmostEqual(sum(r["probabilidades"].values()), 100, delta=0.05)
        self.assertEqual(r["detalle_ia"]["muestra"]["n"], 3)
        self.assertEqual(r["detalle_ia"]["muestra"]["coinciden"], 2)
        self.assertEqual(r["tiempo_inferencia_ms"], 300)

    def test_una_sola_hoja_no_cambia(self):
        uno = resultado("boron-B", 80)
        self.assertIs(inference.combinar([uno], "aislada"), uno)


class GradCamTest(SimpleTestCase):
    def test_efficientnet_da_un_mapa_normalizado(self):
        im = Image.open(DEMO / "magnesium-Mg.jpg").convert("RGB")
        im.thumbnail((512, 512))
        base, cam = explicacion.mapa_efficientnet(im, "aislada", inference.LABELS.index("magnesium-Mg"))
        self.assertEqual(cam.shape, (7, 7))
        self.assertAlmostEqual(float(cam.max()), 1.0, places=5)
        self.assertGreaterEqual(float(cam.min()), 0.0)
        self.assertTrue(explicacion.superponer(base, cam).startswith(b"\xff\xd8"))

    def test_clasificador_yolo_con_capas_fusionadas(self):
        """Mismo camino que IA v4, con la arquitectura YOLO11m-cls y pesos aleatorios (sin cargar los pesos reales)."""
        from ultralytics import YOLO
        y = YOLO("yolo11m-cls.yaml")
        recorte = np.asarray(Image.open(DEMO / "iron-Fe.jpg").convert("RGB").resize((224, 224)))
        y.predict(recorte[..., ::-1].copy(), imgsz=224, verbose=False, device="cpu")  # fusiona capas en inference_mode
        cam = explicacion.mapa_yolo_cls([y.model], recorte, 3)
        self.assertEqual(cam.ndim, 2)
        self.assertLessEqual(float(cam.max()), 1.0)


@override_settings(MEDIA_ROOT=MEDIA)
class MuestraVariasHojasTest(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("varias", password=CLAVE)
        self.client.force_login(self.u)

    def test_subida_con_hojas_adicionales_combina_y_guarda(self):
        salidas = iter([resultado("potassium-K", 60), resultado("potassium-K", 70), resultado("nitrogen-N", 55)])
        with mock.patch("diagnostico.views.classify_leaf", side_effect=lambda *a, **k: next(salidas)):
            r = self.client.post(reverse("subir"), {
                "titulo": "Lote 3", "modelo": "aislada", "foto": SimpleUploadedFile("a.jpg", jpeg(), content_type="image/jpeg"),
                "fotos_extra": [SimpleUploadedFile("b.jpg", jpeg((50, 150, 60)), content_type="image/jpeg"),
                                SimpleUploadedFile("c.jpg", jpeg((60, 160, 70)), content_type="image/jpeg")]})
        self.assertEqual(r.status_code, 302)
        d = DiagnosticoHoja.objects.get(usuario=self.u)
        self.assertEqual(d.deficiencia, inference.DISPLAY_LABELS["potassium-K"])
        self.assertEqual(d.detalle_ia["muestra"]["n"], 3)
        self.assertEqual(d.muestras.count(), 2)
        self.assertEqual(len(d.trazabilidad["muestras"]), 2)
        foto = d.muestras.first().foto.url
        self.assertEqual(self.client.get(foto).status_code, 200)
        detalle = self.client.get(reverse("detalle", args=[d.pk]))
        self.assertContains(detalle, "Diagnóstico combinado de 3 hojas")
        otro = User.objects.create_user("ajeno", password=CLAVE)
        self.client.force_login(otro)
        self.assertEqual(self.client.get(foto).status_code, 404)

    def test_hoja_adicional_sin_hoja_se_explica(self):
        def clasificar(archivo, modelo):
            if archivo.name.startswith("b"):
                raise inference.SinHojaError("sin hoja")
            return resultado("boron-B", 80)
        with mock.patch("diagnostico.views.classify_leaf", side_effect=clasificar):
            r = self.client.post(reverse("subir"), {
                "titulo": "x", "modelo": "aislada", "foto": SimpleUploadedFile("a.jpg", jpeg(), content_type="image/jpeg"),
                "fotos_extra": [SimpleUploadedFile("b.jpg", jpeg(), content_type="image/jpeg")]}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(r.json()["sin_hoja"])
        self.assertIn("adicional n.º 2", r.json()["mensaje"])
        self.assertFalse(DiagnosticoHoja.objects.exists())


@override_settings(MEDIA_ROOT=MEDIA)
class MapaCalorTest(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("mapa", password=CLAVE)
        self.client.force_login(self.u)
        self.d = crear_diagnostico(self.u)

    def test_se_genera_una_vez_y_se_reutiliza(self):
        with mock.patch("diagnostico.explicacion.generar", return_value=(b"\xff\xd8base", b"\xff\xd8mapa")) as gen:
            r = self.client.get(reverse("mapa_calor", args=[self.d.pk]))
            self.assertEqual(r["Content-Type"], "image/jpeg")
            self.assertEqual(b"".join(r.streaming_content), b"\xff\xd8mapa")
            r.close()
            base = self.client.get(reverse("mapa_calor", args=[self.d.pk]) + "?capa=base")
            self.assertEqual(b"".join(base.streaming_content), b"\xff\xd8base")
            base.close()
            self.assertEqual(gen.call_count, 1)
        self.client.force_login(User.objects.create_user("otro", password=CLAVE))
        self.assertEqual(self.client.get(reverse("mapa_calor", args=[self.d.pk])).status_code, 404)

    def test_mapa_real_con_efficientnet(self):
        with open(DEMO / "potassium-K.jpg", "rb") as f:
            self.d.foto = SimpleUploadedFile("k.jpg", f.read(), content_type="image/jpeg")
        self.d.deficiencia = inference.DISPLAY_LABELS["potassium-K"]
        self.d.save()
        r = self.client.get(reverse("mapa_calor", args=[self.d.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"\xff\xd8"))
        r.close()


@override_settings(MEDIA_ROOT=MEDIA)
class DemostracionTest(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("jurado", password=CLAVE)
        self.client.force_login(self.u)

    def test_acceso_discreto_desde_la_pagina_del_modelo(self):
        r = self.client.get(reverse("modelo_ia"))
        self.assertContains(r, f'data-acceso-oculto="{reverse("modelo_demo")}"')
        self.assertNotContains(r, ">Modo demostración<")
        self.assertEqual(self.client.get(reverse("modelo_demo")).status_code, 200)
        self.assertEqual(self.client.get(reverse("modelo_demo_foto", args=["boron-B.jpg"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("modelo_demo_foto", args=["..%2Fdemo.json"])).status_code, 404)

    def test_analisis_en_vivo_queda_marcado_y_fuera_del_panel(self):
        with mock.patch("diagnostico.views.classify_leaf", return_value=resultado("boron-B", 88)):
            r = self.client.post(reverse("modelo_demo"), {"accion": "analizar", "archivo": "boron-B.jpg"})
        d = DiagnosticoHoja.objects.get(usuario=self.u)
        self.assertRedirects(r, reverse("detalle", args=[d.pk]), fetch_redirect_response=False)
        self.assertTrue(d.demostracion)
        self.assertEqual(d.trazabilidad["demo"]["clase_real"], "boron-B")
        self.assertEqual(len(d.trazabilidad["imagen_sha256"]), 64)
        self.assertEqual(self.client.get(reverse("panel")).context["total"], 0)
        self.assertEqual(len(self.client.get(reverse("historial")).context["diagnosticos"]), 0)
        self.assertEqual(len(self.client.get(reverse("historial") + "?demo=1").context["diagnosticos"]), 1)
        pagina = self.client.get(reverse("modelo_demo"))
        self.assertEqual(pagina.context["aciertos"], 1)
        self.client.post(reverse("modelo_demo"), {"accion": "borrar"})
        self.assertFalse(DiagnosticoHoja.objects.exists())


class EvidenciaPdfTest(TestCase):
    def test_descarga_el_pdf_de_evidencia(self):
        self.client.force_login(User.objects.create_user("pdf", password=CLAVE))
        r = self.client.get(reverse("modelo_ia_pdf"))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_comparacion_de_versiones_con_cifras_reales(self):
        self.client.force_login(User.objects.create_user("cmp", password=CLAVE))
        e = self.client.get(reverse("modelo_ia")).context["e"]
        nombres = [m["nombre"] for m in e["comparacion"]]
        self.assertEqual(len(nombres), 3)
        self.assertEqual([m["valida"] for m in e["comparacion"]], [False, False, True])


@override_settings(MEDIA_ROOT=MEDIA)
class HistorialFiltrosTest(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("hist", password=CLAVE)
        self.client.force_login(self.u)
        self.finca = Finca.objects.create(usuario=self.u, nombre="La Esperanza")
        self.finca.sincronizar_lotes()
        lote = self.finca.lista_lotes.first()
        self.a = crear_diagnostico(self.u, "nitrogen-N", finca=self.finca, lote=lote)
        self.b = crear_diagnostico(self.u, "healthy")
        DiagnosticoHoja.objects.filter(pk=self.b.pk).update(creado_en=timezone.now() - timedelta(days=70))

    def test_filtros_por_finca_resultado_y_fecha(self):
        url = reverse("historial")
        ids = lambda q: {d.pk for d in self.client.get(url + q).context["diagnosticos"]}
        self.assertEqual(ids(""), {self.a.pk, self.b.pk})
        self.assertEqual(ids(f"?finca={self.finca.pk}"), {self.a.pk})
        self.assertEqual(ids("?finca=sin"), {self.b.pk})
        self.assertEqual(ids("?deficiencia=healthy"), {self.b.pk})
        hace_un_mes = (timezone.localdate() - timedelta(days=30)).isoformat()
        self.assertEqual(ids(f"?desde={hace_un_mes}"), {self.a.pk})

    def test_evolucion_mensual(self):
        evolucion = self.client.get(reverse("historial")).context["evolucion"]
        self.assertGreaterEqual(len(evolucion["etiquetas"]), 2)
        self.assertEqual(sum(evolucion["sanas"]), 1)
        self.assertEqual(sum(evolucion["deficiencias"]), 1)


class CostosTest(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("costos", password=CLAVE)
        self.client.force_login(self.u)
        self.finca = Finca.objects.create(usuario=self.u, nombre="El Mirador", area_ha=2)
        self.finca.sincronizar_lotes()

    def test_sin_plan_muestra_estado_vacio(self):
        r = self.client.get(reverse("finca_costos", args=[self.finca.pk]))
        self.assertContains(r, "aún no tiene plan nutricional")

    def test_estimado_frente_a_pagado(self):
        plan = PlanNutricional.objects.create(finca=self.finca)
        lote = self.finca.lista_lotes.first()
        ap = Aplicacion.objects.create(usuario=self.u, finca=self.finca, lote=lote, plan=plan, fraccion=1, tipo="edafica",
                                       producto="Urea", cantidad=100, costo=200000, fecha=plan.inicio)
        r = self.client.post(reverse("finca_costos", args=[self.finca.pk]), {"aplicacion": ap.pk, "costo_real": "$ 250.000"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["costo_real"], 250000)
        c = self.client.get(reverse("finca_costos", args=[self.finca.pk])).context["costos"]
        fila = next(f for f in c["filas"] if f["n"] == 1)
        self.assertEqual(fila["pagado"], 250000)
        self.assertEqual(c["pagado_total"], 250000)
        self.assertEqual(len(c["serie"]["plan"]), 12)
        self.assertEqual(c["serie"]["plan"][-1], c["estimado_total"])

    def test_no_se_edita_la_aplicacion_de_otro_usuario(self):
        otro = User.objects.create_user("x", password=CLAVE)
        ajena = Aplicacion.objects.create(usuario=otro, finca=self.finca, tipo="edafica", producto="KCl", cantidad=1)
        r = self.client.post(reverse("finca_costos", args=[self.finca.pk]), {"aplicacion": ajena.pk, "costo_real": "1"})
        self.assertEqual(r.status_code, 404)


class InicioYDisenoTest(TestCase):
    def test_panel_vacio_y_accesos_del_celular(self):
        self.client.force_login(User.objects.create_user("nuevo", password=CLAVE))
        r = self.client.get(reverse("panel"))
        self.assertContains(r, 'class="inicio-movil"')
        self.assertContains(r, "Analizar la primera hoja")
        self.assertContains(r, 'class="vacio vacio-hojas"')

    def test_login_con_la_nueva_red_neuronal(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, 'data-red="hero"')
        self.assertContains(r, "js/red-neuronal.js")
        self.assertNotContains(r, "data-neuro")

"""Pruebas de la integración del modelo v4 (detector + ensamble YOLO11).

Las pruebas de flujo sustituyen el motor por uno simulado: así verifican el aplicativo (formulario, vista, guardado,
detalle, PDF y respaldo) sin necesitar ultralytics ni GPU. La prueba con los pesos reales se ejecuta aparte con
`python manage.py probar_v4 <imagen>`.
"""
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import ia_v4, inference
from .models import DiagnosticoHoja, Finca

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-v4-")
NOMBRES = ["boron-B", "calcium-Ca", "healthy", "iron-Fe", "magnesium-Mg", "manganese-Mn", "nitrogen-N", "phosphorus-P", "potassium-K"]


def jpg(ancho=200, alto=150):
    b = io.BytesIO()
    Image.new("RGB", (ancho, alto), (40, 140, 60)).save(b, "JPEG")
    return b.getvalue()


def distribucion(clase, p):
    resto = (1 - p) / (len(NOMBRES) - 1)
    return {n: (p if n == clase else resto) for n in NOMBRES}


class MotorFalso:
    """Imita MotorV4.analizar: dos hojas de potasio en modo planta, una en modo hoja."""
    t_alta, t_media = 0.999, 0.95

    def analizar(self, img, modo="auto"):
        H, W = img.shape[:2]
        hojas = [{"caja": [10, 10, 90, 120], "conf_deteccion": 0.9, "clase": "potassium-K", "prob": 0.97, "nivel": "media",
                  "probs": distribucion("potassium-K", 0.97)}]
        if modo == "planta":
            hojas.append({"caja": [100, 20, 190, 140], "conf_deteccion": 0.88, "clase": "potassium-K", "prob": 0.9995,
                          "nivel": "alta", "probs": distribucion("potassium-K", 0.9995)})
        agregado = ia_v4.media_geometrica([[h["probs"][n] for n in NOMBRES] for h in hojas])
        return {"modo": modo, "ancho": W, "alto": H, "hojas": hojas, "probs": dict(zip(NOMBRES, agregado.tolist())),
                "tiempo_ms": 42, "dispositivo": "CPU", "tta": True}


class FuncionesPurasTest(unittest.TestCase):
    def test_niveles_de_confianza(self):
        self.assertEqual(ia_v4.nivel_de(0.9995, 0.999, 0.95), "alta")
        self.assertEqual(ia_v4.nivel_de(0.97, 0.999, 0.95), "media")
        self.assertEqual(ia_v4.nivel_de(0.6, 0.999, 0.95), "baja")

    def test_media_geometrica_refuerza_la_clase_comun(self):
        a = [0.6, 0.3, 0.1]
        b = [0.7, 0.1, 0.2]
        m = ia_v4.media_geometrica([a, b])
        self.assertAlmostEqual(float(m.sum()), 1.0, places=6)
        self.assertEqual(int(m.argmax()), 0)
        self.assertGreater(m[0], 0.6)

    def test_se_suprime_la_caja_que_envuelve_varias_hojas(self):
        cajas = np.array([[0, 0, 100, 100], [5, 5, 40, 40], [55, 55, 95, 95]], dtype=float)
        puntajes = np.array([0.5, 0.9, 0.8])
        self.assertEqual(ia_v4.suprimir_contenedoras(cajas, puntajes), [1, 2])

    def test_vistas_diedrales_son_ocho_distintas(self):
        img = np.arange(12).reshape(3, 4)
        vistas = {ia_v4.diedral(img, k).tobytes() for k in range(8)}
        self.assertEqual(len(vistas), 8)

    def test_recorte_cuadrado(self):
        img = np.zeros((300, 400, 3), np.uint8)
        out = ia_v4.recorte_cuadrado(img, (100, 50, 200, 250), 448)
        self.assertEqual(out.shape, (448, 448, 3))
        # una hoja que ocupa casi toda la foto obliga a rellenar con contenido desenfocado
        out = ia_v4.recorte_cuadrado(img, (0, 0, 400, 300), 448)
        self.assertEqual(out.shape, (448, 448, 3))


class SinDeteccionTest(unittest.TestCase):
    """Si el detector no encuentra hojas NO se clasifica la foto completa (daría un diagnóstico para cualquier imagen):
    el motor responde «sin_hoja» y el aplicativo le pide otra foto al usuario, sin error 500."""

    def motor_sin_hojas(self):
        motor = ia_v4.MotorV4.__new__(ia_v4.MotorV4)
        motor._lock = __import__("threading").Lock()
        motor.min_hoja, motor.lado_cls, motor.t_alta, motor.t_media, motor.tta = 40, 448, 0.999, 0.95, False
        motor.nombres, motor.dispositivo = NOMBRES, "cpu"
        motor._cargar = lambda: None
        motor.detectar = lambda img: (np.zeros((0, 4)), np.zeros(0))
        motor.clasificar = mock.Mock(side_effect=AssertionError("no debe clasificar sin hojas"))
        return motor

    def test_sin_hojas_no_se_clasifica(self):
        for modo in ("hoja", "planta", "auto"):
            r = self.motor_sin_hojas().analizar(np.zeros((300, 400, 3), np.uint8), modo)
            self.assertTrue(r["sin_hoja"], modo)
            self.assertEqual(r["hojas"], [])

    def test_inferencia_avisa_sin_hoja(self):
        motor = self.motor_sin_hojas()
        b = io.BytesIO()
        Image.new("RGB", (200, 150), (90, 90, 90)).save(b, "JPEG")
        with mock.patch.object(inference, "motor_v4", return_value=motor),                 mock.patch.object(inference, "v4_disponible", return_value=True):
            with self.assertRaises(inference.SinHojaError) as error:
                inference.classify_leaf(io.BytesIO(b.getvalue()), "v4_planta")
        self.assertIn("No se detectaron hojas", str(error.exception))


class ConfiguracionV4Test(unittest.TestCase):
    def test_rutas_de_la_configuracion(self):
        carpeta = Path(settings.MODEL_V4_DIR)
        if not (carpeta / "final_config.json").exists():
            self.skipTest("modelos_v4 no está en esta copia del proyecto")
        motor = ia_v4.MotorV4(carpeta)
        det, cls = motor.rutas()
        self.assertTrue(det.exists())
        self.assertEqual(len(cls), 5)
        self.assertTrue(all(r.exists() for r in cls))
        self.assertEqual((motor.t_alta, motor.t_media, motor.lado_cls), (0.999, 0.95, 448))

    def test_pesos_v4_coinciden_con_su_huella(self):
        from .seguridad import verificar_modelo
        carpeta = Path(settings.MODEL_V4_DIR)
        if not (carpeta / "leaf_detector.pt").exists():
            self.skipTest("modelos_v4 no está en esta copia del proyecto")
        registrados = (Path(settings.BASE_DIR) / "modelos.sha256").read_text(encoding="utf-8")
        for r in [carpeta / "leaf_detector.pt"] + sorted((carpeta / "cls").glob("*.pt")):
            self.assertIn(r.name, registrados)
            verificar_modelo(r)  # lanza RuntimeError si el archivo fue alterado


@override_settings(MEDIA_ROOT=MEDIA)
class FlujoV4Test(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user("ana", password=CLAVE)
        self.finca = Finca.objects.create(usuario=self.u, nombre="La Esperanza", area_ha=2, lotes=2)
        self.client.login(username="ana", password=CLAVE)

    def subir(self, modelo):
        return self.client.post(reverse("subir"), {
            "titulo": "Mata del lote 1", "finca": self.finca.pk, "modelo": modelo,
            "foto": SimpleUploadedFile("mata.jpg", jpg(), "image/jpeg")})

    def test_respaldo_si_v4_no_esta_disponible(self):
        with mock.patch.object(inference, "v4_disponible", return_value=False):
            self.assertEqual(inference.resolver_modelo("v4_hoja"), "aislada")
            self.assertEqual(inference.resolver_modelo("v4_planta"), "campo")
        with mock.patch.object(inference, "v4_disponible", return_value=True):
            self.assertEqual(inference.resolver_modelo("v4_planta"), "v4_planta")
        self.assertEqual(inference.resolver_modelo("desconocido"), "aislada")

    def test_formulario_ofrece_v4_por_defecto(self):
        with mock.patch.object(inference, "v4_disponible", return_value=True):
            r = self.client.get(reverse("subir"))
        self.assertContains(r, 'value="v4_hoja"')
        self.assertContains(r, 'value="v4_planta"')
        self.assertContains(r, "IA v4")
        with mock.patch.object(inference, "v4_disponible", return_value=False):
            r = self.client.get(reverse("subir"))
        self.assertContains(r, 'value="aislada"')
        self.assertNotContains(r, 'value="v4_hoja"')

    def test_diagnostico_de_planta_con_v4(self):
        with mock.patch.object(inference, "v4_disponible", return_value=True), \
                mock.patch.object(inference, "motor_v4", return_value=MotorFalso()):
            r = self.subir("v4_planta")
        d = DiagnosticoHoja.objects.get(usuario=self.u)
        self.assertRedirects(r, reverse("detalle", args=[d.pk]), fetch_redirect_response=False)
        self.assertEqual(d.modelo, "v4_planta")
        self.assertEqual(d.deficiencia, "Deficiencia de potasio")
        self.assertEqual(len(d.detalle_ia["hojas"]), 2)
        self.assertEqual(d.detalle_ia["modo"], "planta")
        self.assertIn(d.nivel_confianza, ("alta", "media"))
        self.assertGreater(float(d.confianza), 97)  # dos hojas coinciden: el agregado supera a la hoja menos segura
        h = d.detalle_ia["hojas"][0]
        self.assertAlmostEqual(h["x"], 5.0)  # 10 px de 200 px de ancho
        # el detalle dibuja las cajas y explica el nivel de confianza
        r = self.client.get(reverse("detalle", args=[d.pk]))
        self.assertContains(r, "v4-box")
        # las posiciones van con punto decimal: con coma (formato es-CO) el navegador ignora el estilo
        self.assertContains(r, "left:5.0%")
        # el medidor usa los umbrales del v4, no los de EfficientNet (si no, 97 % saldría "Alta" junto a "confianza media")
        self.assertContains(r, "Alta ≥ 99,9 %")
        self.assertNotContains(r, "Alta ≥ 85 %")
        self.assertContains(r, "Confianza")
        self.assertContains(r, "IA V4 · YOLO11 · 2 HOJAS")
        # el reporte PDF se genera
        r = self.client.get(reverse("reporte", args=[d.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_hoja_suelta_con_v4(self):
        with mock.patch.object(inference, "v4_disponible", return_value=True), \
                mock.patch.object(inference, "motor_v4", return_value=MotorFalso()):
            self.subir("v4_hoja")
        d = DiagnosticoHoja.objects.get(usuario=self.u)
        self.assertEqual(d.nivel_confianza, "media")  # 0,97 está entre 0,95 y 0,999
        self.assertEqual(len(d.detalle_ia["hojas"]), 1)
        self.assertEqual(float(d.confianza), 97.0)

    def test_pedir_v4_sin_v4_usa_efficientnet(self):
        llamado = {}

        def falso(archivo, clave):
            llamado["clave"] = clave
            return {"deficiencia": "Planta saludable", "plan_accion": "x", "causa_probable": "x", "tiempo_recuperacion": "No aplica",
                    "cronograma": [], "confianza": 90, "segunda_opcion": "x", "severidad": "Inicial", "nivel_riesgo": "Bajo",
                    "probabilidades": {"healthy": 90.0}, "analisis_imagen": {}, "tiempo_inferencia_ms": 5}

        with mock.patch.object(inference, "v4_disponible", return_value=False), \
                mock.patch("diagnostico.views.classify_leaf", side_effect=falso):
            self.subir("v4_planta")
        d = DiagnosticoHoja.objects.get(usuario=self.u)
        self.assertEqual(d.modelo, "campo")
        self.assertEqual(llamado["clave"], "campo")
        self.assertEqual(d.nivel_confianza, "")

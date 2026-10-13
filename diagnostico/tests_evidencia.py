"""Pruebas de la evidencia pedida en la revisión: página del modelo de IA, trazabilidad de cada inferencia y persistencia."""
import hashlib
import io
import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import inference
from .models import DiagnosticoHoja

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-evidencia-")


def bytes_foto(color=(40, 140, 60), tamano=(320, 240)):
    b = io.BytesIO()
    Image.new("RGB", tamano, color).save(b, "JPEG")
    return b.getvalue()


def resultado_falso(*_args, **_kwargs):
    """Salida con la misma forma que classify_leaf (modelo de respaldo), sin cargar pesos."""
    probs = {"nitrogen-N": 91.2, "potassium-K": 5.1, "healthy": 3.7}
    return {
        "deficiencia": inference.DISPLAY_LABELS["nitrogen-N"], "plan_accion": inference.PLANS["nitrogen-N"],
        "causa_probable": inference.CAUSES["nitrogen-N"], "tiempo_recuperacion": "",
        "cronograma": inference.build_timeline("nitrogen-N"), "confianza": 91.2,
        "segunda_opcion": inference.DISPLAY_LABELS["potassium-K"], "severidad": "Moderada", "nivel_riesgo": "Medio",
        "probabilidades": probs, "analisis_imagen": {}, "tiempo_inferencia_ms": 123,
    }


@override_settings(MEDIA_ROOT=MEDIA)
class EvidenciaModeloTest(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("jurado", password=CLAVE)
        self.client.force_login(self.usuario)

    def test_pagina_del_modelo_muestra_metricas_reales(self):
        r = self.client.get(reverse("modelo_ia"))
        self.assertEqual(r.status_code, 200)
        evidencia = r.context["e"]
        self.assertIsNotNone(evidencia, "falta diagnostico/data/evidencia_modelo.json (manage.py generar_evidencia_ia)")
        self.assertContains(r, "Matriz de confusión")
        self.assertContains(r, "img/modelo/matriz_bloqueado.png")

    def test_subida_registra_trazabilidad_y_persiste(self):
        datos = bytes_foto()
        with mock.patch("diagnostico.views.classify_leaf", side_effect=resultado_falso):
            r = self.client.post(reverse("subir"), {"titulo": "lote 1", "modelo": "aislada",
                                                    "foto": SimpleUploadedFile("hoja.jpg", datos, content_type="image/jpeg")})
        self.assertEqual(r.status_code, 302)
        d = DiagnosticoHoja.objects.get(usuario=self.usuario)
        d.refresh_from_db()  # lo que quedó guardado en la base, no el objeto en memoria
        self.assertEqual(d.trazabilidad["imagen_sha256"], hashlib.sha256(datos).hexdigest())
        self.assertEqual(d.trazabilidad["imagen_px"], [320, 240])
        self.assertEqual(d.trazabilidad["tiempo_inferencia_ms"], 123)
        detalle = self.client.get(reverse("detalle", args=[d.pk]))
        self.assertContains(detalle, "Cómo se generó este diagnóstico")
        self.assertContains(detalle, d.trazabilidad["imagen_sha256"])

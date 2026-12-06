"""python manage.py exportar_validaciones [--salida validaciones.csv]

Exporta los diagnósticos que un agrónomo confirmó, corrigió o descartó, para armar con el tiempo una base de datos
validada por zona y variedad (y, más adelante, revisar o reentrenar el modelo). No incluye fotos, nombres del productor
ni ubicación exacta: solo altitud, variedad y etapa de la finca, y un identificador anónimo de la finca.
"""
import csv
import hashlib
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from diagnostico import agronomia
from diagnostico.models import DiagnosticoHoja

COLUMNAS = ["fecha", "finca_anonima", "altitud_m", "variedad", "etapa", "modelo", "clase_ia", "probabilidad_ia", "nivel_confianza",
            "estado_validacion", "clase_validada", "nota_agronomo", "matricula_agronomo"]


def finca_anonima(finca_id):
    """Identificador estable que no permite reconocer la finca sin la base de datos."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{finca_id}".encode()).hexdigest()[:10]


def filas():
    for d in DiagnosticoHoja.objects.filter(demostracion=False).exclude(validacion={}).select_related("finca").order_by("creado_en"):
        f = d.finca
        yield {
            "fecha": d.creado_en.date().isoformat(),
            "finca_anonima": finca_anonima(f.pk) if f else "",
            "altitud_m": f.altitud if f and f.altitud is not None else "",
            "variedad": f.variedad if f else "",
            "etapa": f.etapa if f else "",
            "modelo": d.modelo,
            "clase_ia": agronomia.clave_de(d.deficiencia),
            "probabilidad_ia": d.confianza,
            "nivel_confianza": d.nivel_confianza,
            "estado_validacion": d.validacion.get("estado", ""),
            "clase_validada": d.validacion.get("clase", ""),
            "nota_agronomo": d.validacion.get("nota", ""),
            "matricula_agronomo": d.validacion.get("matricula", ""),
        }


class Command(BaseCommand):
    help = "Exporta a CSV los diagnósticos validados por agrónomos (sin fotos ni datos personales)."

    def add_arguments(self, parser):
        parser.add_argument("--salida", default="validaciones.csv")

    def handle(self, *args, **opciones):
        ruta = Path(opciones["salida"])
        n = 0
        with ruta.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNAS)
            w.writeheader()
            for fila in filas():
                w.writerow(fila)
                n += 1
        self.stdout.write(f"{n} diagnóstico(s) validado(s) exportados a {ruta}")

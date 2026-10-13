"""Prueba el modelo v4 con imágenes reales: python manage.py probar_v4 foto1.jpg [foto2.jpg ...] [--modo hoja|planta]."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from diagnostico import inference


class Command(BaseCommand):
    help = "Ejecuta el diagnóstico v4 sobre una o varias imágenes y muestra el resultado."

    def add_arguments(self, parser):
        parser.add_argument("imagenes", nargs="+")
        parser.add_argument("--modo", choices=["hoja", "planta"], default="hoja")
        parser.add_argument("--json", help="Archivo donde guardar los resultados completos")

    def handle(self, *args, **opciones):
        if not inference.v4_disponible():
            raise CommandError("El modelo v4 no está disponible: revisa la carpeta modelos_v4 e instala ultralytics "
                               "(python -m pip install -r requirements.txt).")
        clave = "v4_hoja" if opciones["modo"] == "hoja" else "v4_planta"
        resultados = []
        for ruta in opciones["imagenes"]:
            with open(ruta, "rb") as f:
                r = inference.classify_leaf(f, clave)
            d = r["detalle_ia"]
            self.stdout.write(f"{Path(ruta).name}: {r['deficiencia']} · {r['confianza']} % · confianza {r['nivel_confianza']}"
                              f" · {len(d['hojas'])} hoja(s) · {r['tiempo_inferencia_ms']} ms en {d['dispositivo']}"
                              f"{' con TTA' if d['tta'] else ''}")
            resultados.append({"imagen": str(ruta), "deficiencia": r["deficiencia"], "confianza": r["confianza"],
                               "nivel": r["nivel_confianza"], "segunda_opcion": r["segunda_opcion"],
                               "probabilidades": r["probabilidades"], "detalle": d, "ms": r["tiempo_inferencia_ms"]})
        if opciones.get("json"):
            Path(opciones["json"]).write_text(json.dumps(resultados, indent=2, ensure_ascii=False), encoding="utf-8")
            self.stdout.write(f"Resultados guardados en {opciones['json']}")

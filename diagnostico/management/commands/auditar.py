"""python manage.py auditar [--salida AUDITORIA_RESULTADOS.md]

Ejecuta las pruebas de auditoría (diagnostico.tests_auditoria), relaciona cada resultado con los requisitos que cubre y
escribe un informe con: resumen, estado de cada requisito, pruebas fallidas y la matriz de trazabilidad.
"""
import time
import unittest
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.test.runner import DiscoverRunner
from django.utils import timezone

from diagnostico.auditoria import REQUISITOS, requisitos_de


class Coleccion(unittest.TextTestResult):
    """Guarda el resultado de cada prueba con su duración."""

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def _anotar(self, test, estado, detalle=""):
        self.registro = getattr(self, "registro", [])
        self.registro.append({"id": test.id(), "estado": estado, "detalle": detalle, "seg": time.perf_counter() - self._t0,
                              "requisitos": requisitos_de(test), "doc": (getattr(test, test._testMethodName).__doc__ or "").strip().split("\n")[0]})

    def addSuccess(self, test):
        super().addSuccess(test)
        self._anotar(test, "ok")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._anotar(test, "falla", self._exc_info_to_string(err, test)[-900:])

    def addError(self, test, err):
        super().addError(test, err)
        self._anotar(test, "error", self._exc_info_to_string(err, test)[-900:])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._anotar(test, "omitida", reason)


class Corredor(DiscoverRunner):
    def get_resultclass(self):
        return Coleccion

    def run_suite(self, suite, **kwargs):
        ejecutor = unittest.TextTestRunner(resultclass=Coleccion, verbosity=0, stream=open("nul" if __import__("os").name == "nt" else "/dev/null", "w"))
        self.resultado = ejecutor.run(suite)
        return self.resultado


class Command(BaseCommand):
    help = "Ejecuta la auditoría y genera AUDITORIA_RESULTADOS.md con el estado de cada requisito."

    def add_arguments(self, parser):
        parser.add_argument("--salida", default="AUDITORIA_RESULTADOS.md")

    def handle(self, *args, **opciones):
        corredor = Corredor(verbosity=0, interactive=False)
        t0 = time.perf_counter()
        corredor.run_tests(["diagnostico.tests_auditoria"])
        duracion = time.perf_counter() - t0
        registro = corredor.resultado.registro
        por_req = defaultdict(list)
        for r in registro:
            for req in r["requisitos"]:
                por_req[req].append(r)
        estado = {}
        for req in REQUISITOS:
            pruebas = por_req.get(req, [])
            if not pruebas:
                estado[req] = "sin pruebas"
            elif all(p["estado"] in ("ok", "omitida") for p in pruebas):
                estado[req] = "cumple"
            else:
                estado[req] = "no cumple"
        n = len(registro)
        ok = sum(1 for r in registro if r["estado"] == "ok")
        fallos = [r for r in registro if r["estado"] in ("falla", "error")]
        omitidas = [r for r in registro if r["estado"] == "omitida"]

        L = ["# Informe de auditoría · Café AI", "",
             f"Generado el {timezone.localtime():%d/%m/%Y %H:%M} · `python manage.py auditar` · {duracion:.0f} s", "",
             "## Resumen", "",
             f"- **Pruebas ejecutadas:** {n} · aprobadas {ok} · fallidas {len(fallos)} · omitidas {len(omitidas)}",
             f"- **Requisitos:** {len(REQUISITOS)} · cumplen {sum(1 for v in estado.values() if v == 'cumple')} · "
             f"no cumplen {sum(1 for v in estado.values() if v == 'no cumple')} · sin pruebas {sum(1 for v in estado.values() if v == 'sin pruebas')}",
             f"- **Veredicto:** {'APROBADA: todos los requisitos verificados cumplen.' if not fallos and 'sin pruebas' not in estado.values() else 'CON HALLAZGOS: revisar la sección de fallos.'}",
             "", "## Estado por requisito", "",
             "| ID | Tipo | Categoría | Requisito | Pruebas | Estado |", "|---|---|---|---|---:|---|"]
        for req, (tipo, cat, titulo, criterio, ref) in REQUISITOS.items():
            marca = {"cumple": "✅ cumple", "no cumple": "❌ NO cumple", "sin pruebas": "⚠️ sin pruebas"}[estado[req]]
            L.append(f"| {req} | {tipo} | {cat} | {titulo} | {len(por_req.get(req, []))} | {marca} |")
        L += ["", "## Criterios de aceptación", ""]
        for req, (tipo, cat, titulo, criterio, ref) in REQUISITOS.items():
            L.append(f"- **{req} · {titulo}** — {criterio} _(Ref.: {ref})_")
        if fallos:
            L += ["", "## Pruebas fallidas", ""]
            for r in fallos:
                L += [f"### {r['id'].split('diagnostico.tests_auditoria.')[-1]}", f"Requisitos: {', '.join(r['requisitos'])}", "```", r["detalle"].strip(), "```", ""]
        if omitidas:
            L += ["", "## Pruebas omitidas", ""] + [f"- {r['id'].split('.')[-1]}: {r['detalle']}" for r in omitidas]
        L += ["", "## Matriz de trazabilidad (requisito → pruebas)", "", "| Requisito | Prueba | Resultado | s |", "|---|---|---|---:|"]
        for req in REQUISITOS:
            for p in por_req.get(req, []):
                corto = p["id"].split("diagnostico.tests_auditoria.")[-1]
                L.append(f"| {req} | `{corto}` | {'✅' if p['estado'] == 'ok' else '⏭️' if p['estado'] == 'omitida' else '❌'} | {p['seg']:.2f} |")
        L += ["", "## Pruebas más lentas", ""]
        for r in sorted(registro, key=lambda r: -r["seg"])[:8]:
            L.append(f"- {r['seg']:.2f} s · `{r['id'].split('diagnostico.tests_auditoria.')[-1]}`")
        ruta = Path(settings.BASE_DIR) / opciones["salida"]
        ruta.write_text("\n".join(L) + "\n", encoding="utf-8")
        self.stdout.write(f"Auditoría: {ok}/{n} pruebas aprobadas · informe en {ruta.name}")
        if fallos:
            for r in fallos:
                self.stderr.write(f"  ✗ {r['id'].split('.')[-1]}: {r['detalle'].strip().splitlines()[-1][:160]}")
            raise SystemExit(1)

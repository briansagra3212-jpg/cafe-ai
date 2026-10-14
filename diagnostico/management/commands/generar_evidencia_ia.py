"""Genera la evidencia técnica del modelo de IA a partir de los archivos REALES del entrenamiento (C:\\cafe_ai\\v4).

    python manage.py generar_evidencia_ia [--origen C:\\cafe_ai]

Lee las predicciones guardadas por el entrenamiento (no vuelve a ejecutar el modelo) y calcula, para la validación cruzada
agrupada y para el fold de prueba bloqueado:
  · matriz de confusión, exactitud, sensibilidad (recall), especificidad, precisión y F1 por clase (con IC 95 % de Wilson);
  · conteo del dataset por clase y por fold (división entrenamiento / validación / prueba);
  · curvas de entrenamiento de los 5 clasificadores y métricas del detector.
Escribe diagnostico/data/evidencia_modelo.json y las figuras en static/img/modelo/ (las usa la página «Modelo de IA»).
"""
import csv
import json
import math
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

CLASES = ["nitrogen-N", "phosphorus-P", "potassium-K", "calcium-Ca", "magnesium-Mg", "iron-Fe", "manganese-Mn", "boron-B", "healthy"]
CORTO = {"nitrogen-N": "N", "phosphorus-P": "P", "potassium-K": "K", "calcium-Ca": "Ca", "magnesium-Mg": "Mg", "iron-Fe": "Fe",
         "manganese-Mn": "Mn", "boron-B": "B", "healthy": "Sana"}
NOMBRE = {"nitrogen-N": "Nitrógeno", "phosphorus-P": "Fósforo", "potassium-K": "Potasio", "calcium-Ca": "Calcio",
          "magnesium-Mg": "Magnesio", "iron-Fe": "Hierro", "manganese-Mn": "Manganeso", "boron-B": "Boro", "healthy": "Hoja sana"}
# Paleta categórica validada (skill dataviz) y tinta neutra
AZUL, NARANJA, TINTA, GRIS = "#2a78d6", "#eb6834", "#161616", "#6f6f6f"
# Tema claro y oscuro de las figuras: mismo par de tonos, con el paso más claro sobre el fondo oscuro (--paper #262626)
TEMAS = {
    "claro": {"sufijo": "", "fondo": "#ffffff", "tinta": TINTA, "gris": GRIS, "borde": "#c6c6c6", "rejilla": "#e0e0e0",
              "azul": AZUL, "naranja": NARANJA, "sobre_azul": "#ffffff"},
    "oscuro": {"sufijo": "_oscuro", "fondo": "#262626", "tinta": "#f4f4f4", "gris": "#c6c6c6", "borde": "#525252",
               "rejilla": "#393939", "azul": "#4589ff", "naranja": "#ff8a5c", "sobre_azul": "#161616"},
}


def wilson(aciertos, n, z=1.96):
    if not n:
        return (None, None)
    p = aciertos / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * (centro - margen), 1), round(100 * (centro + margen), 1))


def metricas(filas):
    """filas: [(real, predicha)]. Devuelve matriz y métricas por clase (one-vs-rest)."""
    indice = {c: i for i, c in enumerate(CLASES)}
    m = [[0] * len(CLASES) for _ in CLASES]
    for real, pred in filas:
        m[indice[real]][indice[pred]] += 1
    n = len(filas)
    aciertos = sum(m[i][i] for i in range(len(CLASES)))
    por_clase = []
    for i, c in enumerate(CLASES):
        tp = m[i][i]
        fn = sum(m[i]) - tp
        fp = sum(m[j][i] for j in range(len(CLASES))) - tp
        tn = n - tp - fn - fp
        sens = tp / (tp + fn) if tp + fn else None
        esp = tn / (tn + fp) if tn + fp else None
        prec = tp / (tp + fp) if tp + fp else None
        f1 = 2 * prec * sens / (prec + sens) if prec and sens else 0.0
        por_clase.append({"clase": c, "corto": CORTO[c], "nombre": NOMBRE[c], "n": tp + fn, "tp": tp, "fn": fn, "fp": fp, "tn": tn,
                          "sensibilidad": round(100 * sens, 1) if sens is not None else None,
                          "especificidad": round(100 * esp, 1) if esp is not None else None,
                          "precision": round(100 * prec, 1) if prec is not None else None, "f1": round(100 * f1, 1)})
    defic = [(r, p) for r, p in filas if r != "healthy"]
    ok_def = sum(1 for r, p in defic if r == p)
    validas = [x for x in por_clase if x["sensibilidad"] is not None]
    return {
        "n": n, "exactitud": round(100 * aciertos / n, 1), "ic95": wilson(aciertos, n),
        "n_deficiencias": len(defic), "exactitud_deficiencias": round(100 * ok_def / len(defic), 1) if defic else None,
        "ic95_deficiencias": wilson(ok_def, len(defic)),
        "sensibilidad_macro": round(sum(x["sensibilidad"] for x in validas) / len(validas), 1),
        "especificidad_macro": round(sum(x["especificidad"] for x in validas) / len(validas), 1),
        "f1_macro": round(sum(x["f1"] for x in validas) / len(validas), 1),
        "por_clase": por_clase, "matriz": m,
    }


def _parametros(modelo):
    return sum(p.numel() for p in modelo.parameters())


def _tiempo_efficientnet(clave):
    """Tiempo medio (ms) del modelo de respaldo en las 9 fotos de la demostración, en el equipo donde corre el comando."""
    from diagnostico.inference import classify_leaf
    fotos = sorted((Path(settings.BASE_DIR) / "diagnostico" / "data" / "demo").glob("*.jpg"))
    tiempos = []
    for f in fotos:
        with open(f, "rb") as a:
            tiempos.append(classify_leaf(a, clave)["tiempo_inferencia_ms"])
    return round(sum(tiempos[1:]) / (len(tiempos) - 1)) if len(tiempos) > 1 else None  # sin la primera (carga del modelo)


def comparar_modelos(origen, lk, prueba):
    """Versiones del modelo con las métricas que registró cada entrenamiento (C:/cafe_ai/results y v4/reports)."""
    from diagnostico.inference import get_model
    res = origen / "results"
    b0 = json.loads((res / "model_info_v3.json").read_text(encoding="utf-8"))
    b2 = json.loads((res / "campo_pro" / "model_info_campo_pro.json").read_text(encoding="utf-8"))
    try:
        from ultralytics.nn.tasks import ClassificationModel, DetectionModel
        p_cls = _parametros(ClassificationModel("yolo11m-cls.yaml", nc=9, verbose=False))
        p_det = _parametros(DetectionModel("yolo11m.yaml", nc=1, verbose=False))
    except Exception:
        p_cls = p_det = None
    miles = lambda n: f"{n:,}".replace(",", ".")
    ms_v4 = [p["ms"] for p in prueba if p.get("ms")]
    return [
        {"clave": "aislada", "nombre": "EfficientNet-B0 (V3)", "arquitectura": "CNN EfficientNet-B0, ajuste fino de los 5 últimos bloques",
         "entrada": "224 px, foto completa", "parametros": miles(_parametros(get_model("aislada"))),
         "imagenes_entrenamiento": b0["train_images"], "evaluacion": f"{b0['test_images']} imágenes, partición aleatoria por archivo",
         "exactitud": round(100 * b0["test_accuracy"], 1), "f1_macro": round(100 * b0["test_macro_f1"], 1), "valida": False,
         "nota": "La partición aleatoria por archivo dejó copias aumentadas de una misma foto en entrenamiento y prueba: "
                 "la cifra está inflada por fuga de datos.",
         "tiempo_ms": _tiempo_efficientnet("aislada"), "fuente": "results/model_info_v3.json"},
        {"clave": "campo", "nombre": "EfficientNet-B2 (Campo PRO)", "arquitectura": "CNN EfficientNet-B2, MixUp/CutMix y TTA",
         "entrada": "260 px, foto completa", "parametros": miles(_parametros(get_model("campo"))),
         "imagenes_entrenamiento": b2["train_images"], "evaluacion": f"{b2['test_images']} imágenes, partición aleatoria por archivo",
         "exactitud": round(100 * b2["test_accuracy"], 1), "f1_macro": round(100 * b2["test_macro_f1"], 1), "valida": False,
         "nota": "Además de la fuga de datos, las hojas sanas eran fotos de campo y las deficientes hojas sobre papel: "
                 "el modelo pudo aprender el fondo en lugar del síntoma.",
         "tiempo_ms": _tiempo_efficientnet("campo"), "fuente": "results/campo_pro/model_info_campo_pro.json"},
        {"clave": "v4_hoja", "nombre": "IA v4 (YOLO11)", "arquitectura": "Detector YOLO11m + ensamble de 5 YOLO11m-cls con TTA de 8 vistas",
         "entrada": "832 px (detector) y recorte de 448 px",
         "parametros": f"{miles(p_det)} + 5 × {miles(p_cls)}" if p_cls else None,
         "imagenes_entrenamiento": None,
         "evaluacion": f"{lk['n']} hojas físicas de la partición bloqueada (agrupada por hoja, sin gemelas)",
         "exactitud": lk["exactitud"], "f1_macro": lk["f1_macro"], "valida": True,
         "nota": "Única evaluación sin fuga: la partición agrupa las fotos de una misma hoja y el fold 5 no se usó para "
                 "entrenar ni para elegir épocas.",
         "tiempo_ms": round(sum(ms_v4) / len(ms_v4)) if ms_v4 else None, "fuente": "v4/reports/locked_nat.csv"},
    ]


class Command(BaseCommand):
    help = "Calcula métricas y figuras del modelo de IA desde los archivos reales del entrenamiento (C:\\cafe_ai)."

    def add_arguments(self, parser):
        parser.add_argument("--origen", default=r"C:\cafe_ai")

    def handle(self, *args, **op):
        origen = Path(op["origen"])
        v4 = origen / "v4"
        archivos = {"oof": v4 / "reports" / "oof9_nat_s1_m448.csv", "bloqueado": v4 / "reports" / "locked_nat.csv",
                    "hojas": v4 / "data" / "cls9" / "leaves.csv", "detector": v4 / "runs" / "det" / "leaf_v4" / "results.csv"}
        faltan = [str(p) for p in archivos.values() if not p.exists()]
        if faltan:
            raise CommandError("No se encuentran los archivos del entrenamiento: " + ", ".join(faltan))
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#c6c6c6", "axes.labelcolor": TINTA,
                             "xtick.color": GRIS, "ytick.color": GRIS, "axes.spines.top": False, "axes.spines.right": False})
        figuras = Path(settings.BASE_DIR) / "static" / "img" / "modelo"
        figuras.mkdir(parents=True, exist_ok=True)

        leer = lambda p: list(csv.DictReader(open(p, encoding="utf-8")))
        # Validación cruzada: se usa la predicción con TTA (la misma configuración que usa la aplicación)
        oof = [r for r in leer(archivos["oof"]) if r["tta"] == "True"]
        bloq = leer(archivos["bloqueado"])
        hojas = leer(archivos["hojas"])
        cv = metricas([(r["label"], r["pred"]) for r in oof])
        lk = metricas([(r["label"], r["pred"]) for r in bloq])

        # Dataset: hojas físicas únicas por clase y fold (fold 5 = prueba bloqueada)
        por_clase_fold = defaultdict(Counter)
        for h in hojas:
            por_clase_fold[h["label"]][h["fold"]] += 1
        evaluadas = Counter(r["label"] for r in oof) + Counter(r["label"] for r in bloq)
        dataset = []
        for c in CLASES:
            folds = por_clase_fold[c]
            desarrollo = sum(folds[str(f)] for f in range(5))
            dataset.append({"clase": c, "corto": CORTO[c], "nombre": NOMBRE[c], "hojas": sum(folds.values()),
                            "desarrollo": desarrollo, "entrenamiento": round(desarrollo * 4 / 5), "validacion": round(desarrollo / 5),
                            "prueba": folds["5"], "evaluadas": evaluadas[c],
                            "fuente": "CoffeeLeaf-CO (campo)" if c == "healthy" else "CoLeaf-DB"})
        fotos_coleaf = {}
        for carpeta in (origen / "datasets" / "CoLeaf").glob("*"):
            if carpeta.is_dir():
                fotos_coleaf[carpeta.name] = sum(1 for _ in carpeta.rglob("*") if _.is_file())

        # Curvas de entrenamiento de los 5 clasificadores (uno por fold)
        curvas = []
        for f in range(5):
            p = v4 / "runs" / "cls" / f"s1_m448_f{f}" / "results.csv"
            if p.exists():
                filas = leer(p)
                curvas.append({"fold": f, "epoca": [int(r["epoch"]) for r in filas],
                               "perdida_entrenamiento": [float(r["train/loss"]) for r in filas],
                               "perdida_validacion": [float(r["val/loss"]) for r in filas],
                               "exactitud_validacion": [100 * float(r["metrics/accuracy_top1"]) for r in filas]})
        det = leer(archivos["detector"])[-1]
        detector = {"epocas": int(det["epoch"]), "precision": round(100 * float(det["metrics/precision(B)"]), 1),
                    "recall": round(100 * float(det["metrics/recall(B)"]), 1), "map50": round(100 * float(det["metrics/mAP50(B)"]), 1),
                    "map50_95": round(100 * float(det["metrics/mAP50-95(B)"]), 1)}

        # ---- Figuras: versión clara y oscura (la página muestra la del tema activo) ----
        from matplotlib.colors import LinearSegmentedColormap
        etiquetas = [CORTO[c] for c in CLASES]
        for t in TEMAS.values():
            plt.rcParams.update({"figure.facecolor": t["fondo"], "axes.facecolor": t["fondo"], "savefig.facecolor": t["fondo"],
                                 "axes.edgecolor": t["borde"], "axes.labelcolor": t["tinta"], "text.color": t["tinta"],
                                 "xtick.color": t["gris"], "ytick.color": t["gris"]})
            mapa = LinearSegmentedColormap.from_list("secuencial", [t["fondo"], t["azul"]])
            suf = t["sufijo"]

            def matriz_fig(res, titulo, nombre, t=t, mapa=mapa, suf=suf):
                m = res["matriz"]
                norm = [[(v / sum(fila) if sum(fila) else 0) for v in fila] for fila in m]
                fig, ax = plt.subplots(figsize=(5.6, 4.8), dpi=150)
                ax.imshow(norm, cmap=mapa, vmin=0, vmax=1)
                for i in range(len(CLASES)):
                    for j in range(len(CLASES)):
                        if m[i][j]:
                            ax.text(j, i, m[i][j], ha="center", va="center", fontsize=8,
                                    color=t["sobre_azul"] if norm[i][j] > 0.55 else t["tinta"])
                ax.set_xticks(range(len(CLASES)), etiquetas)
                ax.set_yticks(range(len(CLASES)), etiquetas)
                ax.set_xlabel("Clase predicha por el modelo")
                ax.set_ylabel("Clase real")
                ax.set_title(titulo, fontsize=10, color=t["tinta"], loc="left")
                ax.spines[:].set_visible(False)
                fig.tight_layout()
                fig.savefig(figuras / f"{nombre}{suf}.png")
                plt.close(fig)

            matriz_fig(lk, f"Prueba bloqueada · {lk['n']} hojas nunca vistas · exactitud {lk['exactitud']} %", "matriz_bloqueado")
            matriz_fig(cv, f"Validación cruzada (5 folds) · {cv['n']} hojas · exactitud {cv['exactitud']} %", "matriz_validacion")

            if curvas:
                fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.4), dpi=150)
                for k, c in enumerate(curvas):
                    a1.plot(c["epoca"], c["perdida_entrenamiento"], color=t["azul"], lw=1.6, alpha=.9, label="Entrenamiento" if k == 0 else None)
                    a1.plot(c["epoca"], c["perdida_validacion"], color=t["naranja"], lw=1.6, alpha=.9, label="Validación" if k == 0 else None)
                    a2.plot(c["epoca"], c["exactitud_validacion"], color=t["azul"], lw=1.6, alpha=.85)
                a1.set_title("Pérdida por época (5 modelos)", fontsize=10, loc="left", color=t["tinta"])
                a1.set_xlabel("Época")
                a1.legend(frameon=False, labelcolor=t["tinta"])
                a2.set_title("Exactitud top-1 en validación (%)", fontsize=10, loc="left", color=t["tinta"])
                a2.set_xlabel("Época")
                a2.set_ylim(60, 100)
                for a in (a1, a2):
                    a.grid(axis="y", color=t["rejilla"], lw=.6)
                    a.set_axisbelow(True)
                fig.tight_layout()
                fig.savefig(figuras / f"curvas_entrenamiento{suf}.png")
                plt.close(fig)

            fig, ax = plt.subplots(figsize=(7, 3.2), dpi=150)
            x = range(len(CLASES))
            ax.bar([i - .2 for i in x], [d["desarrollo"] for d in dataset], width=.4, color=t["azul"], label="Entrenamiento + validación (folds 0–4)")
            ax.bar([i + .2 for i in x], [d["prueba"] for d in dataset], width=.4, color=t["naranja"], label="Prueba bloqueada (fold 5)")
            ax.set_xticks(list(x), etiquetas)
            ax.set_ylabel("Hojas físicas")
            ax.legend(frameon=False, fontsize=8, labelcolor=t["tinta"])
            ax.grid(axis="y", color=t["rejilla"], lw=.6)
            ax.set_axisbelow(True)
            ax.set_title("Hojas por clase y partición", fontsize=10, loc="left", color=t["tinta"])
            fig.tight_layout()
            fig.savefig(figuras / f"dataset{suf}.png")
            plt.close(fig)

        for nombre in ("results.png", "confusion_matrix_normalized.png", "BoxPR_curve.png"):
            fuente = v4 / "runs" / "det" / "leaf_v4" / nombre
            if fuente.exists():
                shutil.copy(fuente, figuras / f"detector_{nombre}")

        # Prueba con imágenes nuevas (python manage.py probar_v4 ... → prueba_v4_hojas.json): se verifica en leaves.csv que
        # cada foto pertenezca al fold 5 bloqueado, es decir, que ningún modelo la usó para entrenar.
        prueba = []
        por_ruta = {h["img_path"].lower(): h for h in hojas}
        archivo_prueba = Path(settings.BASE_DIR) / "prueba_v4_hojas.json"
        if archivo_prueba.exists():
            for r in json.loads(archivo_prueba.read_text(encoding="utf-8")):
                h = por_ruta.get(r["imagen"].lower())
                real = h["label"] if h else None
                predicha = next((c for c in CLASES if NOMBRE[c].lower() in r["deficiencia"].lower()
                                 or (c == "healthy" and "saludable" in r["deficiencia"].lower())), None)
                prueba.append({"imagen": Path(r["imagen"]).name, "real": NOMBRE.get(real, "—"), "fold": h["fold"] if h else None,
                               "nunca_vista": bool(h and h["fold"] == "5"), "diagnostico": r["deficiencia"],
                               "confianza": r["confianza"], "nivel": r["nivel"], "ms": r["ms"], "acierto": real == predicha})

        evidencia = {
            "comparacion": comparar_modelos(origen, lk, prueba),
            "prueba_imagenes_nuevas": prueba,
            "generado": datetime.now().isoformat(timespec="seconds"), "origen": str(origen),
            "archivos": {k: str(v) for k, v in archivos.items()},
            "validacion_cruzada": cv, "bloqueado": lk, "dataset": dataset, "fotos_coleaf": fotos_coleaf,
            "total_hojas": sum(d["hojas"] for d in dataset), "detector": detector,
            "curvas": [{"fold": c["fold"], "epocas": len(c["epoca"]), "exactitud_final": round(c["exactitud_validacion"][-1], 1)}
                       for c in curvas],
        }
        destino = Path(settings.BASE_DIR) / "diagnostico" / "data"
        destino.mkdir(exist_ok=True)
        (destino / "evidencia_modelo.json").write_text(json.dumps(evidencia, ensure_ascii=False, indent=1), encoding="utf-8")
        self.stdout.write(f"Prueba bloqueada: {lk['exactitud']} % (IC95 {lk['ic95']}) en {lk['n']} hojas; deficiencias {lk['exactitud_deficiencias']} %")
        self.stdout.write(f"Validación cruzada: {cv['exactitud']} % en {cv['n']} hojas; deficiencias {cv['exactitud_deficiencias']} %")
        self.stdout.write(f"Figuras en {figuras}")

import colorsys
import importlib.util
import math
import os
import time
from functools import lru_cache

import torch
from PIL import Image
from torchvision import models, transforms
from django.conf import settings

from . import calidad

MODEL_SPECS = {
    "aislada": {"path": settings.MODEL_PATH, "backbone": "b0", "size": 224},
    "campo": {"path": settings.MODEL_CAMPO_PATH, "backbone": "b2", "size": 260},
}

# Modelo v4 (detector YOLO11m + ensamble de 5 YOLO11m-cls). Clave del formulario -> modo de análisis.
V4_MODOS = {"v4_hoja": "hoja", "v4_planta": "planta"}
V4_RESPALDO = {"v4_hoja": "aislada", "v4_planta": "campo"}  # si v4 no está disponible

LABELS = ["boron-B", "calcium-Ca", "healthy", "iron-Fe", "magnesium-Mg", "manganese-Mn", "nitrogen-N", "phosphorus-P", "potassium-K"]
DISPLAY_LABELS = {
    "boron-B": "Deficiencia de boro",
    "calcium-Ca": "Deficiencia de calcio",
    "healthy": "Planta saludable",
    "iron-Fe": "Deficiencia de hierro",
    "magnesium-Mg": "Deficiencia de magnesio",
    "manganese-Mn": "Deficiencia de manganeso",
    "nitrogen-N": "Deficiencia de nitrógeno",
    "phosphorus-P": "Deficiencia de fósforo",
    "potassium-K": "Deficiencia de potasio",
}
PLANS = {
    "boron-B": "Se recomienda confirmar con un análisis de suelo: Cenicafé corrige el boro sólo si el suelo es bajo (menos de 0,2 mg/kg) o los síntomas se repiten, con 2 a 3 kg de B por hectárea al año en dos aplicaciones (en levante, 0,2 a 0,4 g por planta). El margen entre deficiencia y toxicidad es estrecho: no se debe repetir sin análisis. Se recomienda mantener materia orgánica y humedad en el suelo.",
    "calcium-Ca": "Se recomienda verificar el pH y el calcio intercambiable con un análisis de suelo. Cenicafé corrige el calcio con cal según el pH y el calcio (nunca sin análisis); si el pH ya es adecuado, con sulfato de calcio (yeso agrícola). Deben evitarse desbalances por exceso de potasio o magnesio.",
    "healthy": "No se observa una deficiencia nutricional clara. Se recomienda continuar el monitoreo y repetir el análisis de suelo cada 2 años, sin fertilizar para corregir una carencia no confirmada y sin omitir el plan de mantenimiento.",
    "iron-Fe": "Se recomienda revisar primero el pH (la deficiencia aparece con pH cercano a 7,0 o por exceso de cal), el drenaje y el uso de glifosato. Cenicafé no recomienda aplicar hierro foliar por su baja eficiencia; si el pH es alto, los fertilizantes acidificantes como el sulfato de amonio ayudan.",
    "magnesium-Mg": "Se recomienda confirmar con un análisis de suelo. Si el suelo es ácido, se corrige con caliza dolomítica; si no, se aplica kieserita u óxido de magnesio según la tabla de Cenicafé (hasta 60 kg de MgO por hectárea al año). Conviene reducir el potasio, que compite con el magnesio.",
    "manganese-Mn": "Es una deficiencia poco frecuente: se recomienda comprobar el pH. Debe evitarse que supere 5,5 (no encalar sin análisis ni en exceso) y, si el área afectada es grande, bajarlo con sulfato de amonio o flor de azufre.",
    "nitrogen-N": "El nitrógeno nunca se excluye del plan. Se aplica la dosis que corresponde a la materia orgánica del suelo, fraccionada en 2 o 3 aplicaciones al año (en levante, hasta 30 g de N por planta al año en 3 o 4 aplicaciones). Se recomienda corregir la acidez y mantener la materia orgánica.",
    "phosphorus-P": "Se recomienda confirmar el fósforo y el pH con un análisis de suelo y aplicar una fuente fosfatada localizada, como DAP, según la tabla de Cenicafé: en levante hasta 10 g de P₂O₅ por planta al año; en producción, hasta 60 kg por hectárea en una sola aplicación si el suelo es bajo.",
    "potassium-K": "Se recomienda analizar el potasio intercambiable y aplicar potasio fraccionado según la tabla de Cenicafé (en producción hasta 300 kg de K₂O por hectárea al año en 2 o 3 aplicaciones), vigilando el equilibrio con el magnesio.",
}
CAUSES = {
    "boron-B": "Suelos con boro muy bajo, pobres en materia orgánica o muy arenosos, déficit hídrico prolongado y planes de fertilización sin boro. Se ve en brotes y hojas nuevas.",
    "calcium-Ca": "Acidez fuerte, calcio muy bajo en el suelo, baja capacidad de intercambio, déficit hídrico prolongado o desbalance con magnesio y potasio. Se ve en los bordes de las hojas nuevas.",
    "healthy": "No se observa una deficiencia clara. Si la planta presenta síntomas, podrían deberse a riego, raíces, plagas o una causa que la imagen no permite confirmar.",
    "iron-Fe": "Suelos con pH cercano a 7,0, exceso de agua y mala aireación, dosis altas de cal o aplicación de glifosato. Aparece en las hojas nuevas.",
    "magnesium-Mg": "Poco magnesio en el suelo, dosis altas de potasio, acidez o corrección de la acidez con cal que no contiene magnesio. Suele verse primero en las hojas más viejas.",
    "manganese-Mn": "pH cercano a la neutralidad o alcalino (a veces por cenizas arrojadas al suelo), niveles muy bajos de manganeso o desbalance con el hierro. Es poco frecuente.",
    "nitrogen-N": "Poca materia orgánica, baja mineralización por acidez o frío, dosis insuficientes o aplicadas en época seca y lavado en suelos arenosos o con lluvias muy fuertes.",
    "phosphorus-P": "Poco fósforo disponible, suelos ácidos con mucho hierro y aluminio, planes de fertilización sin fósforo, o raíces dañadas por plagas y enfermedades.",
    "potassium-K": "Poco potasio en el suelo, desbalance con calcio y magnesio, lavado en suelos arenosos, acidez o dosis altas de nitrógeno.",
}
NUTRIENT_INFO = {
    "boron-B": {"simbolo": "B", "nombre": "Boro", "numero": 5, "tipo": "Micronutriente", "movilidad": "Inmóvil", "zona": "Brotes con manchas café; yemas terminales muertas", "funcion": "Formación de pared celular, floración y cuajado del fruto."},
    "calcium-Ca": {"simbolo": "Ca", "nombre": "Calcio", "numero": 20, "tipo": "Macronutriente secundario", "movilidad": "Inmóvil", "zona": "Bordes de las hojas nuevas; se curvan hacia abajo", "funcion": "Estructura de la pared celular y desarrollo de raíces."},
    "iron-Fe": {"simbolo": "Fe", "nombre": "Hierro", "numero": 26, "tipo": "Micronutriente", "movilidad": "Inmóvil", "zona": "Hojas nuevas casi blancas con red fina de nervaduras verdes", "funcion": "Síntesis de clorofila y transporte de electrones."},
    "magnesium-Mg": {"simbolo": "Mg", "nombre": "Magnesio", "numero": 12, "tipo": "Macronutriente secundario", "movilidad": "Móvil", "zona": "Hojas viejas, clorosis entre nervaduras verdes", "funcion": "Átomo central de la clorofila; activa enzimas de la fotosíntesis."},
    "manganese-Mn": {"simbolo": "Mn", "nombre": "Manganeso", "numero": 25, "tipo": "Micronutriente", "movilidad": "Inmóvil", "zona": "Hojas nuevas más grandes, verde claro parejo", "funcion": "Fotólisis del agua y activación enzimática."},
    "nitrogen-N": {"simbolo": "N", "nombre": "Nitrógeno", "numero": 7, "tipo": "Macronutriente primario", "movilidad": "Móvil", "zona": "Hojas viejas, amarillamiento parejo", "funcion": "Proteínas, clorofila y crecimiento vegetativo."},
    "phosphorus-P": {"simbolo": "P", "nombre": "Fósforo", "numero": 15, "tipo": "Macronutriente primario", "movilidad": "Móvil", "zona": "Hojas viejas, amarillamiento desigual con manchas rojizas", "funcion": "Energía celular (ATP), raíces y floración."},
    "potassium-K": {"simbolo": "K", "nombre": "Potasio", "numero": 19, "tipo": "Macronutriente primario", "movilidad": "Móvil", "zona": "Punta y bordes de hojas viejas con necrosis", "funcion": "Regulación hídrica, llenado y calidad del grano."},
}


def build_timeline(label):
    nutrient = DISPLAY_LABELS.get(label, label).replace("Deficiencia de ", "")
    if label == "healthy":
        return [{"periodo": "Hoy", "accion": "Continuar el monitoreo; no aplicar fertilizante sin confirmar una carencia.", "completado": False}, {"periodo": "En 2 semanas", "accion": "Revisar hojas nuevas, riego, plagas y el estado general de la planta.", "completado": False}]
    return [{"periodo": "Hoy", "accion": "Aislar la hoja de referencia, revisar el drenaje y tomar una foto de seguimiento con la misma luz.", "completado": False}, {"periodo": "Esta semana", "accion": f"Confirmar con análisis de suelo y tejido; preparar un abono rico en {nutrient} según la recomendación de un agrónomo.", "completado": False}, {"periodo": "Semanas 2 a 3", "accion": "Aplicar el tratamiento indicado, mantener riego uniforme y marcar este paso cuando esté realizado.", "completado": False}, {"periodo": "Semanas 4 a 8", "accion": "Comparar las hojas nuevas. Si no hay recuperación dentro del tiempo estimado, marcar que el tratamiento no fue suficiente.", "completado": False}]


@lru_cache(maxsize=2)
def get_model(model_key="aislada"):
    spec = MODEL_SPECS.get(model_key, MODEL_SPECS["aislada"])
    from .seguridad import verificar_modelo
    verificar_modelo(spec["path"])
    # weights_only=True: sólo tensores; un archivo .pth manipulado no puede ejecutar código al cargarse
    checkpoint = torch.load(spec["path"], map_location="cpu", weights_only=True)
    if isinstance(checkpoint, torch.nn.Module):
        model = checkpoint
        model._cafe_labels = LABELS
    else:
        constructor = models.efficientnet_b2 if spec["backbone"] == "b2" else models.efficientnet_b0
        model = constructor(weights=None)
        state_dict = checkpoint.get("state_dict", checkpoint.get("model_state_dict", checkpoint)) if isinstance(checkpoint, dict) else checkpoint
        state_dict = {key.replace("module.", "", 1): value for key, value in state_dict.items()}
        if "classifier.4.weight" in state_dict:
            hidden_features = state_dict["classifier.1.weight"].shape[0]
            output_features = state_dict["classifier.4.weight"].shape[0]
            model.classifier = torch.nn.Sequential(
                torch.nn.Dropout(p=0.3),
                torch.nn.Linear(model.classifier[1].in_features, hidden_features),
                torch.nn.ReLU(),
                torch.nn.Dropout(p=0.3),
                torch.nn.Linear(hidden_features, output_features),
            )
        else:
            model.classifier[1] = torch.nn.Linear(model.classifier[1].in_features, len(LABELS))
        model.load_state_dict(state_dict, strict=False)
        model._cafe_labels = checkpoint.get("class_names", LABELS)
    model.eval()
    return model


def analyze_image(image):
    """Composición de color de la hoja: tejido sano, clorosis, necrosis y fondo."""
    small = image.convert("RGB").resize((128, 128))
    counts = {"sano": 0, "clorosis": 0, "necrosis": 0, "otros": 0, "fondo": 0}
    bins = 32
    hist = {"r": [0] * bins, "g": [0] * bins, "b": [0] * bins}
    sum_r = sum_g = sum_b = sum_exg = 0.0
    for r, g, b in small.getdata():
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.12 or v < 0.1:
            counts["fondo"] += 1
            continue
        degrees = h * 360
        if 70 <= degrees < 170 and s > 0.18:
            counts["sano"] += 1
        elif 40 <= degrees < 70 and s > 0.22:
            counts["clorosis"] += 1
        elif (degrees < 40 or degrees >= 330) and s > 0.18 and v < 0.8:
            counts["necrosis"] += 1
        else:
            counts["otros"] += 1
        hist["r"][r * bins // 256] += 1
        hist["g"][g * bins // 256] += 1
        hist["b"][b * bins // 256] += 1
        sum_r += r
        sum_g += g
        sum_b += b
        sum_exg += (2 * g - r - b) / 255
    total = 128 * 128
    leaf = max(total - counts["fondo"], 1)
    return {
        "composicion": {key: round(counts[key] * 100 / leaf, 1) for key in ("sano", "clorosis", "necrosis", "otros")},
        "cobertura_hoja": round(leaf * 100 / total, 1),
        "rgb_medio": [round(sum_r / leaf), round(sum_g / leaf), round(sum_b / leaf)],
        "indice_verdor": round(sum_exg / leaf, 3),
        "histograma": {key: [round(value * 100 / leaf, 2) for value in values] for key, values in hist.items()},
        "calidad": calidad.evaluar(image),
    }


class SinHojaError(Exception):
    """La foto no tiene una hoja que analizar: se le pide otra al usuario en lugar de inventar un diagnóstico."""


MENSAJE_SIN_HOJA = {
    "hoja": "No se detectó una hoja en la foto. Tome la foto de una sola hoja completa, centrada, con buena luz y sobre un "
            "fondo claro, e intente de nuevo.",
    "planta": "No se detectaron hojas en la foto. Acerque la cámara a la rama para que las hojas se vean completas y nítidas, con "
              "buena luz, e intente de nuevo.",
}
# EfficientNet no tiene detector: sólo se rechazan fotos SIN ningún tono de hoja (blanco, gris, cielo, piel...).
# El umbral es bajo a propósito: las hojas con deficiencia de hierro o manganeso son muy pálidas (≈ 2 % en CoLeaf).
TONO_HOJA_MINIMO = 1.0


def tono_de_hoja(analisis):
    """% de la foto con tonos de hoja (sano + clorosis + necrosis) según `analyze_image`."""
    c = analisis.get("composicion", {})
    return analisis.get("cobertura_hoja", 0) * (c.get("sano", 0) + c.get("clorosis", 0) + c.get("necrosis", 0)) / 100


def v4_disponible():
    """True si están los pesos de v4 y las librerías ultralytics y opencv."""
    carpeta = settings.MODEL_V4_DIR
    if not (carpeta / "final_config.json").exists() or not (carpeta / "leaf_detector.pt").exists():
        return False
    return all(importlib.util.find_spec(m) is not None for m in ("ultralytics", "cv2"))


def resolver_modelo(model_key):
    """Clave efectiva: si se pidió v4 y no está disponible, se usa el modelo EfficientNet equivalente."""
    if model_key in V4_MODOS and not v4_disponible():
        return V4_RESPALDO[model_key]
    return model_key if model_key in MODEL_SPECS or model_key in V4_MODOS else "aislada"


@lru_cache(maxsize=1)
def motor_v4():
    from .ia_v4 import MotorV4
    from .seguridad import verificar_modelo
    tta = os.environ.get("CAFE_V4_TTA", "1").strip().lower() not in ("0", "false", "no")
    return MotorV4(settings.MODEL_V4_DIR, tta=tta, verificar=verificar_modelo)


def _severidad_y_riesgo(label, confidence):
    """La severidad NO sale de la confianza del modelo: Cenicafé la juzga en campo por la frecuencia de los síntomas en el
    lote (LIB2022 Tabla 56). Queda «sin evaluar» hasta que el productor responde la verificación de campo."""
    from .cenicafe import SIN_EVALUAR
    return ("No aplica" if label == "healthy" else SIN_EVALUAR), ""


def _classify_v4(image_file, model_key):
    import numpy as np
    from PIL import ImageOps
    image = ImageOps.exif_transpose(Image.open(image_file)).convert("RGB")
    resultado = motor_v4().analizar(np.asarray(image), V4_MODOS[model_key])
    if resultado.get("sin_hoja"):
        raise SinHojaError(MENSAJE_SIN_HOJA[V4_MODOS[model_key]])
    probs = resultado["probs"]
    orden = sorted(probs, key=probs.get, reverse=True)
    label, second_label = orden[0], orden[1]
    confidence = round(probs[label] * 100, 2)
    severity, risk = _severidad_y_riesgo(label, confidence)
    motor = motor_v4()
    nivel = "alta" if probs[label] >= motor.t_alta else "media" if probs[label] >= motor.t_media else "baja"
    return {
        "deficiencia": DISPLAY_LABELS.get(label, label),
        "plan_accion": PLANS[label],
        "causa_probable": CAUSES[label],
        "tiempo_recuperacion": "",
        "cronograma": build_timeline(label),
        "confianza": confidence,
        "segunda_opcion": DISPLAY_LABELS.get(second_label, second_label),
        "severidad": severity,
        "nivel_riesgo": risk,
        "probabilidades": {k: round(v * 100, 3) for k, v in probs.items()},
        "analisis_imagen": analyze_image(image),
        "tiempo_inferencia_ms": resultado["tiempo_ms"],
        "nivel_confianza": nivel,
        "detalle_ia": {
            "version": "v4", "modo": resultado["modo"], "ancho": resultado["ancho"], "alto": resultado["alto"],
            "dispositivo": resultado["dispositivo"], "tta": resultado["tta"],
            "hojas": [{
                "caja": h["caja"], "clase": DISPLAY_LABELS.get(h["clase"], h["clase"]), "prob": round(h["prob"] * 100, 1),
                "nivel": h["nivel"],
                # posición en % para dibujar la caja sobre la foto
                "x": round(h["caja"][0] * 100 / resultado["ancho"], 2), "y": round(h["caja"][1] * 100 / resultado["alto"], 2),
                "w": round((h["caja"][2] - h["caja"][0]) * 100 / resultado["ancho"], 2),
                "h": round((h["caja"][3] - h["caja"][1]) * 100 / resultado["alto"], 2),
            } for h in resultado["hojas"]],
        },
    }


def classify_leaf(image_file, model_key="aislada"):
    model_key = resolver_modelo(model_key)
    if model_key in V4_MODOS:
        return _classify_v4(image_file, model_key)
    spec = MODEL_SPECS.get(model_key, MODEL_SPECS["aislada"])
    from PIL import ImageOps
    image = ImageOps.exif_transpose(Image.open(image_file)).convert("RGB")
    analisis = analyze_image(image)
    if tono_de_hoja(analisis) < TONO_HOJA_MINIMO:
        raise SinHojaError(MENSAJE_SIN_HOJA["planta" if model_key == "campo" else "hoja"])
    preprocess = transforms.Compose([
        transforms.Resize((spec["size"], spec["size"])),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    started = time.perf_counter()
    with torch.inference_mode():
        model = get_model(model_key)
        labels = getattr(model, "_cafe_labels", LABELS)
        prediction = model(preprocess(image).unsqueeze(0))
        probabilities = torch.softmax(prediction, dim=1)[0]
        values, indices = torch.topk(probabilities, 2)
        index = int(indices[0].item())
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    label = labels[index]
    second_label = labels[int(indices[1].item())]
    confidence = round(float(values[0].item()) * 100, 2)
    severity, risk = _severidad_y_riesgo(label, confidence)
    return {
        "deficiencia": DISPLAY_LABELS.get(label, label),
        "plan_accion": PLANS[label],
        "causa_probable": CAUSES[label],
        "tiempo_recuperacion": "",
        "cronograma": build_timeline(label),
        "confianza": confidence,
        "segunda_opcion": DISPLAY_LABELS.get(second_label, second_label),
        "severidad": severity,
        "nivel_riesgo": risk,
        "probabilidades": {labels[i]: round(float(p) * 100, 3) for i, p in enumerate(probabilities.tolist())},
        "analisis_imagen": analisis,
        "tiempo_inferencia_ms": elapsed_ms,
    }


def prediction_metrics(probabilities):
    """Métricas de certeza derivadas del vector completo de probabilidades."""
    values = sorted((p / 100 for p in probabilities.values()), reverse=True)
    if not values:
        return {}
    entropy = -sum(p * math.log(p) for p in values if p > 0)
    certainty = 1 - entropy / math.log(len(values)) if len(values) > 1 else 1
    margin = values[0] - (values[1] if len(values) > 1 else 0)
    return {
        "certeza": round(certainty * 100, 1),
        "margen": round(margin * 100, 1),
        "entropia": round(entropy, 3),
        "clases_relevantes": sum(1 for p in values if p >= 0.05),
    }


MAX_HOJAS_MUESTRA = 5


def combinar(resultados, model_key):
    """Diagnóstico de una muestra de varias hojas del mismo lote: media geométrica de sus distribuciones.

    Es el mismo método que el motor v4 usa con las hojas de una mata (ia_v4.media_geometrica). En la simulación por planta
    del entrenamiento (C:/cafe_ai/v4/reports/plant_level_sim.csv) la exactitud macro pasa de 74,6 % con 1 hoja a 90,9 % con
    5, aunque la deficiencia de magnesio no mejora. El primer resultado es la hoja principal (foto, composición de color y
    cajas del detector)."""
    if len(resultados) == 1:
        return resultados[0]
    from .ia_v4 import media_geometrica
    claves = list(resultados[0]["probabilidades"])
    agregado = media_geometrica([[r["probabilidades"].get(c, 0) / 100 for c in claves] for r in resultados])
    probs = {c: float(p) for c, p in zip(claves, agregado)}
    orden = sorted(probs, key=probs.get, reverse=True)
    label, second = orden[0], orden[1]
    combinado = dict(resultados[0])
    combinado.update({
        "deficiencia": DISPLAY_LABELS.get(label, label), "plan_accion": PLANS[label], "causa_probable": CAUSES[label],
        "cronograma": build_timeline(label), "confianza": round(probs[label] * 100, 2),
        "segunda_opcion": DISPLAY_LABELS.get(second, second),
        "severidad": _severidad_y_riesgo(label, 0)[0],
        "probabilidades": {c: round(p * 100, 3) for c, p in probs.items()},
        "tiempo_inferencia_ms": sum(r.get("tiempo_inferencia_ms") or 0 for r in resultados),
    })
    if resolver_modelo(model_key) in V4_MODOS:
        motor = motor_v4()
        combinado["nivel_confianza"] = "alta" if probs[label] >= motor.t_alta else "media" if probs[label] >= motor.t_media else "baja"
    detalle = dict(combinado.get("detalle_ia") or {})
    detalle["muestra"] = {
        "n": len(resultados), "metodo": "media geométrica",
        "coinciden": sum(1 for r in resultados if r["deficiencia"] == combinado["deficiencia"]),
        "hojas": [{"deficiencia": r["deficiencia"], "confianza": r["confianza"]} for r in resultados],
    }
    combinado["detalle_ia"] = detalle
    return combinado

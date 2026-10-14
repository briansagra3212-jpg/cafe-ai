"""Trazabilidad de cada diagnóstico: evidencia de que el resultado lo calculó el modelo de IA con ESA foto.

Se guarda al analizar la imagen: huella SHA-256 de la foto, modelo y huella de cada archivo de pesos (modelos.sha256),
dispositivo, tiempo de inferencia, fecha y versiones de las librerías. Con la misma foto y los mismos pesos, el modelo
devuelve las mismas probabilidades: cualquiera puede repetir el cálculo con `python manage.py probar_v4 <foto>`.
"""
import hashlib
import importlib.metadata
from pathlib import Path

from django.conf import settings
from django.utils import timezone

MODELOS = {
    "v4_hoja": {
        "nombre": "IA v4 · detector YOLO11m + ensamble de 5 clasificadores YOLO11m-cls",
        "tipo": "Redes neuronales convolucionales (CNN) de la familia YOLO11 (Ultralytics), entrenadas por transferencia",
        "entrada": "Hoja recortada por el detector y llevada a 448 × 448 px; 8 vistas (giros y espejos) por modelo",
        "salida": "Probabilidad de 9 clases (8 deficiencias + hoja sana); promedio de 5 modelos × 8 vistas",
        "pesos": ["leaf_detector.pt", "s1_f0.pt", "s1_f1.pt", "s1_f2.pt", "s1_f3.pt", "s1_f4.pt"],
    },
    "aislada": {
        "nombre": "EfficientNet-B0 (respaldo, hoja aislada)",
        "tipo": "Red neuronal convolucional EfficientNet-B0 (PyTorch / torchvision), entrenada por transferencia",
        "entrada": "Foto completa redimensionada a 224 × 224 px y normalizada (media y desviación de ImageNet)",
        "salida": "Probabilidad de 9 clases con la función softmax",
        "pesos": ["cafe_ai_efficientnet_b0_v3_best.pth"],
    },
    "campo": {
        "nombre": "EfficientNet-B2 (respaldo, hoja en campo)",
        "tipo": "Red neuronal convolucional EfficientNet-B2 (PyTorch / torchvision), entrenada por transferencia",
        "entrada": "Foto completa redimensionada a 260 × 260 px y normalizada (media y desviación de ImageNet)",
        "salida": "Probabilidad de 9 clases con la función softmax",
        "pesos": ["cafe_ai_efficientnet_b2_campo_pro_best.pth"],
    },
}
MODELOS["v4_planta"] = dict(MODELOS["v4_hoja"], entrada="Cada hoja detectada en la foto de la planta, recortada a 448 × 448 px; "
                                                        "el diagnóstico de la planta es la media geométrica de sus hojas")


def huellas_registradas():
    """{archivo: sha256} según modelos.sha256 (la misma lista que verifica cada peso antes de cargarlo)."""
    lista = Path(settings.BASE_DIR) / "modelos.sha256"
    huellas = {}
    if lista.exists():
        for linea in lista.read_text(encoding="utf-8").splitlines():
            partes = linea.split()
            if len(partes) == 2:
                huellas[partes[1].lstrip("*")] = partes[0].lower()
    return huellas


def sha256_archivo(archivo):
    h = hashlib.sha256()
    archivo.seek(0)
    for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
        h.update(bloque)
    archivo.seek(0)
    return h.hexdigest()


def _version(paquete):
    try:
        return importlib.metadata.version(paquete)
    except importlib.metadata.PackageNotFoundError:
        return None


def describir(modelo):
    info = MODELOS.get(modelo, MODELOS["aislada"])
    huellas = huellas_registradas()
    return {**info, "clave": modelo, "pesos": [{"archivo": p, "sha256": huellas.get(p)} for p in info["pesos"]]}


def registrar(archivo, modelo, resultado):
    """Trazabilidad que se guarda con el diagnóstico en la base de datos."""
    from PIL import Image
    archivo.seek(0)
    with Image.open(archivo) as img:
        ancho, alto, formato = img.width, img.height, img.format
    detalle = resultado.get("detalle_ia") or {}
    return {
        "imagen_sha256": sha256_archivo(archivo), "imagen_bytes": getattr(archivo, "size", None),
        "imagen_px": [ancho, alto], "imagen_formato": formato,
        "modelo": modelo, "pesos": describir(modelo)["pesos"],
        "dispositivo": detalle.get("dispositivo", "CPU"), "tta": detalle.get("tta", False),
        "tiempo_inferencia_ms": resultado.get("tiempo_inferencia_ms"),
        "hojas_detectadas": len(detalle["hojas"]) if "hojas" in detalle else None,
        "fecha_hora": timezone.now().isoformat(timespec="seconds"),
        "librerias": {p: _version(p) for p in ("torch", "torchvision", "ultralytics", "django")},
    }


def para_mostrar(diagnostico):
    """Trazabilidad guardada; para diagnósticos anteriores se reconstruye la parte verificable (foto y pesos)."""
    datos = dict(diagnostico.trazabilidad or {})
    if not datos.get("imagen_sha256") and diagnostico.foto:
        try:
            with diagnostico.foto.open("rb") as f:
                datos["imagen_sha256"] = sha256_archivo(f)
            datos["reconstruida"] = True
        except OSError:
            pass
    datos.setdefault("modelo", diagnostico.modelo)
    datos.setdefault("tiempo_inferencia_ms", diagnostico.tiempo_inferencia_ms)
    datos["descripcion"] = describir(datos["modelo"])
    if not datos.get("pesos"):
        datos["pesos"] = datos["descripcion"]["pesos"]
    probs = diagnostico.probabilidades or {}
    datos["suma_probabilidades"] = round(sum(probs.values()), 2) if probs else None
    return datos

"""Calidad de la foto antes de confiar en el diagnóstico: nitidez, iluminación y reflejos.

Las métricas se calculan sobre la imagen en escala de grises reducida a 512 px de lado mayor, para que no dependan de la
resolución de la cámara. static/js/upload.js repite el mismo cálculo en el navegador para avisar antes de enviar la foto.
"""
import numpy as np
from PIL import Image

LADO = 512
# Umbrales calibrados con las fotos de la partición bloqueada (nítidas) y sus versiones desenfocadas y oscurecidas
# (ver tests_mejoras.CalidadFotoTest). Mismos valores en upload.js.
NITIDEZ_MIN = 12.0      # varianza del laplaciano (nítidas: 25–344; desenfocadas: ≤ 9)
BRILLO_MIN = 60.0       # media de gris (0–255)
BRILLO_MAX = 235.0
REFLEJOS_MAX = 12.0     # % de píxeles quemados (≥ 250) dentro de la hoja y el fondo


def gris_reducido(imagen):
    img = imagen.convert("L")
    escala = LADO / max(img.size)
    if escala < 1:
        img = img.resize((max(1, round(img.width * escala)), max(1, round(img.height * escala))), Image.BILINEAR)
    return np.asarray(img, dtype=np.float32)


def evaluar(imagen):
    """Devuelve las métricas y la lista de avisos (vacía si la foto es adecuada)."""
    g = gris_reducido(imagen)
    lap = (g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1])
    nitidez = float(lap.var()) if lap.size else 0.0
    brillo = float(g.mean())
    reflejos = float((g >= 250).mean() * 100)
    avisos = []
    if nitidez < NITIDEZ_MIN:
        avisos.append({"clave": "borrosa", "texto": "La foto se ve borrosa: enfoque la hoja y mantenga quieto el teléfono."})
    if brillo < BRILLO_MIN:
        avisos.append({"clave": "oscura", "texto": "La foto está oscura: tómela con luz natural, sin sombra sobre la hoja."})
    elif brillo > BRILLO_MAX:
        avisos.append({"clave": "clara", "texto": "La foto está sobreexpuesta: evite el sol directo o el flash."})
    if reflejos > REFLEJOS_MAX and brillo <= BRILLO_MAX:
        avisos.append({"clave": "reflejos", "texto": "Hay reflejos fuertes: incline un poco la hoja o busque sombra uniforme."})
    return {"nitidez": round(nitidez, 1), "brillo": round(brillo, 1), "reflejos": round(reflejos, 1),
            "adecuada": not avisos, "avisos": avisos}

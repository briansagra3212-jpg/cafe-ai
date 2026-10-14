"""Evidencia del modelo de IA en PDF (anexo para el documento): mismas cifras y figuras que la página «Modelo de IA»."""
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .reporte import AZUL, FONDO, GRIS, LINEA, _t


def _n(valor, decimales=1):
    if valor is None:
        return "-"
    return f"{valor:,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def generar(e, v4_activo):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    estilos = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=estilos["Normal"], fontName="Helvetica", fontSize=9, leading=12)
    peque = ParagraphStyle("peque", parent=base, fontSize=7.5, leading=10, textColor=colors.HexColor(GRIS))
    h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15,
                        textColor=colors.HexColor(AZUL), spaceBefore=12, spaceAfter=5)
    eyebrow = ParagraphStyle("eyebrow", parent=peque, fontName="Helvetica-Bold", textColor=colors.HexColor(AZUL))
    figuras = Path(settings.BASE_DIR) / "static" / "img" / "modelo"

    def P(texto, estilo=base):
        return Paragraph(_t(texto), estilo)

    def tabla(filas, anchos, resaltar=None):
        t = Table([[c if hasattr(c, "wrap") else P(c) for c in fila] for fila in filas], colWidths=anchos, repeatRows=1)
        estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINEA)),
                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(FONDO))]
        if resaltar is not None:
            estilo.append(("BACKGROUND", (0, resaltar), (-1, resaltar), colors.HexColor("#edf5ff")))
        t.setStyle(TableStyle(estilo))
        return t

    def figura(nombre, ancho_fig, pie, titulo=None):
        """Figura con su pie (y el título de sección que la precede) sin partirse entre páginas."""
        ruta = figuras / nombre
        antes = [P(titulo, h2)] if titulo else []
        if not ruta.exists():
            return antes
        return [KeepTogether(antes + [Image(str(ruta), width=ancho_fig, height=ancho_fig, kind="proportional"), P(pie, peque)])]

    ancho = letter[0] - 3.4 * cm
    lk, cv = e["bloqueado"], e["validacion_cruzada"]
    h = [P("CAFÉ AI · EVIDENCIA TÉCNICA DEL MODELO DE IA", eyebrow), P("Modelo de IA: entrenamiento y evaluación", h1),
         P(f"Generado el {timezone.localtime():%d/%m/%Y %H:%M} a partir de los archivos del entrenamiento "
           f"({e.get('origen', '')}) · métricas calculadas el {e.get('generado', '')[:10]}", peque), Spacer(1, 8)]

    h.append(tabla([
        ["Exactitud (prueba bloqueada)", "Exactitud en deficiencias", "Sensibilidad media", "Especificidad media"],
        [f"<b>{_n(lk['exactitud'])} %</b> (IC 95 % {_n(lk['ic95'][0])}-{_n(lk['ic95'][1])} %)", f"<b>{_n(lk['exactitud_deficiencias'])} %</b>",
         f"<b>{_n(lk['sensibilidad_macro'])} %</b>", f"<b>{_n(lk['especificidad_macro'])} %</b>"],
        [f"{lk['n']} hojas nunca vistas", f"{lk['n_deficiencias']} hojas con deficiencia", "Promedio de 9 clases", "Promedio de 9 clases"],
    ], [ancho / 4] * 4))
    h.append(Spacer(1, 4))
    h.append(P(f"<b>Objetivo específico (b), exactitud mínima del 75 %:</b> se cumple en la prueba bloqueada ({_n(lk['exactitud'])} % en 9 "
               f"clases; {_n(lk['exactitud_deficiencias'])} % en las 8 deficiencias). Validación cruzada: {_n(cv['exactitud'])} % y "
               f"{_n(cv['exactitud_deficiencias'])} %."))

    h.append(P("1. Algoritmo", h2))
    h.append(P("<b>IA v4:</b> detector de hojas YOLO11m (832 px) y ensamble de 5 clasificadores convolucionales YOLO11m-cls (448 px), "
               "uno por partición de la validación cruzada, cada uno con 8 vistas (giros y espejos). La capa softmax entrega la "
               "probabilidad de 9 clases; se promedian las 40 salidas. Con varias hojas, el diagnóstico es la media geométrica de sus "
               "probabilidades. <b>Respaldo:</b> EfficientNet-B0 (224 px) y B2 (260 px) cuando IA v4 no está disponible. "
               f"Modelo activo al generar este documento: {'IA v4' if v4_activo else 'EfficientNet (respaldo)'}."))
    h.append(P("Clases: " + ", ".join(f"{c['nombre']} ({c['corto']})" for c in e["dataset"]) + ". Azufre y zinc no se diagnostican "
               "(no hay imágenes etiquetadas).", peque))

    h.append(P("2. Datos y división", h2))
    h.append(P("Fuentes: CoLeaf-DB (doi 10.17632/brfgw46wzb.1) para las 8 deficiencias y CoffeeLeaf-CO para hojas sanas. Las fotos de "
               "una misma hoja se agruparon (SIFT + RANSAC) y se usó StratifiedGroupKFold de 6 particiones: 0-4 validación cruzada, "
               "5 prueba bloqueada evaluada una sola vez."))
    filas = [["Clase", "Fuente", "Hojas", "Entrenamiento*", "Validación*", "Prueba"]]
    filas += [[f"{d['corto']} {d['nombre']}", d["fuente"], d["hojas"], d["entrenamiento"], d["validacion"], d["prueba"]] for d in e["dataset"]]
    filas.append(["<b>Total</b>", "", f"<b>{e['total_hojas']}</b>", "", "", f"<b>{sum(d['prueba'] for d in e['dataset'])}</b>"])
    h.append(tabla([[str(c) for c in f] for f in filas], [ancho * w for w in (0.22, 0.28, 0.1, 0.15, 0.13, 0.12)]))
    h.append(P("* Promedio por modelo (4 particiones para entrenar y 1 para validar). Cifras en hojas físicas.", peque))
    h += figura("dataset.png", ancho * 0.8, "Hojas por clase y partición.")

    h.append(P("3. Entrenamiento", h2))
    h.append(P(f"YOLO11m-cls, AdamW (tasa 5e-4), 15 épocas por modelo; detector {e['detector']['epocas']} épocas; GPU NVIDIA RTX 4080 Super. "
               "Se evalúa el último punto de control (sin elegir época con la prueba). Exactitud final de validación por modelo: "
               + " · ".join(f"{_n(c['exactitud_final'])} %" for c in e["curvas"]) + "."))
    h += figura("curvas_entrenamiento.png", ancho, "Pérdida y exactitud de validación por época de los 5 clasificadores.")

    h += figura("matriz_bloqueado.png", ancho * 0.62, f"Matriz de confusión, prueba bloqueada ({lk['n']} hojas).", "4. Evaluación")
    filas = [["Clase", "n", "Sensibilidad", "Especificidad", "Precisión", "F1"]]
    filas += [[f"{c['corto']} {c['nombre']}", c["n"], f"{_n(c['sensibilidad'])} %", f"{_n(c['especificidad'])} %",
               f"{_n(c['precision'])} %", f"{_n(c['f1'])} %"] for c in lk["por_clase"]]
    filas.append(["<b>Promedio (macro)</b>", lk["n"], f"<b>{_n(lk['sensibilidad_macro'])} %</b>", f"<b>{_n(lk['especificidad_macro'])} %</b>",
                  "", f"<b>{_n(lk['f1_macro'])} %</b>"])
    h.append(tabla([[str(c) for c in f] for f in filas], [ancho * w for w in (0.3, 0.1, 0.15, 0.15, 0.15, 0.15)]))
    d = e["detector"]
    h.append(P(f"Detector de hojas: precisión {_n(d['precision'])} %, recall {_n(d['recall'])} %, mAP50 {_n(d['map50'])} %, "
               f"mAP50-95 {_n(d['map50_95'])} %.", peque))
    h += figura("matriz_validacion.png", ancho * 0.62, f"Matriz de confusión, validación cruzada ({cv['n']} hojas).")

    if e.get("comparacion"):
        h.append(P("5. Comparación con versiones anteriores", h2))
        filas = [["Versión", "Entrada", "Parámetros", "Evaluación", "Exactitud", "F1 macro"]]
        filas += [[f"<b>{m['nombre']}</b>" + ("" if m["valida"] else " (cifra inflada)"), m["entrada"], m["parametros"] or "-",
                   m["evaluacion"], f"{_n(m['exactitud'])} %", f"{_n(m['f1_macro'])} %"] for m in e["comparacion"]]
        h.append(tabla(filas, [ancho * w for w in (0.2, 0.17, 0.17, 0.26, 0.1, 0.1)],
                       resaltar=next((i + 1 for i, m in enumerate(e["comparacion"]) if m["valida"]), None)))
        for m in e["comparacion"]:
            h.append(P(f"<b>{m['nombre']}:</b> {m['nota']} ({m['fuente']})", peque))

    if e.get("prueba_imagenes_nuevas"):
        h.append(P("6. Prueba con imágenes nuevas", h2))
        h.append(P(f"Fotos de la partición bloqueada procesadas por el modelo instalado en la aplicación: {e['aciertos_prueba']} de "
                   f"{len(e['prueba_imagenes_nuevas'])} aciertos."))
        filas = [["Imagen", "Clase real", "Diagnóstico", "Confianza", "Resultado"]]
        filas += [[p["imagen"], p["real"], p["diagnostico"], f"{_n(p['confianza'])} %", "Acierto" if p["acierto"] else "Error"]
                  for p in e["prueba_imagenes_nuevas"]]
        h.append(tabla(filas, [ancho * w for w in (0.24, 0.16, 0.3, 0.14, 0.16)]))

    h.append(P("7. Limitaciones", h2))
    for texto in ("Magnesio y manganeso son las clases con menor sensibilidad.",
                  "Las deficiencias provienen de hojas fotografiadas sobre fondo claro; el desempeño en campo no está verificado.",
                  "El modelo no identifica enfermedades (roya, minador, broca).",
                  f"La prueba bloqueada tiene {lk['n_deficiencias']} hojas con deficiencia: intervalos de confianza de unos ± 8 puntos."):
        h.append(P("- " + texto))
    h.append(Spacer(1, 6))
    h.append(P("Las sugerencias de fertilización de la aplicación son recomendaciones orientativas basadas en Cenicafé; deben "
               "confirmarse con el análisis de suelo y un ingeniero agrónomo.", peque))

    buf = BytesIO()

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(GRIS))
        canvas.drawString(1.7 * cm, 1.1 * cm, _t("Café AI · Evidencia técnica del modelo de IA"))
        canvas.drawRightString(letter[0] - 1.7 * cm, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(buf, pagesize=letter, leftMargin=1.7 * cm, rightMargin=1.7 * cm, topMargin=1.6 * cm, bottomMargin=1.8 * cm,
                      title="Evidencia del modelo de IA - Café AI", author="Café AI").build(h, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()

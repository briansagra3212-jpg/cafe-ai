"""Reporte PDF profesional del diagnóstico y su plan de manejo (reportlab / platypus)."""
from io import BytesIO

from django.utils import timezone

from . import agronomia
from .inference import DISPLAY_LABELS, prediction_metrics

AZUL = "#0f62fe"
GRIS = "#6f6f6f"
LINEA = "#c6c6c6"
FONDO = "#f4f4f4"

_REEMPLAZOS = {"₂": "2", "₃": "3", "₅": "5", "≈": "~", "≥": ">=", "≤": "<=", "–": "-", "—": "-", "→": "->", "★": "*",
               "✓": "OK", "↺": "", "↗": "", "↘": "", "×": "x"}


def _t(texto):
    """Helvetica solo cubre Latin-1: sustituye los símbolos que no puede dibujar."""
    texto = str(texto if texto is not None else "")
    for a, b in _REEMPLAZOS.items():
        texto = texto.replace(a, b)
    return texto.encode("latin-1", "replace").decode("latin-1")


def _pesos(valor):
    return "$" + f"{round(valor or 0):,}".replace(",", ".")


def generar(diagnostico):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    agronomia.textos_vigentes(diagnostico)
    plan = agronomia.plan(diagnostico, inicio=agronomia.inicio_de(diagnostico))
    num = agronomia.fmt
    estilos = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=estilos["Normal"], fontName="Helvetica", fontSize=9, leading=12)
    peque = ParagraphStyle("peque", parent=base, fontSize=7.5, leading=10, textColor=colors.HexColor(GRIS))
    h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15,
                        textColor=colors.HexColor(AZUL), spaceBefore=12, spaceAfter=5)
    eyebrow = ParagraphStyle("eyebrow", parent=peque, fontName="Helvetica-Bold", textColor=colors.HexColor(AZUL))
    derecha = ParagraphStyle("derecha", parent=base, alignment=TA_RIGHT)

    def P(texto, estilo=base):
        return Paragraph(_t(texto), estilo)

    def tabla(filas, anchos, cabecera=True, resaltar=None):
        datos = [[c if hasattr(c, "wrap") else P(c) for c in fila] for fila in filas]
        t = Table(datos, colWidths=anchos, repeatRows=1 if cabecera else 0)
        estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINEA)),
                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if cabecera:
            estilo += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(FONDO))]
        if resaltar is not None:
            estilo += [("BACKGROUND", (0, resaltar), (-1, resaltar), colors.HexColor("#edf5ff"))]
        t.setStyle(TableStyle(estilo))
        return t

    ancho = letter[0] - 3.4 * cm
    historia = []

    # Encabezado
    finca = diagnostico.finca
    lugar = f"{finca.nombre}" + (f" · {diagnostico.lote.etiqueta} (L{diagnostico.lote.numero})" if diagnostico.lote else "") \
        if finca else "Sin finca asociada"
    cabecera = [P("CAFÉ AI · REPORTE DE DIAGNÓSTICO NUTRICIONAL", eyebrow), P(diagnostico.titulo, h1),
                P(f"{lugar} · Analizado el {timezone.localtime(diagnostico.creado_en):%d/%m/%Y %H:%M} · Estado: {diagnostico.estado_nombre}", peque)]
    if diagnostico.foto:
        try:
            foto = Image(diagnostico.foto.path, width=3.6 * cm, height=3.6 * cm, kind="proportional")
            historia.append(Table([[cabecera, foto]], colWidths=[ancho - 4 * cm, 4 * cm],
                                  style=[("VALIGN", (0, 0), (-1, -1), "TOP")]))
        except Exception:
            historia += cabecera
    else:
        historia += cabecera

    # Resultado
    historia.append(P("1. Resultado del análisis", h2))
    metricas = prediction_metrics(diagnostico.probabilidades or {})
    historia.append(tabla([
        ["Diagnóstico", "Confianza", "Severidad (Cenicafé)", "Prioridad", "Certeza del modelo", "Otra posibilidad"],
        [f"<b>{diagnostico.deficiencia}</b>", f"{num(float(diagnostico.confianza))} %", plan["severidad"]["nivel"],
         plan["prioridad"]["nivel"], f"{num(metricas['certeza'])} %" if metricas else "-", diagnostico.segunda_opcion or "-"],
    ], [ancho * w for w in (0.26, 0.13, 0.13, 0.12, 0.18, 0.18)]))
    probs = sorted((diagnostico.probabilidades or {}).items(), key=lambda kv: kv[1], reverse=True)[:4]
    if probs:
        historia.append(Spacer(1, 6))
        historia.append(P("Probabilidades principales: " + " · ".join(
            f"{DISPLAY_LABELS.get(k, k)} {num(round(v, 1))} %" for k, v in probs), peque))
    historia.append(Spacer(1, 4))
    historia.append(P(f"<b>Modelo de IA.</b> {diagnostico.get_modelo_display()}"
                      + (f" · nivel de confianza <b>{diagnostico.get_nivel_confianza_display().lower()}</b>"
                         if diagnostico.nivel_confianza else "")
                      + (f" · {len(diagnostico.detalle_ia.get('hojas', []))} hojas analizadas"
                         if diagnostico.es_v4 and diagnostico.detalle_ia.get("modo") == "planta" else ""), peque))
    historia.append(Spacer(1, 4))
    historia.append(P(f"<b>Causa probable.</b> {diagnostico.causa_probable}"))

    # Prioridad y contexto
    ctx, pr = plan["contexto"], plan["prioridad"]
    historia.append(P("2. Prioridad y área de trabajo", h2))
    historia.append(tabla([
        ["Prioridad", "Área a tratar", "Plantas", "Etapa", "Costo estimado"],
        [f"<b>{pr['nivel']}</b> ({pr['puntaje']}/100)", f"{num(ctx['area_ha'])} ha · {ctx['alcance']}",
         f"{ctx['plantas']:,}".replace(",", ".") + f" ({ctx['densidad']}/ha)", ctx["etapa_nombre"], _pesos(plan["costo_estimado"])],
    ], [ancho * w for w in (0.17, 0.3, 0.19, 0.15, 0.19)]))
    historia.append(Spacer(1, 3))
    historia.append(P("Motivos: " + "; ".join(pr["razones"]), peque))
    if plan["confirmar_primero"]:
        historia.append(P("<b>Atención:</b> confianza baja. Verificar síntomas y tomar muestra de tejido antes de aplicar al suelo.", base))
    if plan["nota_suelo"]:
        historia.append(P(plan["nota_suelo"], base))

    # Opciones de corrección
    historia.append(P("3. Plan de corrección", h2))
    if not plan["opciones"]:
        historia.append(P("No se requiere corrección. Mantener el plan de fertilización de mantenimiento."))
    for n, op in enumerate(plan["opciones"], 1):
        titulo = f"Opción {n} · {op['titulo']}{' (opcional)' if op.get('opcional') else ''} — {op['base']}"
        if op["fracciones"] > 1 and op["tipo"] != "foliar":
            titulo += f" · {op['fracciones']} {'aplicaciones' if op['tipo'] == 'foliar' else 'fracciones'} cada {op['intervalo']} días"
        bloque = [P(f"<b>{titulo}</b>"), P(op["como"], peque), Spacer(1, 3)]
        if op["tipo"] == "foliar":
            filas = [["Producto", "Grado", "Concentración", "g / bomba 20 L", "Bombas", "kg / aplic.", "Total", "Costo"]]
            filas += [[p["nombre"], p["grado"], f"{num(p['concentracion'])} % ({num(p['g_litro'])} g/L)", f"<b>{num(p['g_bomba'])} g</b>",
                       str(p["bombas"]), f"{num(p['kg_aplicacion'])} kg", f"{num(p['total_kg'])} kg", _pesos(p["costo"])]
                      for p in op["productos"]]
            anchos = (0.19, 0.13, 0.16, 0.11, 0.09, 0.1, 0.1, 0.12)
        else:
            filas = [["Producto", "Grado", "kg/ha", "kg en el área", "g/planta", "Total", "Bultos", "Costo"]]
            filas += [[p["nombre"], p["grado"], num(p["kg_ha"]), f"<b>{num(p['kg_area'])} kg</b>", f"{num(p['g_planta'])} g",
                       f"{num(p['total_kg'])} kg", f"{p['bultos']} x {p['bulto_kg']} kg", _pesos(p["costo"])]
                      for p in op["productos"]]
            anchos = (0.22, 0.16, 0.08, 0.13, 0.1, 0.1, 0.1, 0.11)
        bloque.append(tabla(filas, [ancho * w for w in anchos], resaltar=1))
        bloque.append(Spacer(1, 8))
        historia.append(KeepTogether(bloque))

    # Calendario
    historia.append(P("4. Calendario de manejo", h2))
    pasos = diagnostico.cronograma or plan["calendario"]
    historia.append(tabla([["", "Cuándo", "Actividad"]] + [
        ["[x]" if p.get("completado") else "[ ]", p.get("periodo", ""), p.get("accion", "")] for p in pasos
    ], [ancho * 0.06, ancho * 0.22, ancho * 0.72]))

    # Suelo
    suelo = plan["suelo"]
    if suelo:
        historia.append(P(f"5. Análisis de suelo ({suelo['analisis'].fecha:%d/%m/%Y})", h2))
        historia.append(tabla([["Parámetro", "Valor", "Rango medio", "Nivel"]] + [
            [f["nombre"], f"{num(f['valor'])} {f['unidad']}", f["rango"], f["nivel"].capitalize()] for f in suelo["filas"]
        ], [ancho * w for w in (0.35, 0.22, 0.23, 0.2)]))
        if suelo["relaciones"]:
            historia.append(Spacer(1, 4))
            historia.append(P("Relaciones entre bases (guía; Cenicafé no fija niveles críticos): " + " · ".join(
                f"{r['nombre']} {r['valor']} ({r['ideal']})" for r in suelo["relaciones"]), peque))
        if suelo["encalado"]:
            e = suelo["encalado"]
            cantidad = (f"{num(round(e['kg_ha']))} kg/ha" if suelo["etapa"] == "produccion" else f"{e['g_planta']} g por planta")
            historia.append(P(f"<b>Encalado ({e['frecuencia']}):</b> {cantidad} de {agronomia.PRODUCTOS[e['producto']]['nombre']}. "
                              f"{e['motivo']} {e['momento']}"))
            historia.append(P(e["fuente"], peque))
        for a in suelo["alertas"]:
            historia.append(P(f"- {a}", peque))

    # Verificación
    dif = plan["diferencial"]
    if dif["veredicto"]:
        historia.append(P("6. Verificación en campo", h2))
        historia.append(P(dif["veredicto"]["texto"]))

    # Bitácora
    aplicaciones = list(diagnostico.aplicaciones.all())
    if aplicaciones:
        historia.append(P("7. Bitácora de aplicaciones", h2))
        historia.append(tabla([["Fecha", "Tipo", "Producto", "Cantidad", "Costo", "Responsable"]] + [
            [f"{a.fecha:%d/%m/%Y}", a.get_tipo_display(), a.producto, f"{num(float(a.cantidad))} {a.unidad}",
             _pesos(a.costo) if a.costo else "-", a.responsable or "-"] for a in aplicaciones
        ], [ancho * w for w in (0.13, 0.17, 0.25, 0.14, 0.13, 0.18)]))
        historia.append(P(f"Total invertido: {_pesos(sum(a.costo or 0 for a in aplicaciones))}", derecha))

    # Precauciones
    historia.append(P("Precauciones", h2))
    for texto in plan["incompatibilidades"] + plan["precauciones"]:
        historia.append(P(f"- {texto}", peque))
    historia.append(Spacer(1, 10))
    if plan["manejo"]:
        historia.append(P("Manejo", h2))
        for texto in plan["manejo"]:
            historia.append(P(f"- {texto}", peque))
    historia.append(P(plan["aviso"], peque))
    if plan["fuentes"]:
        historia.append(P("Fuentes: " + "; ".join(f"{f['corto']} ({f['autor']}{', ' + str(f['anio']) if f['anio'] else ''})"
                                                  for f in plan["fuentes"]), peque))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(GRIS))
        canvas.drawString(1.7 * cm, 1.1 * cm, _t(f"Café AI · Generado el {timezone.localtime():%d/%m/%Y %H:%M}"))
        canvas.drawRightString(letter[0] - 1.7 * cm, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=1.7 * cm, rightMargin=1.7 * cm, topMargin=1.5 * cm,
                            bottomMargin=1.8 * cm, title=_t(f"Diagnóstico {diagnostico.titulo}"), author="Café AI")
    doc.build(historia, onFirstPage=pie, onLaterPages=pie)
    return buffer.getvalue()


def generar_plan(datos):
    """Orden de trabajo del plan nutricional anual (una hoja por aplicación para la cuadrilla)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    num = agronomia.fmt
    finca, plan, eco = datos["finca"], datos["plan"], datos["economia"]
    estilos = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=estilos["Normal"], fontName="Helvetica", fontSize=9, leading=12)
    peque = ParagraphStyle("peque", parent=base, fontSize=7.5, leading=10, textColor=colors.HexColor(GRIS))
    h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15,
                        textColor=colors.HexColor(AZUL), spaceBefore=12, spaceAfter=5)
    grande = ParagraphStyle("grande", parent=base, fontName="Helvetica-Bold", fontSize=12, leading=15)
    eyebrow = ParagraphStyle("eyebrow", parent=peque, fontName="Helvetica-Bold", textColor=colors.HexColor(AZUL))

    def P(texto, estilo=base):
        return Paragraph(_t(texto), estilo)

    def r1(v):
        return num(round(float(v), 1))

    def tabla(filas, anchos, pie=False):
        t = Table([[c if hasattr(c, "wrap") else P(c) for c in fila] for fila in filas], colWidths=anchos, repeatRows=1)
        estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINEA)),
                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(FONDO))]
        if pie:
            estilo.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#defbe6")))
        t.setStyle(TableStyle(estilo))
        return t

    ancho = letter[0] - 3.4 * cm
    h = [P("CAFÉ AI · PLAN NUTRICIONAL ANUAL", eyebrow), P(f"Nutrición de {finca.nombre}", h1),
         P(f"Ciclo {datos['inicio']:%d/%m/%Y} – {datos['fin']:%d/%m/%Y} · {num(float(finca.area_ha))} ha · "
           f"{len(datos['lotes'])} lotes · {finca.get_etapa_display()} · {finca.densidad} plantas/ha · "
           f"sombra {finca.get_sombra_display().split(' · ')[0].lower()}", peque)]
    clima = (f"lluvia real {datos['clima']['periodo']} (Open-Meteo)" if datos["clima"]["fuente"] == "open-meteo"
             else "patrón típico zona cafetera")
    h.append(P(f"Suelo: {datos['con_suelo']} de {len(datos['lotes'])} lotes con análisis · Diagnósticos IA: "
               f"{'activados' if plan.incluir_diagnosticos else 'desactivados'} ({datos['con_diagnostico']} lotes ajustados) · "
               f"Clima: {clima}", peque))

    h.append(P("1. Resumen", h2))
    h.append(tabla([
        ["Inversión del año", "Costo por hectárea", "Peso sobre el ingreso", "Ahorro vs. fórmula comercial"],
        [f"<b>{_pesos(eco['costo_total'])}</b>", _pesos(eco["costo_ha"]),
         f"{num(eco['pct_ingreso'])} % ({num(eco['cargas_equivalentes'])} cargas)" if eco["pct_ingreso"] is not None else "-",
         _pesos(datos["tradicional"]["ahorro_total"]) if datos["tradicional"]["ahorro_total"] > 0 else "-"],
    ], [ancho / 4] * 4))
    for a in datos["alertas"]:
        h.append(P(f"- {a}", peque))

    h.append(P("2. Requerimiento anual y cobertura (kg/ha, promedio de la finca)", h2))
    h.append(tabla([["Nutriente", "Dosis", "Mezcla optimizada", datos["tradicional"]["nombre"]]] + [
        [f"{b['nombre']} ({b['etiqueta']})", f"<b>{r1(b['dosis'])}</b>",
         f"{r1(b['optimo'])} kg ({b['pct_optimo'] if b['pct_optimo'] is not None else '-'} %)",
         f"{r1(b['tradicional'])} kg ({b['pct_tradicional'] if b['pct_tradicional'] is not None else '-'} %)"]
        for b in datos["balance"]
    ], [ancho * w for w in (0.3, 0.16, 0.27, 0.27)]))

    h.append(P("3. Recetas de mezcla (kg de producto por hectárea al año)", h2))
    for rec in datos["recetas"]:
        filas = [["Producto", "Grado", "kg/ha año", "Total del año"]] + [
            [p["nombre"], p["grado"], f"<b>{r1(p['kg_ha'])}</b>", f"{r1(p['kg_total'])} kg"] for p in rec["productos"]]
        h.append(KeepTogether([P(f"<b>Receta {rec['letra']}</b> · {rec['lotes_texto']} · {num(round(rec['area'], 2))} ha · "
                                 f"{_pesos(rec['costo_ha'])}/ha"), Spacer(1, 3),
                               tabla(filas, [ancho * w for w in (0.36, 0.3, 0.16, 0.18)]), Spacer(1, 6)]))

    h.append(P("4. Calendario" + (" según la lluvia de la finca" if datos.get("con_lluvia") else
                                   " (sin datos de lluvia: épocas de Cenicafé para la zona centro, AT424)"), h2))
    meses = datos["meses"]
    h.append(tabla([["Mes"] + [m["mes"] for m in meses],
                    ["mm"] + [str(m["lluvia"]) if m["lluvia"] is not None else "-" for m in meses],
                    ["Plan"] + [" ".join(m["marcas"]) for m in meses]],
                   [ancho * 0.1] + [ancho * 0.075] * 12))

    h.append(P("5. Lista de compras del ciclo", h2))
    h.append(tabla([["Producto", "Cantidad", "Presentación", "Precio/kg", "Costo"]] + [
        [i["nombre"], f"<b>{r1(i['kg'])} kg</b>", f"{i['bultos']} x {i['bulto']} kg", _pesos(i["precio_kg"]), _pesos(i["costo"])]
        for i in datos["compras"]] + [["<b>Total</b>", "", "", "", f"<b>{_pesos(eco['costo_total'])}</b>"]],
        [ancho * w for w in (0.36, 0.16, 0.18, 0.14, 0.16)], pie=True))

    # Órdenes de trabajo: una página por aplicación.
    ordenes = []
    if datos["encalado"]:
        e = datos["encalado"]
        ordenes.append(("Encalado", e["fecha"], "Corregir la acidez. Separar al menos 4 semanas de la urea.",
                        [(g["lotes_texto"], g["area"], [[g["nombre"], num(g["kg_ha"]), f"<b>{r1(g['kg_total'])} kg</b>",
                                                          f"{g['bultos']} x 50 kg", "-"]], None) for g in e["grupos"]]))
    for fr in datos["fracciones"]:
        ordenes.append((f"Fracción {fr['n']} de {len(datos['fracciones'])}", fr["fecha"], fr["motivo"],
                        [(g["lotes_texto"], g["area"], [[p["nombre"], r1(p["kg_ha"]), f"<b>{r1(p['kg_total'])} kg</b>",
                                                          num(p["bultos"]), f"{p['g_arbol']} g"] for p in g["productos"]],
                          (g["mezcla_kg"], g["g_arbol"])) for g in fr["grupos"]]))
    for titulo, fecha, motivo, grupos in ordenes:
        h.append(PageBreak())
        h += [P(f"ORDEN DE TRABAJO · {finca.nombre.upper()}", eyebrow), P(titulo, h1),
              P(f"Fecha programada: <b>{fecha:%d/%m/%Y}</b> · {motivo}"), Spacer(1, 8)]
        for lotes_texto, area, filas, mezcla in grupos:
            total = [["<b>Mezcla total</b>", "", f"<b>{r1(mezcla[0])} kg</b>", "", f"<b>{mezcla[1]} g</b>"]] if mezcla else []
            h.append(KeepTogether([P(f"Lotes {lotes_texto} · {num(round(area, 2))} ha", grande), Spacer(1, 3),
                                   tabla([["Producto", "kg/ha", "Para el área", "Bultos", "Por árbol"]] + filas + total,
                                         [ancho * w for w in (0.36, 0.14, 0.2, 0.14, 0.16)], pie=bool(mezcla)),
                                   Spacer(1, 10)]))
        h += [P("Cómo aplicar", h2),
              P("- Mezclar los productos el mismo día, sobre una lona limpia y seca."),
              P("- Esparcir al voleo en el plato del árbol, sin quitar la hojarasca; en plantas jóvenes, cerca del tallo sin tocarlo."),
              P("- Aplicar con el suelo húmedo en los primeros 5-10 cm y lluvia probable en los próximos dos meses."),
              P("- Usar guantes y tapabocas. Lavar las herramientas al terminar."),
              Spacer(1, 16),
              tabla([["Aplicado el", "Responsable", "Lotes completados", "Observaciones"], ["", "", "", ""]],
                    [ancho * w for w in (0.18, 0.24, 0.24, 0.34)])]

    h.append(PageBreak())
    h.append(P("Dosis por lote (kg/ha al año)", h2))
    h.append(tabla([["Lote", "Receta", "Suelo", "N", "P2O5", "K2O", "MgO", "S", "B", "Costo del año"]] + [
        [f"{r['lote'].codigo} {r['lote'].nombre}", r["receta_letra"],
         {"propio": "Propio", "general": "General"}.get(r["suelo"]["origen"], "Sin análisis"),
         str(round(r["dosis"]["N"])), str(round(r["dosis"]["P2O5"])), str(round(r["dosis"]["K2O"])),
         str(round(r["dosis"]["MgO"])), str(round(r["dosis"]["S"])), r1(r["dosis"]["B"]), _pesos(r["costo_lote"])]
        for r in datos["lotes"]
    ], [ancho * w for w in (0.18, 0.07, 0.11, 0.07, 0.07, 0.07, 0.07, 0.07, 0.07, 0.22)]))
    h.append(Spacer(1, 10))
    h.append(P("Plan orientativo calculado con los criterios técnicos de Cenicafé / FNC (Boletín Técnico 32, Manual del cafetero "
               "2013, Nutrición del café 2022, Avances Técnicos 423, 424, 466 y 478). Confírmalo con un ingeniero agrónomo y "
               "repetir el análisis de suelo cada 2 años.", peque))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(GRIS))
        canvas.drawString(1.7 * cm, 1.1 * cm, _t(f"Café AI · Plan nutricional · Generado el {timezone.localtime():%d/%m/%Y %H:%M}"))
        canvas.drawRightString(letter[0] - 1.7 * cm, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=1.7 * cm, rightMargin=1.7 * cm, topMargin=1.5 * cm,
                            bottomMargin=1.8 * cm, title=_t(f"Plan nutricional {finca.nombre}"), author="Café AI")
    doc.build(h, onFirstPage=pie, onLaterPages=pie)
    return buffer.getvalue()

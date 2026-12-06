"""Informe técnico de asesoría de una finca (PDF): suelo, concordancia hoja–suelo, diagnósticos, recomendaciones y visitas."""
from io import BytesIO

from django.utils import timezone

from . import acceso, agronomo
from .reporte import AZUL, FONDO, GRIS, LINEA, _t

COLOR_NIVEL = {"bajo": "#da1e28", "alto": "#b28600", "medio": "#198038", "adecuado": "#198038"}


def _n(valor, dec=2):
    if valor is None:
        return "-"
    return f"{valor:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def generar(finca, autor):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    estilos = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=estilos["Normal"], fontName="Helvetica", fontSize=9, leading=12)
    peque = ParagraphStyle("peque", parent=base, fontSize=7.5, leading=10, textColor=colors.HexColor(GRIS))
    h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=colors.HexColor(AZUL),
                        spaceBefore=12, spaceAfter=5)
    eyebrow = ParagraphStyle("eyebrow", parent=peque, fontName="Helvetica-Bold", textColor=colors.HexColor(AZUL))

    def P(texto, estilo=base):
        return Paragraph(_t(texto), estilo)

    def tabla(filas, anchos):
        t = Table([[c if hasattr(c, "wrap") else P(str(c)) for c in f] for f in filas], colWidths=anchos, repeatRows=1)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(LINEA)),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(FONDO))]))
        return t

    def nivel(n):
        return f'<font color="{COLOR_NIVEL.get(n, GRIS)}"><b>{n or "-"}</b></font>'

    ancho = letter[0] - 3.4 * cm
    p_autor, p_prod = acceso.perfil(autor), acceso.perfil(finca.usuario)
    hoy = timezone.localdate()
    h = [P("CAFÉ AI · INFORME TÉCNICO DE ASESORÍA", eyebrow), P(finca.nombre, h1),
         P(f"Productor: {p_prod.nombre_visible} · Agrónomo: {p_autor.nombre_visible}"
           + (f" (matrícula {p_autor.matricula})" if p_autor.matricula else "")
           + (f" · {p_autor.entidad}" if p_autor.entidad else "") + f" · Fecha: {hoy:%d/%m/%Y}", peque), Spacer(1, 6)]

    h.append(P("1. Datos de la finca", h2))
    h.append(tabla([["Ubicación", "Área", "Lotes", "Etapa", "Densidad", "Sombra"],
                    [finca.ubicacion or "-", f"{_n(float(finca.area_ha), 1)} ha", finca.lista_lotes.count(), finca.get_etapa_display(),
                     f"{finca.densidad:,} pl/ha".replace(",", "."), finca.get_sombra_display()]],
                   [ancho * w for w in (0.28, 0.1, 0.08, 0.18, 0.14, 0.22)]))

    suelo = agronomo.estado_suelo(finca)
    h.append(P("2. Estado del suelo", h2))
    i = suelo["interpretacion"]
    if i:
        a = i["analisis"]
        h.append(P(f"Último análisis: {a.fecha:%d/%m/%Y}" + (f" · {a.lote.codigo}" if a.lote else " · muestra general")
                   + (f" · {a.laboratorio}" if a.laboratorio else "") + f" · Estado: <b>{suelo['semaforo']['texto']}</b>"
                   + (" · <b>análisis vencido (más de 2 años)</b>" if suelo["semaforo"]["vencido"] else "")))
        filas = [["Parámetro", "Valor", "Rango Cenicafé", "Nivel"]]
        filas += [[f["nombre"] + (" (informativo)" if f["informativo"] else ""), f"{_n(f['valor'])} {f['unidad']}", f["rango"], P(nivel(f["nivel"]))]
                  for f in i["filas"]]
        h.append(tabla(filas, [ancho * w for w in (0.38, 0.22, 0.22, 0.18)]))
        if i["relaciones"]:
            h.append(P("Relaciones entre bases: " + " · ".join(f"{r['nombre']} {r['valor']} ({r['ideal']})" for r in i["relaciones"]), peque))
        if i["encalado"]:
            e = i["encalado"]
            h.append(P(f"<b>Encalado:</b> {e['kg_ha']:,.0f} kg/ha ({e['g_planta']} g por planta). {e['motivo']} {e['calculo']}".replace(",", ".")))
        for texto in i["alertas"]:
            h.append(P("- " + texto))
        series = agronomo.series_suelo(finca)
        con_tendencia = [s for s in series if s["tendencia"]]
        if con_tendencia:
            h.append(P("Evolución entre el primer y el último análisis", ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", spaceBefore=6)))
            h.append(tabla([["Parámetro", "Primero", "Último", "Cambio", "Nivel actual"]] +
                           [[s["nombre"], f"{_n(s['puntos'][0]['valor'])} ({s['puntos'][0]['fecha'][:10]})", f"{_n(s['ultimo'])} ({s['puntos'][-1]['fecha'][:10]})",
                             ("+" if s["tendencia"]["delta"] > 0 else "") + _n(s["tendencia"]["delta"]), P(nivel(s["nivel"]))] for s in con_tendencia],
                           [ancho * w for w in (0.3, 0.2, 0.2, 0.12, 0.18)]))
    else:
        h.append(P("La finca no tiene análisis de suelo registrado. Se recomienda tomar la muestra (5 a 6 submuestras por hectárea, 0-20 cm, "
                   "3 a 4 meses después de la última fertilización, Cenicafé)."))

    concord = agronomo.concordancia(finca)
    h.append(P("3. Deficiencias diagnosticadas y suelo (últimos 6 meses)", h2))
    if concord:
        h.append(tabla([["Deficiencia (IA)", "Lote", "Veces", "Nutriente en el suelo", "Lectura técnica"]] +
                       [[c["nombre"], c["lote"].codigo if c["lote"] else "-", c["veces"],
                         f"{c['campo']}: {_n(c['valor'])} {c['unidad']} ({c['nivel']})" if c["valor"] is not None else f"{c['campo']}: sin dato", c["lectura"]]
                        for c in concord], [ancho * w for w in (0.2, 0.08, 0.08, 0.26, 0.38)]))
    else:
        h.append(P("Sin deficiencias diagnosticadas en el periodo."))

    diags = list(agronomo.diagnosticos_recientes(finca)[:15])
    h.append(P("4. Diagnósticos recientes y validación profesional", h2))
    if diags:
        h.append(tabla([["Fecha", "Lote", "Resultado de la IA", "Confianza", "Validación"]] +
                       [[f"{d.creado_en:%d/%m/%Y}", d.lote.codigo if d.lote else "-", d.deficiencia, f"{_n(float(d.confianza), 1)} %",
                         (d.validacion.get("estado", "").capitalize() + (f": {d.validacion.get('clase_nombre')}" if d.validacion.get("estado") == "corregido" else ""))
                         if d.validacion else "Pendiente"] for d in diags],
                       [ancho * w for w in (0.13, 0.09, 0.34, 0.12, 0.32)]))
    else:
        h.append(P("Sin diagnósticos en los últimos 6 meses."))

    recs = list(finca.recomendaciones.select_related("lote")[:20])
    h.append(P("5. Recomendaciones", h2))
    if recs:
        h.append(tabla([["Recomendación", "Tipo", "Prioridad", "Fecha límite", "Estado"]] +
                       [[f"<b>{r.titulo}</b>" + (f"<br/>{r.detalle[:300]}" if r.detalle else "") + (f"<br/><i>Productor: {r.respuesta[:200]}</i>" if r.respuesta else ""),
                         r.get_tipo_display(), r.get_prioridad_display(), f"{r.fecha_limite:%d/%m/%Y}" if r.fecha_limite else "-",
                         r.get_estado_display() + (" (vencida)" if r.vencida else "")] for r in recs],
                       [ancho * w for w in (0.46, 0.16, 0.1, 0.13, 0.15)]))
    else:
        h.append(P("Sin recomendaciones emitidas."))

    visitas = list(finca.visitas.prefetch_related("lotes")[:8])
    if visitas:
        h.append(P("6. Visitas técnicas", h2))
        for v in visitas:
            lotes = ", ".join(l.codigo for l in v.lotes.all())
            h.append(P(f"<b>{v.fecha:%d/%m/%Y} · {v.objetivo or 'Visita técnica'}</b>" + (f" · {lotes}" if lotes else "")))
            h.append(P(v.observaciones[:900], peque))

    h.append(Spacer(1, 26))
    h.append(Table([[P("_______________________________"), ""], [P(f"{p_autor.nombre_visible}" + (f" · Matrícula {p_autor.matricula}" if p_autor.matricula else ""), peque), ""]],
                   colWidths=[ancho * 0.5, ancho * 0.5]))
    h.append(Spacer(1, 6))
    h.append(P("Rangos e interpretación según Cenicafé (Nutrición del café 2022, Tabla 54; Boletín Técnico 32). Los diagnósticos de hoja son "
               "estimaciones de un modelo de IA validadas por el profesional; las recomendaciones son orientativas.", peque))

    buf = BytesIO()

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor(GRIS))
        canvas.drawString(1.7 * cm, 1.1 * cm, _t(f"Café AI · Informe técnico · {finca.nombre}"))
        canvas.drawRightString(letter[0] - 1.7 * cm, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(buf, pagesize=letter, leftMargin=1.7 * cm, rightMargin=1.7 * cm, topMargin=1.6 * cm, bottomMargin=1.8 * cm,
                      title=_t(f"Informe técnico - {finca.nombre}"), author=_t(p_autor.nombre_visible)).build(h, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()

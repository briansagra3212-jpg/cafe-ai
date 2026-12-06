"""Seguimiento técnico para el agrónomo: estado del suelo, tendencias, concordancia hoja–suelo y cartera de fincas.

Todas las cifras de referencia vienen de cenicafe.py (rangos de LIB2022 Tabla 54, vigencia del análisis, aluminio);
aquí solo se agregan y se cruzan los datos que ya registran el productor y la IA.
"""
from collections import Counter, defaultdict
from datetime import timedelta

from django.utils import timezone

from . import agronomia, cenicafe
from .inference import DISPLAY_LABELS
from .models import DiagnosticoHoja

VIGENCIA_DIAS = 730          # Cenicafé: el análisis de suelo vale por unos 2 años (ver nutricion.py)
VENTANA_DIAS = 180           # diagnósticos recientes que se cruzan con el suelo
PARAMETROS = ["ph", "materia_organica", "fosforo", "potasio", "calcio", "magnesio", "aluminio", "azufre"]
NUTRIENTE_DE = {r[5]: r[0] for r in cenicafe.RANGOS_SUELO if r[5]}   # clase de la IA → campo del análisis
NOMBRE_CORTO = {"nitrogen-N": "N", "phosphorus-P": "P", "potassium-K": "K", "calcium-Ca": "Ca", "magnesium-Mg": "Mg",
                "iron-Fe": "Fe", "manganese-Mn": "Mn", "boron-B": "B", "healthy": "Sana"}


def _f(valor):
    return float(valor) if valor is not None else None


# ---------------------------------------------------------------------------------------------- suelo
def ultimos_analisis(finca):
    """Último análisis de cada lote (y el general de la finca, lote vacío)."""
    ultimos = {}
    for a in finca.analisis_suelo.select_related("lote").order_by("-fecha", "-creado_en"):
        ultimos.setdefault(a.lote_id, a)
    return ultimos


def semaforo(interpretacion, analisis):
    """verde / amarillo / rojo / gris según los parámetros fuera de rango (sin micronutrientes informativos)."""
    if not interpretacion:
        return {"color": "gris", "texto": "Sin análisis", "problemas": [], "vencido": False}
    problemas = [f for f in interpretacion["filas"] if not f["informativo"] and f["nivel"] in ("bajo", "alto")]
    graves = [f for f in problemas if f["campo"] in ("aluminio", "sat_al") or (f["campo"] == "ph" and f["nivel"] == "bajo")]
    vencido = (timezone.localdate() - analisis.fecha).days > VIGENCIA_DIAS
    color = "rojo" if graves or len(problemas) >= 3 else "amarillo" if problemas else "verde"
    texto = {"verde": "Dentro de los rangos", "amarillo": f"{len(problemas)} parámetro{'s' if len(problemas) != 1 else ''} fuera de rango",
             "rojo": "Requiere corrección"}[color]
    return {"color": color, "texto": texto, "problemas": problemas, "vencido": vencido}


def estado_suelo(finca):
    """Interpretación del análisis más representativo (general o el más reciente) con su semáforo."""
    ultimos = ultimos_analisis(finca)
    if not ultimos:
        return {"analisis": None, "interpretacion": None, "semaforo": semaforo(None, None), "lotes_sin_analisis": finca.lista_lotes.count()}
    analisis = ultimos.get(None) or max(ultimos.values(), key=lambda a: a.fecha)
    interp = agronomia.interpretar_suelo(analisis, finca.etapa, finca.densidad)
    con_lote = {k for k in ultimos if k}
    return {"analisis": analisis, "interpretacion": interp, "semaforo": semaforo(interp, analisis),
            "lotes_sin_analisis": 0 if None in ultimos else finca.lista_lotes.exclude(pk__in=con_lote).count()}


def matriz_lotes(finca):
    """Tabla lote × parámetro con el nivel del último análisis de cada lote (o el general si el lote no tiene)."""
    ultimos = ultimos_analisis(finca)
    general = ultimos.get(None)
    filas = []
    for lote in finca.lista_lotes.all():
        a = ultimos.get(lote.pk) or general
        celdas = []
        for campo in PARAMETROS:
            valor = _f(getattr(a, campo, None)) if a else None
            celdas.append({"campo": campo, "valor": valor, "nivel": cenicafe.nivel_suelo(campo, valor) if valor is not None else None})
        filas.append({"lote": lote, "analisis": a, "propio": bool(a and a.lote_id == lote.pk), "celdas": celdas,
                      "vencido": bool(a and (timezone.localdate() - a.fecha).days > VIGENCIA_DIAS)})
    return {"parametros": [{"campo": c, "nombre": cenicafe.RANGO[c][1], "unidad": cenicafe.RANGO[c][2],
                            "rango": cenicafe.rango_texto(c)} for c in PARAMETROS], "filas": filas}


def series_suelo(finca):
    """Evolución de cada parámetro en el tiempo, con la franja de Cenicafé, para las gráficas de tendencia."""
    analisis = list(finca.analisis_suelo.select_related("lote").order_by("fecha", "creado_en"))
    series = []
    for campo in PARAMETROS + ["cice", "sat_al"]:
        puntos = []
        for a in analisis:
            if campo in ("cice", "sat_al"):
                d = cenicafe.cice_y_saturacion(_f(a.calcio), _f(a.magnesio), _f(a.potasio), _f(a.aluminio))
                valor = d.get(campo) if d else None
            else:
                valor = _f(getattr(a, campo))
            if valor is not None:
                puntos.append({"fecha": a.fecha.isoformat(), "valor": round(valor, 3), "lote": a.lote.codigo if a.lote else "General"})
        if not puntos:
            continue
        if campo == "cice":
            nombre, unidad, bajo, alto = "CICE (Ca+Mg+K+Al)", "cmol/kg", 3.0, 6.0
        elif campo == "sat_al":
            nombre, unidad, bajo, alto = "Saturación de aluminio", "%", None, 30.0
        else:
            _, nombre, unidad, bajo, alto, _ = cenicafe.RANGO[campo]
            if campo == "aluminio":
                bajo = None   # ≤ 1,0 cmol/kg es inocuo: solo importa el límite superior
        tendencia = None
        if len(puntos) >= 2:
            delta = puntos[-1]["valor"] - puntos[0]["valor"]
            tendencia = {"delta": round(delta, 2), "sentido": "sube" if delta > 0 else "baja" if delta < 0 else "igual"}
        ultimo = puntos[-1]["valor"]
        nivel = cenicafe.nivel_suelo(campo, ultimo) if campo in cenicafe.RANGO else (
            "alto" if (alto is not None and ultimo > alto) else "bajo" if (bajo is not None and ultimo < bajo) else "medio")
        series.append({"campo": campo, "nombre": nombre, "unidad": unidad, "bajo": bajo, "alto": alto, "puntos": puntos,
                       "ultimo": ultimo, "nivel": nivel, "tendencia": tendencia})
    return series


# ---------------------------------------------------------------------------------------------- hoja y suelo
def diagnosticos_recientes(finca, dias=VENTANA_DIAS):
    desde = timezone.now() - timedelta(days=dias)
    return finca.diagnosticos.filter(creado_en__gte=desde, demostracion=False).select_related("lote")


def concordancia(finca):
    """Cruza las deficiencias diagnosticadas por la IA con el nivel del nutriente en el suelo del mismo lote."""
    ultimos = ultimos_analisis(finca)
    grupos = defaultdict(list)
    for d in diagnosticos_recientes(finca):
        clave = agronomia.clave_de(d.deficiencia)
        if clave and clave != "healthy":
            grupos[(clave, d.lote_id)].append(d)
    filas = []
    for (clave, lote_id), lista in sorted(grupos.items(), key=lambda kv: -len(kv[1])):
        campo = NUTRIENTE_DE.get(clave)
        a = ultimos.get(lote_id) or ultimos.get(None)
        valor = _f(getattr(a, campo, None)) if (a and campo) else None
        nivel = cenicafe.nivel_suelo(campo, valor) if valor is not None else None
        if valor is None:
            lectura, estado = "Sin dato en el análisis de suelo: conviene medirlo.", "sin_dato"
        elif nivel == "bajo":
            lectura, estado = "Concuerda: el suelo está bajo en este nutriente.", "concuerda"
        elif campo in cenicafe.INFORMATIVOS:
            lectura, estado = "Suelo sin deficiencia (rango informativo de Cenicafé): revisar pH y drenaje.", "revisar"
        else:
            lectura, estado = "El suelo no está bajo: posible bloqueo (pH, drenaje, antagonismo, raíces). Confirmar en campo.", "revisar"
        filas.append({"clave": clave, "nombre": DISPLAY_LABELS.get(clave, clave), "corto": NOMBRE_CORTO.get(clave, ""),
                      "lote": lista[0].lote, "veces": len(lista), "ultima": max(d.creado_en for d in lista),
                      "campo": cenicafe.RANGO[campo][1] if campo else "—", "valor": valor, "nivel": nivel,
                      "unidad": cenicafe.RANGO[campo][2] if campo else "", "lectura": lectura, "estado": estado,
                      "analisis": a})
    return filas


def deficiencias_por_lote(finca):
    """Matriz lote × clase con el número de diagnósticos recientes."""
    conteo = defaultdict(Counter)
    for d in diagnosticos_recientes(finca):
        clave = agronomia.clave_de(d.deficiencia) or "healthy"
        conteo[d.lote.codigo if d.lote else "Sin lote"][clave] += 1
    clases = [c for c in NOMBRE_CORTO if any(conteo[l][c] for l in conteo)]
    return {"clases": [{"clave": c, "corto": NOMBRE_CORTO[c]} for c in clases],
            "filas": [{"lote": l, "celdas": [conteo[l][c] for c in clases], "total": sum(conteo[l].values())}
                      for l in sorted(conteo)]}


# ---------------------------------------------------------------------------------------------- alertas y cartera
def alertas_finca(finca, suelo=None, concord=None):
    """Hallazgos técnicos priorizados para la ficha y la cartera."""
    suelo = suelo or estado_suelo(finca)
    concord = concord if concord is not None else concordancia(finca)
    alertas = []
    if not suelo["analisis"]:
        alertas.append({"nivel": "alta", "tipo": "suelo", "texto": "La finca no tiene análisis de suelo: sin él las dosis se basan en el criterio general de Cenicafé."})
    else:
        if suelo["semaforo"]["vencido"]:
            alertas.append({"nivel": "media", "tipo": "suelo", "texto": f"El último análisis de suelo es del {suelo['analisis'].fecha:%d/%m/%Y}: tiene más de 2 años."})
        for texto in suelo["interpretacion"]["alertas"]:
            if "no recomienda encalar" not in texto:
                alertas.append({"nivel": "media", "tipo": "suelo", "texto": texto})
        if suelo["lotes_sin_analisis"]:
            alertas.append({"nivel": "baja", "tipo": "suelo", "texto": f"{suelo['lotes_sin_analisis']} lote(s) sin análisis propio ni muestra general."})
    for c in concord:
        if c["veces"] >= 2 and c["estado"] == "revisar":
            alertas.append({"nivel": "alta", "tipo": "sanidad",
                            "texto": f"{c['nombre']} diagnosticada {c['veces']} veces en {c['lote'].codigo if c['lote'] else 'la finca'} con el suelo sin deficiencia: posible bloqueo."})
        elif c["veces"] >= 2:
            alertas.append({"nivel": "media", "tipo": "sanidad",
                            "texto": f"{c['nombre']} diagnosticada {c['veces']} veces en {c['lote'].codigo if c['lote'] else 'la finca'} en los últimos 6 meses."})
    vencidas = finca.recomendaciones.filter(estado__in=("pendiente", "en_curso"), fecha_limite__lt=timezone.localdate()).count()
    if vencidas:
        alertas.append({"nivel": "alta", "tipo": "seguimiento", "texto": f"{vencidas} recomendación(es) vencida(s) sin atender."})
    orden = {"alta": 0, "media": 1, "baja": 2}
    return sorted(alertas, key=lambda a: orden[a["nivel"]])


def resumen_finca(finca):
    suelo = estado_suelo(finca)
    recientes = list(diagnosticos_recientes(finca))
    con_deficiencia = [d for d in recientes if agronomia.clave_de(d.deficiencia) not in ("healthy", "")]
    frecuente = Counter(agronomia.clave_de(d.deficiencia) for d in con_deficiencia).most_common(1)
    abiertas = finca.recomendaciones.filter(estado__in=("pendiente", "en_curso"))
    hoy = timezone.localdate()
    return {
        "finca": finca, "suelo": suelo, "diagnosticos": len(recientes), "con_deficiencia": len(con_deficiencia),
        "frecuente": DISPLAY_LABELS.get(frecuente[0][0], "").replace("Deficiencia de ", "") if frecuente else None,
        "sin_validar": sum(1 for d in recientes if not d.validacion),
        "abiertas": abiertas.count(), "vencidas": abiertas.filter(fecha_limite__lt=hoy).count(),
        "ultima_visita": finca.visitas.first(), "alertas": alertas_finca(finca, suelo),
    }


def cartera(agronomo):
    from .acceso import fincas_asesoradas
    fincas = fincas_asesoradas(agronomo).select_related("usuario__perfil").prefetch_related("lista_lotes")
    filas = [resumen_finca(f) for f in fincas]
    orden = {"rojo": 0, "gris": 1, "amarillo": 2, "verde": 3}
    filas.sort(key=lambda r: (-r["vencidas"], -len([a for a in r["alertas"] if a["nivel"] == "alta"]), orden[r["suelo"]["semaforo"]["color"]]))
    return {
        "filas": filas,
        "kpis": {"fincas": len(filas), "productores": len({r["finca"].usuario_id for r in filas}),
                 "hectareas": sum(float(r["finca"].area_ha) for r in filas),
                 "suelo_critico": sum(1 for r in filas if r["suelo"]["semaforo"]["color"] in ("rojo", "gris")),
                 "abiertas": sum(r["abiertas"] for r in filas), "vencidas": sum(r["vencidas"] for r in filas),
                 "sin_validar": sum(r["sin_validar"] for r in filas)},
    }


def pendientes_validacion(agronomo, limite=8):
    from .acceso import fincas_asesoradas
    return (DiagnosticoHoja.objects.filter(finca__in=fincas_asesoradas(agronomo), demostracion=False, validacion={})
            .select_related("finca", "lote").order_by("-creado_en")[:limite])


def linea_de_tiempo(finca, limite=30):
    """Diagnósticos, análisis de suelo, visitas y recomendaciones de la finca en orden cronológico inverso."""
    eventos = []
    for d in finca.diagnosticos.filter(demostracion=False).select_related("lote")[:limite]:
        eventos.append({"fecha": d.creado_en, "tipo": "diagnostico", "titulo": DISPLAY_LABELS.get(agronomia.clave_de(d.deficiencia), d.deficiencia), "detalle": d.titulo,
                        "lote": d.lote, "objeto": d})
    for a in finca.analisis_suelo.select_related("lote")[:limite]:
        eventos.append({"fecha": timezone.make_aware(timezone.datetime.combine(a.fecha, timezone.datetime.min.time())),
                        "tipo": "suelo", "titulo": "Análisis de suelo", "detalle": a.laboratorio, "lote": a.lote, "objeto": a})
    for v in finca.visitas.select_related("agronomo__perfil")[:limite]:
        eventos.append({"fecha": timezone.make_aware(timezone.datetime.combine(v.fecha, timezone.datetime.min.time())),
                        "tipo": "visita", "titulo": v.objetivo or "Visita técnica", "detalle": v.observaciones[:160], "lote": None, "objeto": v})
    for r in finca.recomendaciones.select_related("lote")[:limite]:
        eventos.append({"fecha": r.creada_en, "tipo": "recomendacion", "titulo": r.titulo, "detalle": r.get_estado_display(),
                        "lote": r.lote, "objeto": r})
    return sorted(eventos, key=lambda e: e["fecha"], reverse=True)[:limite]

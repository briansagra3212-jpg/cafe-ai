"""Plan nutricional de la finca: de reaccionar a una deficiencia a prevenirla, con los criterios de Cenicafé.

Une las tres fuentes de información del proyecto para cada lote:
  - suelo: análisis propio del lote o general de la finca (niveles, relaciones entre bases, encalado),
  - diagnósticos: deficiencias activas y el historial de cada lote detectado por la IA,
  - finca: etapa, fecha de siembra, densidad, sombra y área,
y produce:
  1. la dosis por nutriente (N, P₂O₅, K₂O, MgO, S, B) tomada de las tablas oficiales de Cenicafé:
       · producción → kg/ha/año según el análisis de suelo, ajustada por densidad y sombra (BT32 Tablas 15–19),
       · levante y zoca → gramos por planta según la edad del cultivo (BT32 Tablas 6–11, LIB2022 Tabla 60),
  2. la mezcla de fertilizantes simples al MENOR COSTO que cubre esa dosis (programación lineal),
  3. la comparación contra la fórmula comercial típica,
  4. el calendario de aplicaciones según la lluvia histórica real de la finca (Open-Meteo),
  5. la ventana de aplicación de los próximos 7 días según el pronóstico,
  6. la orden de trabajo por fracción (kg por lote, gramos por árbol) y la economía del plan.

No hay modelos propios de extracción ni de eficiencia: las cantidades son las que publica Cenicafé. Orientativo:
no reemplaza a un ingeniero agrónomo.
"""
import calendar
import json
import math
import urllib.parse
import urllib.request
from datetime import date, timedelta

from django.core.cache import cache
from django.utils import timezone

from . import agronomia, cenicafe, precios as precios_oficiales
from .agronomia import PRODUCTOS, fmt

NUTRIENTES = ["N", "P2O5", "K2O", "MgO", "S", "B"]
ETIQUETA = {"N": "N", "P2O5": "P₂O₅", "K2O": "K₂O", "MgO": "MgO", "S": "S", "B": "B"}
NOMBRE = {"N": "Nitrógeno", "P2O5": "Fósforo", "K2O": "Potasio", "MgO": "Magnesio", "S": "Azufre", "B": "Boro"}

# Parámetro del análisis de suelo que define la dosis de cada nutriente (Cenicafé).
CAMPO_SUELO = {"N": "materia_organica", "P2O5": "fosforo", "K2O": "potasio", "MgO": "magnesio", "S": "azufre", "B": "boro"}
TABLA_FUENTE = {"N": "BT32 Tabla 16", "P2O5": "BT32 Tabla 17", "K2O": "BT32 Tabla 18", "MgO": "BT32 Tabla 19",
                "S": "MC2013 Tabla 7", "B": "AT478"}
NUTRIENTE_DE = {"nitrogen-N": "N", "phosphorus-P": "P2O5", "potassium-K": "K2O", "magnesium-Mg": "MgO", "boron-B": "B"}
CLAVE_DEFICIENCIA = {v: k for k, v in NUTRIENTE_DE.items()}
COMPLEMENTOS = {
    "calcium-Ca": "Calcio: se aporta con el encalado según el análisis de suelo (no con nitrato de calcio ni cales líquidas).",
    "iron-Fe": "Hierro: Cenicafé no recomienda la vía foliar. Se recomienda revisar pH, drenaje, sobre-encalamiento y uso de glifosato.",
    "manganese-Mn": "Manganeso: debe evitarse que el pH supere 5,5; si el área es grande, se baja el pH con sulfato de amonio o flor de azufre.",
}

# Fertilizantes que puede usar el formulador, con la composición de Cenicafé (MC2013 Tabla 16, AT424 Tabla 6).
# No se incluyen: la roca fosfórica (Cenicafé la trata como enmienda de liberación lenta, BT32 Tabla 21) ni el óxido de
# magnesio (se aplica por aparte, no en la mezcla física; AT423).
FORMULABLES = ["urea", "nitron", "sulfato_amonio", "dap", "kcl", "sop", "kieserita", "borax", "compuesto_cafe",
               "compuesto_25_4_24"]
COMPOSICION = {c: cenicafe.COMPOSICION_FERTILIZANTES[c] for c in FORMULABLES}
COMPUESTOS = {
    "compuesto_cafe": {"nombre": "Fórmula café 17-6-18-2", "grado": "17-6-18-2 (MgO)", "precio_kg": 3500, "bulto": 50},
    "compuesto_25_4_24": {"nombre": "Fórmula 25-4-24", "grado": "25-4-24", "precio_kg": 3700, "bulto": 50},
}
FORMULA_TRADICIONAL = "compuesto_cafe"
# Reparto entre fracciones (AT424): la urea en todas, el DAP en una sola aplicación y el KCl y la kieserita en dos.
# El boro va en dos aplicaciones (AT478).
UNA_VEZ = {"dap"}
DOS_VECES = {"kcl", "sop", "kieserita", "borax"}


def catalogo():
    """Productos del formulador con nombre, grado, precio de referencia y presentación."""
    datos = {}
    for codigo in COMPOSICION:
        base = COMPUESTOS.get(codigo) or PRODUCTOS[codigo]
        datos[codigo] = {"codigo": codigo, "nombre": base["nombre"], "grado": base["grado"],
                         "precio_kg": precios_oficiales.precio_referencia(codigo, base["precio_kg"]), "bulto": base["bulto"], "composicion": COMPOSICION[codigo]}
    return datos


def _r(valor, decimales=1):
    return round(valor + 0.0, decimales)


# ---------------------------------------------------------------------------
# Formulador: programación lineal (símplex de dos fases, sin dependencias)
# min c·x  sujeto a  A_ge·x >= b_ge,  A_le·x <= b_le,  x >= 0
# ---------------------------------------------------------------------------

def _pivotear(T, base, r, c):
    piv = T[r][c]
    T[r] = [v / piv for v in T[r]]
    for i, fila in enumerate(T):
        if i != r and abs(fila[c]) > 1e-12:
            f = fila[c]
            T[i] = [a - f * b for a, b in zip(fila, T[r])]
    base[r] = c


def _iterar(T, base, costo, permitidas, max_iter=800):
    m = len(T)
    for _ in range(max_iter):
        entra = None
        for j in permitidas:  # regla de Bland: evita ciclos
            if j in base:
                continue
            if costo[j] - sum(costo[base[i]] * T[i][j] for i in range(m)) < -1e-9:
                entra = j
                break
        if entra is None:
            return True
        sale, mejor = None, None
        for i in range(m):
            if T[i][entra] > 1e-9:
                razon = T[i][-1] / T[i][entra]
                if mejor is None or razon < mejor - 1e-12 or (abs(razon - mejor) <= 1e-12 and base[i] < base[sale]):
                    sale, mejor = i, razon
        if sale is None:
            return False
        _pivotear(T, base, sale, entra)
    return False


def minimizar(costos, filas_ge, b_ge, filas_le=(), b_le=()):
    n = len(costos)
    filas = [(a, b, "ge") for a, b in zip(filas_ge, b_ge) if b > 1e-9] + [(a, b, "le") for a, b in zip(filas_le, b_le)]
    m = len(filas)
    n_art = sum(1 for f in filas if f[2] == "ge")
    total = n + m + n_art
    T, base, art = [], [], n + m
    for i, (a, b, tipo) in enumerate(filas):
        fila = [float(v) for v in a] + [0.0] * (m + n_art) + [float(b)]
        if tipo == "ge":
            fila[n + i], fila[art] = -1.0, 1.0
            base.append(art)
            art += 1
        else:
            fila[n + i] = 1.0
            base.append(n + i)
        T.append(fila)
    artificiales = set(range(n + m, total))
    if not _iterar(T, base, [1.0 if j in artificiales else 0.0 for j in range(total)], list(range(total))):
        return None
    if sum(T[i][-1] for i in range(m) if base[i] in artificiales) > 1e-6:
        return None  # infactible
    for i in range(m):
        if base[i] in artificiales:
            for j in range(n + m):
                if abs(T[i][j]) > 1e-9:
                    _pivotear(T, base, i, j)
                    break
    if not _iterar(T, base, [float(c) for c in costos] + [0.0] * (m + n_art), list(range(n + m))):
        return None
    x = [0.0] * n
    for i, j in enumerate(base):
        if j < n:
            x[j] = max(T[i][-1], 0.0)
    return x


def formular(dosis, productos, precios):
    """Mezcla de menor costo (kg de producto por ha) que cubre la dosis de cada nutriente."""
    cat = catalogo()
    codigos = [c for c in productos if c in cat]
    alertas = []
    requeridos = [n for n in NUTRIENTES if dosis.get(n, 0) > 0.01]
    sin_fuente = [n for n in requeridos if not any(COMPOSICION[c].get(n) for c in codigos)]
    for n in sin_fuente:
        alertas.append(f"Ningún producto elegido aporta {NOMBRE[n].lower()} ({ETIQUETA[n]}): habilita uno en «Productos disponibles».")
    requeridos = [n for n in requeridos if n not in sin_fuente]
    if not codigos or not requeridos:
        return {}, alertas
    costos = [precios.get(c, cat[c]["precio_kg"]) / 1000 for c in codigos]
    A = [[COMPOSICION[c].get(n, 0.0) for c in codigos] for n in requeridos]
    b = [dosis[n] for n in requeridos]
    holgura = {"N": 1.25, "K2O": 1.3, "B": 1.25, "P2O5": 1.8}
    le = [(A[i], max(dosis[n] * holgura[n], dosis[n] + (0.5 if n == "B" else 25)))
          for i, n in enumerate(requeridos) if n in holgura]
    if dosis.get("B", 0) <= 0.01:  # boro alto en el suelo: prohíbe aportarlo (margen de toxicidad estrecho)
        le.append(([COMPOSICION[c].get("B", 0.0) for c in codigos], 0.0))
    x = minimizar(costos, A, b, [f for f, _ in le], [v for _, v in le])
    if x is None:
        x = minimizar(costos, A, b)
        if x is not None:
            alertas.append("Con los productos elegidos no se puede evitar algo de exceso en algún nutriente.")
    if x is None:
        return {}, alertas + ["No fue posible formular la mezcla con los productos elegidos."]
    return {c: v for c, v in zip(codigos, x) if v > 0.05}, alertas


def aporte(receta):
    return {n: sum(kg * COMPOSICION[c].get(n, 0) for c, kg in receta.items()) for n in NUTRIENTES}


# ---------------------------------------------------------------------------
# Requerimiento por lote (dosis oficiales de Cenicafé)
# ---------------------------------------------------------------------------

def _analisis_de(lote, analisis_finca):
    propios = [a for a in analisis_finca if a.lote_id == lote.pk]
    if propios:
        return propios[0], "propio"
    generales = [a for a in analisis_finca if a.lote_id is None]
    if generales:
        return generales[0], "general"
    return None, None


def add_months(fecha, meses):
    """Suma meses calendario sin pasarse del último día del mes (31 ene + 1 mes = 28/29 feb)."""
    mes = fecha.month - 1 + meses
    anio, mes = fecha.year + mes // 12, mes % 12 + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def _activos(diagnosticos):
    """{'N': diagnóstico, ...} con la deficiencia activa más reciente de cada nutriente."""
    activos = {}
    for d in diagnosticos:
        clave = agronomia.clave_de(d.deficiencia)
        if clave in NUTRIENTE_DE and NUTRIENTE_DE[clave] not in activos:
            activos[NUTRIENTE_DE[clave]] = d
    return activos


def requerimiento(finca, suelo, diagnosticos_lote):
    """Dosis anual (kg/ha) para un cafetal en PRODUCCIÓN, con el desglose del cálculo y los ajustes aplicados."""
    valores = (suelo or {}).get("valores", {})
    niveles = (suelo or {}).get("niveles", {})
    factor, tabulado = cenicafe.factor_sombra(finca.sombra, finca.densidad)
    activos = _activos(diagnosticos_lote)
    dosis, desglose, ajustes = {}, {}, []

    for n in ("N", "P2O5", "K2O", "MgO", "S"):
        valor = valores.get(CAMPO_SUELO[n])
        sin_dato_con_sintoma = valor is None and n in activos
        dosis[n], texto = cenicafe.dosis_produccion(n, valor, finca.sombra, finca.densidad, correccion=sin_dato_con_sintoma)
        desglose[n] = [texto, f"Fuente: {TABLA_FUENTE[n]} (Cenicafé)"]
        if n in activos:
            d = activos[n]
            extra = " Sin análisis de suelo: se usa la dosis de corrección de Cenicafé." if sin_dato_con_sintoma else ""
            ajustes.append({"tipo": "diagnostico", "url_pk": d.pk,
                            "texto": f"{ETIQUETA[n]}: deficiencia activa detectada por la IA.{extra}"})

    boro = valores.get("boro")
    boro_bajo = boro is not None and boro < cenicafe.RANGO["boro"][3]
    if boro_bajo or "B" in activos:
        dosis["B"] = cenicafe.BORO_CORRECCION
        motivo = "boro bajo en el suelo (< 0,2 mg/kg)" if boro_bajo else "deficiencia activa detectada por la IA"
        desglose["B"] = [f"{fmt(cenicafe.BORO_CORRECCION)} kg de B/ha: {motivo}", "Fuente: AT478 (2–3 kg B/ha/año, en dos aplicaciones)"]
        if "B" in activos:
            ajustes.append({"tipo": "diagnostico", "url_pk": activos["B"].pk, "texto": "B: deficiencia activa detectada por la IA."})
    else:
        dosis["B"] = 0
        desglose["B"] = ["El boro no va en el plan de rutina: Cenicafé lo recomienda sólo si el suelo es bajo (< 0,2 mg/kg) o hay deficiencia",
                         "Fuente: MC2013, AT478"]

    if finca.sombra == "alto":
        ajustes.append({"tipo": "suelo", "texto": "Sombra mayor de 55 %: el cafetal no responde a la fertilización (dosis 0)."})
    elif factor != 1:
        extra = "" if tabulado else " (combinación no tabulada: se usa la columna contigua)"
        ajustes.append({"tipo": "suelo", "texto": f"Densidad y sombra: dosis × {fmt(factor)}{extra}"})
    for nivel, efecto in (("bajo", "dosis alta de la tabla"), ("alto", "dosis de sostenimiento o ninguna")):
        lista = [NOMBRE[n].lower() for n in ("N", "P2O5", "K2O", "MgO") if niveles.get(CLAVE_DEFICIENCIA[n]) == nivel]
        if lista and suelo:
            ajustes.append({"tipo": "suelo", "texto": f"Suelo {nivel} en {', '.join(lista)}: {efecto}"})
    return dosis, desglose, ajustes


def eventos_juveniles(finca, suelo, base, inicio, fin, omitir_mg_hasta=0):
    """Eventos de fertilización de levante o zoca dentro del ciclo [inicio, fin], por lote.

    Devuelve (lista de eventos, aviso_edad). Cada evento: mes, fecha, nutrientes (g/planta), g_planta y
    kg_ha por producto. Los eventos anteriores a `inicio` (menos 21 días de gracia) se consideran ya cumplidos.
    """
    valores = (suelo or {}).get("valores", {})
    etapa = finca.etapa
    if etapa == "zoca":
        crudos = cenicafe.calendario_zoca(valores.get("materia_organica"), valores.get("fosforo"), valores.get("potasio"))
    else:
        crudos = cenicafe.calendario_levante(mo=valores.get("materia_organica"), p=valores.get("fosforo"),
                                              k=valores.get("potasio"), mg=valores.get("magnesio"))
    eventos = []
    for e in crudos:
        nutrientes = dict(e["nutrientes"])
        if omitir_mg_hasta and e["mes"] <= omitir_mg_hasta:
            nutrientes.pop("MgO", None)
        if not nutrientes:
            continue
        fecha = add_months(base, e["mes"])
        if fecha < inicio - timedelta(days=21) or fecha > fin:
            continue
        prod = cenicafe.productos_por_planta(nutrientes)
        kg_ha = {c: prod[c] * finca.densidad / 1000 for c in ("urea", "dap", "kcl", "kieserita") if prod[c] > 0.001}
        eventos.append({"mes": e["mes"], "fecha": fecha, "nutrientes": nutrientes, "productos": prod, "kg_ha": kg_ha})
    return eventos


def requerimiento_juvenil(finca, eventos, suelo):
    """Dosis (kg/ha) acumulada de los eventos del ciclo, con desglose por evento y ajustes por el suelo."""
    dosis = {n: 0.0 for n in NUTRIENTES}
    desglose = {n: [] for n in NUTRIENTES}
    for e in eventos:
        for n, g in e["nutrientes"].items():
            kg = g * finca.densidad / 1000
            dosis[n] += kg
            desglose[n].append(f"Mes {e['mes']}: {fmt(float(g))} g/planta × {finca.densidad} plantas/ha = {fmt(round(kg, 1))} kg/ha")
    fuente = "BT32 Tablas 6–8 y LIB2022 Tabla 60" if finca.etapa == "levante" else "BT32 Tablas 9–11"
    for n in NUTRIENTES:
        desglose[n].append(f"Fuente: {fuente}" if dosis[n] else "No corresponde en este ciclo según Cenicafé para esta etapa")
    ajustes = []
    valores = (suelo or {}).get("valores", {})
    if finca.etapa == "levante":
        if valores.get("materia_organica") is not None:
            mo = valores["materia_organica"]
            ajustes.append({"tipo": "suelo", "texto": f"Materia orgánica {fmt(round(mo, 1))} %: "
                            f"{'47 g de N por planta en 18 meses' if mo > 8 else '58 g de N por planta en 18 meses'}"})
        if valores.get("fosforo") is not None and valores["fosforo"] > cenicafe.P_CRITICO_LEVANTE:
            ajustes.append({"tipo": "suelo", "texto": "Fósforo > 30 mg/kg: no se espera respuesta; sin P en levante"})
    return dosis, desglose, ajustes


def _fecha_encalado_juvenil(finca, lote, base, inicio, fin, hoy, enmiendas):
    """Primera aplicación de cal pendiente de un cafetal joven. Devuelve (fecha, nota) o (None, None)."""
    momentos = (8,) if finca.etapa == "zoca" else (0, 12)
    registros = [a.fecha for a in enmiendas if a.lote_id == lote.pk]
    for m in momentos:
        f = add_months(base, m)
        if any(abs((r - f).days) <= 75 for r in registros):
            continue
        if f > fin:
            return None, None
        if f >= inicio - timedelta(days=21):
            return f, f"{'En la siembra' if m == 0 else f'A los {m} meses'}"
        return max(hoy + timedelta(days=3), inicio), (
            "Quedó pendiente: Cenicafé pide hacerla de forma prioritaria, en el intermedio de dos fertilizaciones")
    return None, None


# ---------------------------------------------------------------------------
# Clima: lluvia histórica mensual y pronóstico (Open-Meteo, sin clave)
# ---------------------------------------------------------------------------
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGO = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre"]
USER_AGENT = "CafeAI-nutricion/1.0"


def _get_json(url, timeout=8):
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(peticion, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def clima_historico(lat, lon):
    """Lluvia media mensual de los últimos 5 años completos en las coordenadas de la finca."""
    if lat is None or lon is None:
        return {"fuente": "sin_datos", "lluvia": None, "periodo": None, "motivo": "sin_coordenadas"}
    clave = f"clima:{float(lat):.2f}:{float(lon):.2f}"
    guardado = cache.get(clave)
    if guardado:
        return guardado
    if cache.get(clave + ":fallo"):  # el servicio falló hace poco: no hacer esperar otra vez al usuario
        return {"fuente": "sin_datos", "lluvia": None, "periodo": None, "motivo": "sin_conexion"}
    fin = date(timezone.localdate().year - 1, 12, 31)
    inicio = date(fin.year - 4, 1, 1)
    params = {"latitude": f"{float(lat):.4f}", "longitude": f"{float(lon):.4f}", "start_date": inicio.isoformat(),
              "end_date": fin.isoformat(), "daily": "precipitation_sum", "timezone": "auto"}
    try:
        datos = _get_json("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(params), timeout=8)
        totales = [[0.0] * 12 for _ in range(fin.year - inicio.year + 1)]
        for dia, mm in zip(datos["daily"]["time"], datos["daily"]["precipitation_sum"]):
            totales[int(dia[:4]) - inicio.year][int(dia[5:7]) - 1] += mm or 0
        lluvia = [round(sum(a[m] for a in totales) / len(totales)) for m in range(12)]
        resultado = {"fuente": "open-meteo", "lluvia": lluvia, "periodo": f"{inicio.year}–{fin.year}",
                     "elevacion": datos.get("elevation")}
        cache.set(clave, resultado, 60 * 60 * 24 * 30)
        return resultado
    except Exception:  # sin conexión o servicio caído: no se inventa la lluvia; se usan las épocas de AT424
        cache.set(clave + ":fallo", True, 60 * 10)
        return {"fuente": "sin_datos", "lluvia": None, "periodo": None, "motivo": "sin_conexion"}


def pronostico(lat, lon):
    """Lluvia de los 3 días pasados y los próximos 7 días."""
    clave = f"pronostico:{float(lat):.2f}:{float(lon):.2f}"
    guardado = cache.get(clave)
    if guardado:
        return guardado
    if cache.get(clave + ":fallo"):
        raise OSError("el servicio de pronóstico no respondió hace poco")
    params = {"latitude": f"{float(lat):.4f}", "longitude": f"{float(lon):.4f}", "past_days": 3, "forecast_days": 7,
              "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,temperature_2m_min",
              "timezone": "auto"}
    try:
        datos = _get_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params))
    except Exception:
        cache.set(clave + ":fallo", True, 60 * 5)  # sin conexión: no reintentar en cada carga de la página
        raise
    d = datos["daily"]
    dias = [{"fecha": f, "lluvia": round(d["precipitation_sum"][i] or 0, 1),
             "prob": d["precipitation_probability_max"][i], "tmax": d["temperature_2m_max"][i],
             "tmin": d["temperature_2m_min"][i]} for i, f in enumerate(d["time"])]
    cache.set(clave, dias, 60 * 60 * 3)
    return dias


DIAS_SEMANA = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def ventana_aplicacion(dias, hoy=None):
    """Semáforo por día para aplicar fertilizante al suelo: humedad previa y lluvia de las 48 h siguientes."""
    hoy = hoy or timezone.localdate()
    salida = []
    for i, d in enumerate(dias):
        fecha = date.fromisoformat(d["fecha"])
        if fecha < hoy:
            continue
        previa = sum(x["lluvia"] for x in dias[max(0, i - 3):i])
        siguiente = dias[i + 1]["lluvia"] if i + 1 < len(dias) else 0
        lluvia48 = d["lluvia"] + siguiente
        prob = d["prob"] or 0
        if lluvia48 >= 30:
            estado, motivo = "no", f"{fmt(round(lluvia48))} mm en 48 h: el aguacero lavaría el fertilizante"
        elif d["lluvia"] >= 15 and prob >= 70:
            estado, motivo = "no", "Aguacero probable ese día"
        elif previa + d["lluvia"] < 4:
            estado, motivo = "espera", "Suelo seco: sin lluvia reciente ni prevista"
        elif previa >= 5 or 2 <= d["lluvia"] <= 15:
            estado, motivo = "ideal", "Suelo húmedo y lluvias suaves"
        else:
            estado, motivo = "aceptable", "Humedad justa: aplicar temprano y tapar con hojarasca"
        salida.append({**d, "estado": estado, "motivo": motivo, "lluvia48": round(lluvia48, 1),
                       "dia": DIAS_SEMANA[fecha.weekday()], "numero": fecha.day, "es_hoy": fecha == hoy})
    mejor = next((x for x in salida if x["estado"] == "ideal"), None) or         next((x for x in salida if x["estado"] == "aceptable"), None)
    return {"dias": salida, "mejor": mejor}


def fechas_zona_centro(fracciones, inicio):
    """Sin datos de lluvia de la finca: épocas de ejemplo de Cenicafé para la zona centro (AT424)."""
    fechas = []
    for mes, dia in cenicafe.EPOCAS_ZONA_CENTRO[3 if fracciones >= 3 else 2]:
        f = date(inicio.year, mes, dia)
        if f < inicio:
            f = date(inicio.year + 1, mes, dia)
        ventana = {4: "entre marzo y abril", 9: "entre agosto y septiembre", 12: "en diciembre"}[mes]
        fechas.append({"fecha": f, "mes": f.month - 1, "motivo": f"Época de Cenicafé para la zona centro: {ventana} (AT424)"})
    return sorted(fechas, key=lambda f: f["fecha"])


def programar_fechas(lluvia, fracciones, inicio):
    """Elige los meses de aplicación según la lluvia de la finca (LIB2022 «Épocas de fertilización»):
    zona bimodal → al iniciar cada periodo de mayor humedad; zona unimodal → la primera con la entrada de las aguas y la
    última dos meses antes de que terminen las lluvias. Separadas al menos 2 meses."""
    humedo, umbral = meses_humedos(lluvia)
    temporadas = []
    for m in range(12):
        if humedo[m] and not humedo[m - 1]:
            largo = 0
            while largo < 12 and humedo[(m + largo) % 12]:
                largo += 1
            temporadas.append({"inicio": m, "largo": largo, "total": sum(lluvia[(m + k) % 12] for k in range(largo))})
    if not temporadas:  # lluvia pareja todo el año
        temporadas = [{"inicio": inicio.month - 1, "largo": 12, "total": sum(lluvia)}]
    temporadas.sort(key=lambda t: -t["total"])
    if len(temporadas) == 1 and temporadas[0]["largo"] < 12 and fracciones >= 2:
        return _fechas_unimodal(temporadas[0], fracciones, inicio), humedo, umbral

    candidatos = []  # (mes, motivo, temporada)
    for t in temporadas:
        candidatos.append((t["inicio"], f"Inicio de lluvias de {MESES_LARGO[t['inicio']]}", t))
    partes = max(1, fracciones - len(temporadas) + 1)  # fracciones que podría alojar cada temporada
    for t in temporadas:
        paso = max(2, round(t["largo"] / partes))
        for k in range(paso, t["largo"], paso):
            m = (t["inicio"] + k) % 12
            candidatos.append((m, f"Mitad de la temporada húmeda ({MESES_LARGO[m]})", t))
    distancia = lambda a, b: min((a - b) % 12, (b - a) % 12)
    elegidos = []
    for m, motivo, t in candidatos:
        if len(elegidos) == fracciones:
            break
        if all(distancia(m, e) >= 2 for e, _, _ in elegidos):
            elegidos.append((m, motivo, t))
    while len(elegidos) < fracciones:  # temporada única y corta: completa dentro de los meses húmedos
        libres = [x for x in range(12) if x not in {e for e, _, _ in elegidos}]
        m = max(libres, key=lambda x: (humedo[x], all(distancia(x, e) >= 2 for e, _, _ in elegidos), lluvia[x]))
        nota = "dentro de la temporada húmeda" if humedo[m] else "mes poco lluvioso: aplicar solo con riego o suelo húmedo"
        elegidos.append((m, f"Complemento en {MESES_LARGO[m]} ({nota})", None))

    actual = inicio.month - 1
    fechas = []
    for m, motivo, t in elegidos:
        motivo_regular = motivo
        regular = date(inicio.year, m + 1, 15)
        if regular < inicio:
            regular = date(inicio.year + 1, m + 1, 15)
        fecha = regular
        # Si la temporada ya empezó y le queda lluvia, se aplica ya en vez de esperar un año.
        if t and (actual - m) % 12 < t["largo"] - (m - t["inicio"]) % 12 and regular.year > inicio.year and (actual - m) % 12 <= 2:
            restante = (t["inicio"] + t["largo"] - 1 - actual) % 12
            if restante >= 1 or inicio.day <= 20:
                fecha = inicio + timedelta(days=3)
                motivo = f"Temporada de lluvias en curso (desde {MESES_LARGO[t['inicio']]})"
        fechas.append({"fecha": fecha, "mes": fecha.month - 1, "motivo": motivo, "regular": regular,
                       "motivo_regular": motivo_regular})
    fechas.sort(key=lambda f: f["fecha"])
    for i in range(1, len(fechas)):  # nunca dos fracciones a menos de 50 días
        if (fechas[i]["fecha"] - fechas[i - 1]["fecha"]).days < 50 and fechas[i - 1]["fecha"] != fechas[i - 1]["regular"]:
            fechas[i - 1]["fecha"] = fechas[i - 1]["regular"]
            fechas[i - 1]["mes"] = fechas[i - 1]["regular"].month - 1
            fechas[i - 1]["motivo"] = fechas[i - 1]["motivo_regular"]
    fechas.sort(key=lambda f: f["fecha"])
    return fechas, humedo, umbral


# ---------------------------------------------------------------------------
# Plan completo
# ---------------------------------------------------------------------------

def _reparto(codigo, fracciones):
    if codigo in UNA_VEZ:
        return [1.0] + [0.0] * (fracciones - 1)
    if codigo in DOS_VECES:
        return [0.5, 0.5] + [0.0] * (fracciones - 2)
    return [1.0 / fracciones] * fracciones


def _letra(i):
    return chr(ord("A") + i) if i < 26 else f"R{i + 1}"


def rango_lotes(lotes):
    """[L1, L2, L3, L5] -> 'L1–L3, L5'."""
    numeros = sorted(l.numero for l in lotes)
    partes, i = [], 0
    while i < len(numeros):
        j = i
        while j + 1 < len(numeros) and numeros[j + 1] == numeros[j] + 1:
            j += 1
        partes.append(f"L{numeros[i]}" if i == j else f"L{numeros[i]}{'–' if j > i + 1 else ', L'}{numeros[j]}")
        i = j + 1
    return ", ".join(partes)


def cuando(dias):
    if dias == 0:
        return "hoy"
    if dias == 1:
        return "mañana"
    if dias > 0:
        return f"en {dias} días" if dias < 60 else f"en {round(dias / 30)} meses"
    return f"hace {-dias} días"


def _proxima(mes, inicio):
    f = date(inicio.year, mes + 1, 15)
    return f if f >= inicio else date(inicio.year + 1, mes + 1, 15)


def _fechas_unimodal(t, fracciones, inicio):
    """Zona unimodal (LIB2022): 1.ª con la entrada de las aguas, última 2 meses antes del fin; intermedias repartidas."""
    primero = t["inicio"]
    tramo = t["largo"] - 1 - cenicafe.UNIMODAL_MESES_ANTES_DEL_FIN  # meses entre la entrada y la última aplicación
    ultimo = (primero + max(tramo, 0)) % 12
    corta = tramo < fracciones - 1  # no caben las fracciones antes de los 2 meses finales: van seguidas desde la entrada
    if corta:
        meses = [(primero + k) % 12 for k in range(fracciones)]
    else:
        meses = []
        for k in range(fracciones):
            m = (primero + round(tramo * k / (fracciones - 1))) % 12
            while m in meses:  # siempre una fecha distinta por fracción
                m = (m + 1) % 12
            meses.append(m)
    fechas = []
    for k, m in enumerate(meses):
        if k == 0:
            motivo = "Entrada de las aguas (zona unimodal)"
        elif corta:
            motivo = f"Temporada de lluvias corta: aplicación seguida en {MESES_LARGO[m]}"
        elif m == ultimo:
            motivo = "Dos meses antes del fin de las lluvias (zona unimodal)"
        else:
            motivo = f"Dentro de la temporada de lluvias ({MESES_LARGO[m]})"
        fechas.append({"fecha": _proxima(m, inicio), "mes": m, "motivo": motivo})
    return sorted(fechas, key=lambda f: f["fecha"])


def meses_humedos(lluvia):
    """Meses 'húmedos' del patrón de lluvia y el umbral (mm) que los define."""
    media = sum(lluvia) / 12
    umbral = max(100, 0.85 * media)
    humedo = [v >= umbral for v in lluvia]
    if all(humedo) or not any(humedo):
        humedo = [v >= media for v in lluvia]
    return humedo, umbral


def calcular(plan, clima=None):
    from .models import Aplicacion, DiagnosticoHoja

    finca = plan.finca
    finca.sincronizar_lotes()
    hoy = timezone.localdate()
    cat = catalogo()
    precios = {c: int(plan.precios.get(c, v["precio_kg"])) for c, v in cat.items()}
    precio_cal = {c: int(plan.precios.get(c, precios_oficiales.precio_referencia(c, PRODUCTOS[c]["precio_kg"])))
                  for c in ("cal_agricola", "dolomita")}
    productos = [c for c in (plan.productos or list(cat)) if c in cat]
    lotes = list(finca.lista_lotes.all())
    area_lote = float(finca.area_por_lote_ha)
    analisis_finca = list(finca.analisis_suelo.all())
    etapa = finca.etapa
    juvenil = etapa in ("levante", "zoca")
    inicio = plan.inicio or hoy
    fin = inicio + timedelta(days=364)
    base = finca.fecha_siembra
    alertas = []

    clima = clima or {"fuente": "sin_datos", "lluvia": None, "periodo": None, "motivo": "sin_coordenadas"}
    con_lluvia = bool(clima.get("lluvia"))
    lluvia_anual = sum(clima["lluvia"]) if con_lluvia else None
    humedo, umbral = meses_humedos(clima["lluvia"]) if con_lluvia else ([False] * 12, None)

    if juvenil:
        rotulo = "la siembra" if etapa == "levante" else "el zoqueo"
        if base is None:
            base = inicio
            alertas.append(f"Registre la fecha de {'siembra' if etapa == 'levante' else 'zoqueo'} en la finca: Cenicafé programa "
                           f"la fertilización por edad ({'2, 6, 10, 14 y 18' if etapa == 'levante' else '2 y 6'} meses después de "
                           f"{rotulo}). Mientras tanto se asume que {rotulo} es el inicio del ciclo.")
        edad = (inicio.year - base.year) * 12 + inicio.month - base.month
        limite = 18 if etapa == "levante" else 12
        if edad >= limite:
            alertas.append(f"El cultivo ya tiene {edad} meses desde {rotulo}: corresponde la etapa de producción. Cambie la etapa de la "
                           "finca para calcular las dosis en kg/ha por año.")
    else:
        edad = None

    diagnosticos = list(DiagnosticoHoja.objects.filter(finca=finca).exclude(deficiencia="Planta saludable")
                        .select_related("lote").order_by("-creado_en"))
    activos = [d for d in diagnosticos if d.estado_efectivo in (DiagnosticoHoja.EN_PROCESO, DiagnosticoHoja.INSUFICIENTE)]
    # Cal aplicada antes de este ciclo (la del ciclo actual aparece como «registrada» en su paso del calendario)
    enmiendas = list(Aplicacion.objects.filter(finca=finca, tipo="enmienda", fecha__gte=inicio - timedelta(days=800),
                                               fecha__lt=inicio)) if lotes else []

    resultado_lotes = []
    for lote in lotes:
        analisis, origen = _analisis_de(lote, analisis_finca)
        suelo = agronomia.interpretar_suelo(analisis, etapa, finca.densidad)
        propios = [d for d in activos if d.lote_id == lote.pk or d.lote_id is None] if plan.incluir_diagnosticos else []

        # --- encalado (según pH y calcio) --------------------------------------------------------
        enc = suelo["encalado"] if suelo else None
        fecha_enc, nota_enc = None, None
        ajustes_extra = []
        if enc:
            if juvenil:
                fecha_enc, nota_enc = _fecha_encalado_juvenil(finca, lote, base, inicio, fin, hoy, enmiendas) if edad < limite else (None, None)
            else:
                previa = next((a for a in sorted(enmiendas, key=lambda a: a.fecha, reverse=True)
                               if a.lote_id == lote.pk and a.fecha < inicio), None)
                if previa:
                    ajustes_extra.append({"tipo": "suelo", "texto": f"Encalado vigente: se aplicó el {previa.fecha:%d/%m/%Y} "
                                          "(Cenicafé: cada 2 años)"})
                    enc = None
                else:
                    fecha_enc = None  # se fija con la primera fracción más abajo
            if enc and juvenil and fecha_enc is None:
                enc = None

        # --- dosis -----------------------------------------------------------------------------
        eventos = []
        if juvenil:
            omitir_mg = 12 if enc and enc["producto"] == "dolomita" else 0
            eventos = eventos_juveniles(finca, suelo, base, inicio, fin, omitir_mg_hasta=omitir_mg)
            dosis, desglose, ajustes = requerimiento_juvenil(finca, eventos, suelo)
            if omitir_mg:
                ajustes.append({"tipo": "suelo", "texto": "Cal dolomita: cubre el magnesio durante el primer año (se omite el Mg del mes 10)"})
        else:
            dosis, desglose, ajustes = requerimiento(finca, suelo, propios)
            if enc and enc["producto"] == "dolomita" and enc["kg_ha"] >= 800 and (suelo["valores"].get("potasio") or 0) < 0.8:
                dosis["MgO"] = 0
                desglose["MgO"].append("Cal dolomita ≥ 800 kg/ha con K < 0,8 cmol/kg: se puede prescindir de otras fuentes de Mg durante un año (BT32)")
                ajustes.append({"tipo": "suelo", "texto": "La cal dolomita cubre el magnesio de este año"})
        ajustes += ajustes_extra

        encalado = None
        if enc:
            kg_ha = enc["kg_ha"]
            encalado = {"producto": enc["producto"], "nombre": PRODUCTOS[enc["producto"]]["nombre"], "kg_ha": kg_ha,
                        "g_planta": enc["g_planta"], "motivo": enc["motivo"], "fuente": enc["fuente"],
                        "frecuencia": enc["frecuencia"], "momento": enc["momento"], "fecha": fecha_enc, "nota": nota_enc,
                        "costo_ha": kg_ha * precio_cal[enc["producto"]]}

        # --- receta (kg/ha de cada producto en el ciclo) y reparto por fracción -------------------
        if juvenil:
            receta = {}
            reparto = {}
            fechas_lote = sorted({e["fecha"] for e in eventos})
            for n, f in enumerate(fechas_lote, start=1):
                reparto[n] = {}
                for e in (x for x in eventos if x["fecha"] == f):
                    for c, kg in e["kg_ha"].items():
                        if c in cat:
                            reparto[n][c] = reparto[n].get(c, 0) + kg
                            receta[c] = receta.get(c, 0) + kg
            avisos = []
        else:
            receta, avisos = formular(dosis, list(productos), precios)
            reparto = {n: {c: kg * _reparto(c, plan.fracciones)[n - 1] for c, kg in receta.items()}
                       for n in range(1, plan.fracciones + 1)}
        for a in avisos:
            if a not in alertas:
                alertas.append(a)
        complementos = [{"texto": COMPLEMENTOS[agronomia.clave_de(d.deficiencia)], "pk": d.pk}
                        for d in propios if agronomia.clave_de(d.deficiencia) in COMPLEMENTOS]
        costo_ha = sum(kg * precios[c] for c, kg in receta.items())
        resultado_lotes.append({
            "lote": lote, "area": area_lote, "plantas": round(area_lote * finca.densidad),
            "suelo": {"origen": origen, "analisis": analisis, "interpretacion": suelo,
                      "vencido": bool(analisis and (hoy - analisis.fecha).days > 730)},
            "dosis": dosis, "desglose": desglose, "ajustes": ajustes, "complementos": complementos,
            "encalado": encalado, "receta": receta, "reparto": reparto, "aporte": aporte(receta), "costo_ha": costo_ha,
            "costo_lote": costo_ha * area_lote + (encalado["costo_ha"] * area_lote if encalado else 0),
            "diagnosticos": [d for d in propios if d.lote_id == lote.pk],
            "eventos": eventos,
        })

    # Agrupa lotes con la misma receta: una sola "receta de mezcla" para la cuadrilla.
    grupos = {}
    for r in resultado_lotes:
        firma = (tuple(sorted((c, round(kg)) for c, kg in r["receta"].items())),
                 (r["encalado"]["producto"], round(r["encalado"]["kg_ha"])) if r["encalado"] else None)
        grupos.setdefault(firma, []).append(r)
    recetas = []
    for i, (firma, miembros) in enumerate(sorted(grupos.items(), key=lambda kv: kv[1][0]["lote"].numero)):
        ref = miembros[0]
        area = sum(m["area"] for m in miembros)
        for m in miembros:
            m["receta_letra"] = _letra(i)
        recetas.append({
            "letra": _letra(i), "lotes": [m["lote"] for m in miembros], "area": area,
            "lotes_texto": rango_lotes([m["lote"] for m in miembros]),
            "plantas": sum(m["plantas"] for m in miembros), "dosis": ref["dosis"], "aporte": ref["aporte"],
            "encalado": ref["encalado"], "costo_ha": ref["costo_ha"], "reparto": ref["reparto"],
            "productos": [{"codigo": c, "nombre": cat[c]["nombre"], "grado": cat[c]["grado"], "kg_ha": _r(kg),
                           "kg_total": _r(kg * area), "precio_kg": precios[c], "costo": kg * area * precios[c]}
                          for c, kg in sorted(ref["receta"].items(), key=lambda kv: -kv[1])],
        })

    # Calendario: por lluvia (producción) o por edad del cultivo (levante y zoca)
    if juvenil:
        fechas_ev = sorted({e["fecha"] for r in resultado_lotes for e in r["eventos"]})
        meses_ev = {}
        for r in resultado_lotes:
            for e in r["eventos"]:
                meses_ev[e["fecha"]] = e["mes"]
        fechas = []
        for f in fechas_ev:
            n_mes = meses_ev[f]
            fechas.append({"fecha": f, "mes": f.month - 1,
                           "motivo": f"Mes {n_mes} después de {'la siembra' if etapa == 'levante' else 'el zoqueo'} (edad del cultivo)"})
        if not fechas:
            alertas.append("En este ciclo no hay fertilizaciones por edad programadas según Cenicafé.")
    elif con_lluvia:
        fechas, humedo, umbral = programar_fechas(clima["lluvia"], plan.fracciones, inicio)
    else:
        fechas = fechas_zona_centro(plan.fracciones, inicio)
        alertas.append("No hay datos de lluvia de la finca" + (" (agrega su ubicación)" if clima.get("motivo") == "sin_coordenadas"
                       else " (no respondió el servicio de clima)") + ": las fechas siguen las épocas de ejemplo de Cenicafé para la zona centro del "
                       "país (AT424). Deben ajustarse a la entrada de las lluvias en la zona.")
    registradas = list(plan.aplicaciones_plan.filter(fecha__gte=inicio).values_list("fraccion", "lote_id"))
    fracciones = []
    for n, f in enumerate(fechas, start=1):
        detalle = []
        for rec in recetas:
            prods = []
            for p in rec["productos"]:
                kg_ha = rec["reparto"].get(n, {}).get(p["codigo"], 0)
                if kg_ha <= 0:
                    continue
                prods.append({**p, "kg_ha": _r(kg_ha), "kg_total": _r(kg_ha * rec["area"]),
                              "g_arbol": round(kg_ha * 1000 / max(finca.densidad, 1)),
                              "bultos": round(kg_ha * rec["area"] / cat[p["codigo"]]["bulto"], 1)})
            if prods:
                mezcla_ha = sum(p["kg_ha"] for p in prods)
                detalle.append({"letra": rec["letra"], "lotes": rec["lotes"], "lotes_texto": rec["lotes_texto"],
                                "area": rec["area"], "productos": prods,
                                "mezcla_kg": _r(mezcla_ha * rec["area"]), "g_arbol": round(mezcla_ha * 1000 / max(finca.densidad, 1)),
                                "costo": sum(p["kg_total"] * p["precio_kg"] for p in prods)})
        hechos = {lote_id for fr, lote_id in registradas if fr == n}
        dias = (f["fecha"] - hoy).days
        estado = "hecha" if hechos and len(hechos) >= len(lotes) else "parcial" if hechos else \
            "vencida" if dias < -10 else "proxima" if dias <= 21 else "programada"
        fracciones.append({"n": n, "fecha": f["fecha"], "mes": f["mes"], "motivo": f["motivo"], "grupos": detalle,
                           "dias": dias, "cuando": cuando(dias), "estado": estado, "hechos": len(hechos),
                           "total_lotes": len(lotes), "fin": fin,
                           "costo": sum(g["costo"] for g in detalle),
                           "nutrientes": _nutrientes_fraccion(detalle, finca.area_ha)})

    encalado = None
    con_cal = [r for r in recetas if r["encalado"]]
    if con_cal:
        primera = fechas[0]["fecha"] if fechas else None
        if juvenil:
            fecha_cal = min(r["encalado"]["fecha"] for r in resultado_lotes if r["encalado"])
        elif len(fechas) > 1:
            # Cenicafé: la cal va «en el intermedio de dos fertilizaciones» (≈ 2 meses antes o después de abonar)
            fecha_cal = max(hoy + timedelta(days=3), fechas[0]["fecha"] + (fechas[1]["fecha"] - fechas[0]["fecha"]) / 2)
        else:
            fecha_cal = max(hoy + timedelta(days=3), (primera or hoy) - timedelta(days=60))
        cercana = min((abs((f["fecha"] - fecha_cal).days) for f in fechas), default=None)
        hechos = {lote_id for fr, lote_id in registradas if fr == 0}
        ref = con_cal[0]["encalado"]
        encalado = {"fecha": fecha_cal, "cuando": cuando((fecha_cal - hoy).days),
                    "grupos": [{"letra": r["letra"], "lotes": r["lotes"], "lotes_texto": r["lotes_texto"], "area": r["area"],
                                "nombre": r["encalado"]["nombre"], "kg_ha": r["encalado"]["kg_ha"],
                                "g_planta": r["encalado"]["g_planta"],
                                "kg_total": _r(r["encalado"]["kg_ha"] * r["area"]),
                                "bultos": math.ceil(r["encalado"]["kg_ha"] * r["area"] / 50),
                                "motivo": r["encalado"]["motivo"], "fuente": r["encalado"]["fuente"]} for r in con_cal],
                    "costo": sum(r["encalado"]["costo_ha"] * r["area"] for r in con_cal),
                    "hecha": bool(hechos), "estado": "hecha" if hechos else "programada",
                    "frecuencia": ref["frecuencia"], "momento": ref["momento"], "nota": ref.get("nota"),
                    "separacion": cercana}
        if cercana is not None and cercana < 28:
            alertas.append(f"El encalado queda a {cercana} días de una fracción de abono: se recomienda separar al menos "
                           "4 semanas la cal del nitrógeno (o aplicar esa fracción sin urea).")

    # Lluvia de los próximos 12 meses con las aplicaciones marcadas
    meses = []
    for k in range(12):
        m = (inicio.month - 1 + k) % 12
        anio = inicio.year + (inicio.month - 1 + k) // 12
        marcas = [f"F{fr['n']}" for fr in fracciones if fr["mes"] == m and fr["fecha"].year == anio]
        if encalado and encalado["fecha"].month - 1 == m and encalado["fecha"].year == anio:
            marcas.insert(0, "Cal")
        meses.append({"mes": MESES[m], "anio": anio, "lluvia": clima["lluvia"][m] if con_lluvia else None,
                      "humedo": humedo[m], "marcas": marcas})

    # Balance de la finca (promedio ponderado por área) y comparación con la fórmula tradicional
    area_total = sum(r["area"] for r in resultado_lotes) or 1
    prom = lambda clave: {n: sum(r[clave][n] * r["area"] for r in resultado_lotes) / area_total for n in NUTRIENTES}
    dosis_prom, aporte_prom = prom("dosis"), prom("aporte")
    trad_kg = dosis_prom["N"] / COMPOSICION[FORMULA_TRADICIONAL]["N"]
    trad_aporte = {n: trad_kg * COMPOSICION[FORMULA_TRADICIONAL].get(n, 0) for n in NUTRIENTES}
    costo_mezcla_ha = sum(r["costo_ha"] * r["area"] for r in resultado_lotes) / area_total
    costo_trad_ha = trad_kg * precios.get(FORMULA_TRADICIONAL, COMPUESTOS[FORMULA_TRADICIONAL]["precio_kg"])
    balance = []
    for n in NUTRIENTES:
        req = dosis_prom[n]
        balance.append({"n": n, "etiqueta": ETIQUETA[n], "nombre": NOMBRE[n], "dosis": _r(req),
                        "optimo": _r(aporte_prom[n]), "tradicional": _r(trad_aporte[n]),
                        "pct_optimo": round(aporte_prom[n] * 100 / req) if req > 0.01 else None,
                        "pct_tradicional": round(trad_aporte[n] * 100 / req) if req > 0.01 else None})
    faltantes = [b["nombre"].lower() for b in balance if b["pct_tradicional"] is not None and b["pct_tradicional"] < 85]
    tradicional = {"nombre": COMPUESTOS[FORMULA_TRADICIONAL]["nombre"], "kg_ha": round(trad_kg),
                   "costo_ha": costo_trad_ha, "costo_mezcla_ha": costo_mezcla_ha, "ahorro_ha": costo_trad_ha - costo_mezcla_ha,
                   "ahorro_total": (costo_trad_ha - costo_mezcla_ha) * area_total, "faltantes": faltantes}

    # Lista de compras del año
    compras = {}
    for rec in recetas:
        for p in rec["productos"]:
            item = compras.setdefault(p["codigo"], {"codigo": p["codigo"], "nombre": p["nombre"], "grado": p["grado"], "kg": 0.0, "costo": 0.0,
                                                   "bulto": cat[p["codigo"]]["bulto"], "precio_kg": p["precio_kg"]})
            item["kg"] += p["kg_total"]
            item["costo"] += p["costo"]
    if encalado:
        for g in encalado["grupos"]:
            codigo = next(c for c in ("dolomita", "cal_agricola") if PRODUCTOS[c]["nombre"] == g["nombre"])
            item = compras.setdefault(codigo, {"codigo": codigo, "nombre": g["nombre"], "grado": PRODUCTOS[codigo]["grado"], "kg": 0.0,
                                               "costo": 0.0, "bulto": 50, "precio_kg": precio_cal[codigo]})
            item["kg"] += g["kg_total"]
            item["costo"] += g["kg_total"] * precio_cal[codigo]
    lista = sorted(compras.values(), key=lambda i: -i["costo"])
    for item in lista:
        item["kg"] = _r(item["kg"])
        item["bultos"] = math.ceil(item["kg"] / item["bulto"]) if item["kg"] else 0
    costo_total = sum(i["costo"] for i in lista)

    produccion = 0.0 if etapa == "levante" else float(plan.cargas_ha) * area_total
    ingreso = produccion * plan.precio_carga
    economia = {
        "costo_total": costo_total, "costo_ha": costo_total / area_total,
        "costo_arbol": costo_total / max(area_total * finca.densidad, 1),
        "produccion": _r(produccion), "ingreso": ingreso,
        "pct_ingreso": round(costo_total * 100 / ingreso, 1) if ingreso else None,
        "costo_carga": costo_total / produccion if produccion else None,
        "cargas_equivalentes": _r(costo_total / plan.precio_carga, 2) if plan.precio_carga else None,
    }

    # Alertas con base en los criterios de Cenicafé
    for r in resultado_lotes:
        if r["suelo"]["vencido"]:
            alertas.append(f"El análisis de suelo de {r['lote'].codigo} tiene más de 2 años (el análisis vale por unos 2 años): se recomienda repetir el muestreo.")
            break
    if finca.sombra == "alto":
        alertas.append("Sombra mayor de 55 %: Cenicafé indica que ese cafetal no responde a la fertilización, por eso las dosis son cero. "
                       "Conviene regular la sombra antes de invertir en abonos.")
    sin_suelo = sum(1 for r in resultado_lotes if not r["suelo"]["origen"])
    if sin_suelo and not juvenil:
        alertas.append(f"{sin_suelo} lote{'s' if sin_suelo > 1 else ''} sin análisis de suelo: se usan las dosis altas del criterio base de "
                       "Cenicafé (más riesgo económico y ambiental que con análisis).")
    if not juvenil and con_lluvia:
        recomendadas = cenicafe.fracciones_recomendadas(lluvia_anual)
        if recomendadas != plan.fracciones:
            alertas.append(f"Con ≈ {round(lluvia_anual):,} mm de lluvia al año ({cenicafe.categoria_lluvia(lluvia_anual)}) Cenicafé sugiere "
                           f"{recomendadas} aplicaciones por año; el plan usa {plan.fracciones}. Se puede cambiar en «Ajustes».".replace(",", "."))
        if lluvia_anual > cenicafe.LLUVIA_MUY_ALTA_MM:
            alertas.append("Lluvia muy alta (> 3.500 mm): Cenicafé indica que se podrían aumentar los nutrientes ≈ 25 % por lavado y evitar "
                           "fertilizar en los meses de mayor lluvia (LIB2022).")
    hechas = sum(fr["hechos"] for fr in fracciones)
    return {
        "finca": finca, "plan": plan, "lotes": resultado_lotes, "inicio": inicio, "fin": fin, "recetas": recetas, "fracciones": fracciones,
        "encalado": encalado, "clima": clima, "meses": meses, "umbral": round(umbral) if umbral else None,
        "con_lluvia": con_lluvia, "balance": balance,
        "tradicional": tradicional, "compras": lista, "economia": economia, "alertas": alertas,
        "sin_suelo": sin_suelo, "con_suelo": len(resultado_lotes) - sin_suelo, "con_diagnostico": sum(1 for r in resultado_lotes if r["diagnosticos"]),
        "avance": round(hechas * 100 / max(len(fracciones) * len(lotes), 1)),
        "proxima": next((fr for fr in fracciones if fr["estado"] in ("proxima", "programada", "vencida", "parcial")), None),
        "catalogo": cat, "precios": precios, "precio_cal": precio_cal, "productos": productos,
        "dosis_promedio": {n: _r(v) for n, v in dosis_prom.items()},
        "precios_info": precios_oficiales.vigentes(),
        "etapa": etapa, "juvenil": juvenil, "edad_meses": edad, "base": base if juvenil else None,
        "lluvia_anual": round(lluvia_anual) if con_lluvia else None,
        "fracciones_recomendadas": cenicafe.fracciones_recomendadas(lluvia_anual) if con_lluvia else None,
    }


def _nutrientes_fraccion(detalle, area_finca):
    total = {n: 0.0 for n in NUTRIENTES}
    area = sum(g["area"] for g in detalle) or 1
    for g in detalle:
        for p in g["productos"]:
            for n, ley in COMPOSICION[p["codigo"]].items():
                total[n] += p["kg_ha"] * ley * g["area"]
    return [{"etiqueta": ETIQUETA[n], "kg_ha": _r(v / area)} for n, v in total.items() if v > 0.05]

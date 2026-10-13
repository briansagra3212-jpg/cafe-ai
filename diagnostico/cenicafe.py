"""Criterios técnicos oficiales de Cenicafé / Federación Nacional de Cafeteros (FNC) para la nutrición del café.

Es la ÚNICA fuente de números agronómicos del proyecto: `agronomia`, `nutricion` y `ciclo` leen de aquí.
Cada tabla indica el documento y la tabla de origen (ver FUENTES). Son funciones puras, sin Django ni base de
datos, para poder verificarlas contra los documentos (ver tests.py).

Nota: en Colombia no existe una "norma" legal de dosis de fertilizante para café; la referencia técnica oficial
es la que publica Cenicafé (Centro Nacional de Investigaciones de Café de la FNC). Todo es orientativo y no
reemplaza la recomendación de un ingeniero agrónomo.
"""
from math import floor

# ---------------------------------------------------------------------------
# Documentos de referencia
# ---------------------------------------------------------------------------
FUENTES = {
    "BT32": {"corto": "Boletín Técnico 32", "autor": "Sadeghian, S.", "anio": 2008,
             "titulo": "Fertilidad del suelo y nutrición del café en Colombia: guía práctica"},
    "MC2013": {"corto": "Manual del cafetero (2013)", "autor": "Sadeghian, S.", "anio": 2013,
               "titulo": "Nutrición de cafetales. Manual del cafetero colombiano, tomo 2, pp. 85–116"},
    "LIB2022": {"corto": "Nutrición del café (2022)", "autor": "Sadeghian, S.", "anio": 2022,
                "titulo": "Nutrición del café. Consideraciones para el manejo de la fertilidad del suelo"},
    "AT423": {"corto": "Avance Técnico 423", "autor": "Sadeghian, S. y González, H.", "anio": 2012,
              "titulo": "Alternativas generales de fertilización para cafetales en la etapa de levante"},
    "AT424": {"corto": "Avance Técnico 424", "autor": "Sadeghian, S. y González, H.", "anio": 2012,
              "titulo": "Alternativas generales de fertilización para cafetales en la etapa de producción"},
    "AT466": {"corto": "Avance Técnico 466", "autor": "Sadeghian, S.", "anio": 2016,
              "titulo": "La acidez del suelo, una limitante común para la producción de café"},
    "AT478": {"corto": "Avance Técnico 478", "autor": "Sadeghian, S.", "anio": 2017,
              "titulo": "Síntomas visuales de deficiencias nutricionales en café. Diagnóstico y manejo"},
    "REV71": {"corto": "Revista Cenicafé 71(1)", "autor": "Sadeghian, S. y Díaz-Marín, C.", "anio": 2020,
              "titulo": "Corrección de la acidez del suelo: alteraciones químicas del suelo"},
    "REV73": {"corto": "Revista Cenicafé 73(1)", "autor": "Díaz-Poveda, V. y Sadeghian, S.", "anio": 2022,
              "titulo": "Eficiencia de enmiendas utilizadas como correctivos de la acidez del suelo en café"},
    "VAL": {"corto": "Boletín Técnico 1 (Valencia)", "autor": "Valencia, G.", "anio": None,
            "titulo": "Deficiencias minerales en el cafeto y manera de corregirlas"},
}


def _num(valor):
    return None if valor is None else float(valor)


def _redondear(valor):
    """Redondeo 'comercial' (0,5 sube): 47,5 -> 48."""
    return int(floor(valor + 0.5))


# ---------------------------------------------------------------------------
# 1. Interpretación del análisis de suelo (0–20 cm)
#    LIB2022 Tabla 54 · MC2013 Tabla 3 · BT32 §2.2 · AT466
#    (campo, nombre, unidad, bajo si valor < X, alto si valor > Y, clave de deficiencia relacionada)
# ---------------------------------------------------------------------------
RANGOS_SUELO = [
    ("ph", "pH", "", 5.0, 5.5, None),
    ("materia_organica", "Materia orgánica", "%", 8.0, 16.0, "nitrogen-N"),
    ("fosforo", "Fósforo (P)", "mg/kg", 10.0, 20.0, "phosphorus-P"),
    ("azufre", "Azufre (S)", "mg/kg", 6.0, 12.0, None),
    ("potasio", "Potasio (K)", "cmol/kg", 0.2, 0.4, "potassium-K"),
    ("calcio", "Calcio (Ca)", "cmol/kg", 1.5, 3.0, "calcium-Ca"),
    ("magnesio", "Magnesio (Mg)", "cmol/kg", 0.6, 0.9, "magnesium-Mg"),
    ("aluminio", "Aluminio (Al)", "cmol/kg", 0.5, 1.0, None),
    ("boro", "Boro (B)", "mg/kg", 0.2, 0.4, "boron-B"),
    ("hierro", "Hierro (Fe)", "mg/kg", 25.0, 50.0, "iron-Fe"),
    ("manganeso", "Manganeso (Mn)", "mg/kg", 5.0, 10.0, "manganese-Mn"),
    ("zinc", "Zinc (Zn)", "mg/kg", 1.5, 3.0, None),
]
RANGO = {r[0]: r for r in RANGOS_SUELO}
# Micronutrientes: Cenicafé los marca "de índole informativo" (sin calibración para café en Colombia).
INFORMATIVOS = {"hierro", "manganeso", "zinc", "boro"}


def nivel_suelo(campo, valor):
    """'bajo' | 'medio' | 'alto'. pH y aluminio usan 'adecuado' donde 'medio' no tiene sentido.

    Bajo: valor < límite inferior. Alto: valor > límite superior (los extremos pertenecen al nivel medio).
    Aluminio: ≤ 1,0 cmol/kg es inocuo para café (BT32); por encima hay riesgo de toxicidad.
    """
    _, _, _, bajo, alto, _ = RANGO[campo]
    valor = float(valor)
    if campo == "aluminio":
        return "alto" if valor > alto else "adecuado"
    if valor < bajo:
        return "bajo"
    if valor > alto:
        return "alto"
    return "adecuado" if campo == "ph" else "medio"


def rango_texto(campo):
    """Texto del rango objetivo para mostrar en formularios y tablas."""
    _, _, _, bajo, alto, _ = RANGO[campo]

    def f(x):
        return (f"{x:.1f}" if campo == "ph" else f"{x:g}").replace(".", ",")
    if campo == "aluminio":
        return f"≤ {f(alto)}"
    return f"{f(bajo)} – {f(alto)}"


def cice_y_saturacion(ca, mg, k, al):
    """CICE = Ca + Mg + K + Al (cmol/kg) y saturación de aluminio (%). LIB2022 Tabla 54."""
    if None in (ca, mg, k):
        return None
    cice = ca + mg + k + (al or 0)
    return {"cice": cice, "sat_al": (al or 0) * 100 / cice if cice else None}


# Clasificación de CICE (<3 baja, 3–6 media, >6 alta) y saturación de Al (<15 baja, 15–30 media, >30 alta).
def nivel_cice(valor):
    return "bajo" if valor < 3 else "alto" if valor > 6 else "medio"


def nivel_sat_al(valor):
    return "adecuado" if valor <= 30 else "alto"  # > 30 % reduce significativamente el rendimiento (LIB2022 Fig. 57)


# Relaciones entre bases: Cenicafé NO ha establecido niveles críticos (BT32 §3.8.4, LIB2022). Sólo orienta:
RELACION_IDEAL_CA_MG_K = (6, 2, 1)   # a 2,4 / 0,8 / 0,4 cmol/kg
CA_MG_ALTA, CA_MG_BAJA = 6.0, 1.5     # Ca/Mg > 6 afecta la toma de Mg; < 1,5 la de Ca (LIB2022)


# ---------------------------------------------------------------------------
# 2. Ajuste por densidad de siembra y nivel de sombra  (BT32 Tabla 15 · MC2013 Tabla 6 · AT424 Tabla 1)
# ---------------------------------------------------------------------------
SOMBRAS = [
    ("muy_bajo", "Muy bajo · menos de 35 % (libre exposición)"),
    ("bajo", "Bajo · 35 a 45 %"),
    ("medio", "Medio · 45 a 55 %"),
    ("alto", "Alto · más de 55 % (sombrío denso)"),
]
# Factor sobre el "criterio base" (1,00 = alta densidad y sombra menor de 35 %).
# Las combinaciones marcadas False no están tabuladas por Cenicafé; se usa la de la columna contigua.
FACTOR_SOMBRA = {
    ("muy_bajo", "alta"): (1.00, True), ("muy_bajo", "media"): (0.95, True), ("muy_bajo", "baja"): (0.85, True),
    ("bajo", "alta"): (0.85, False), ("bajo", "media"): (0.85, True), ("bajo", "baja"): (0.75, True),
    ("medio", "alta"): (0.50, False), ("medio", "media"): (0.50, False), ("medio", "baja"): (0.50, True),
    ("alto", "alta"): (0.0, True), ("alto", "media"): (0.0, True), ("alto", "baja"): (0.0, True),
}
NOMBRE_DENSIDAD = {"alta": "7.500 o más plantas/ha", "media": "5.000 a 7.499 plantas/ha", "baja": "menos de 5.000 plantas/ha"}


def banda_densidad(densidad):
    """Cenicafé llama «altas densidades» a las de 7.500 a 10.000 plantas/ha (AT424); 7.500 entra en la banda alta."""
    d = int(densidad or 0)
    return "alta" if d >= 7500 else "media" if d >= 5000 else "baja"


def factor_sombra(sombra, densidad):
    """(factor, tabulado_por_cenicafe)."""
    return FACTOR_SOMBRA.get((sombra, banda_densidad(densidad)), (1.0, True))


# ---------------------------------------------------------------------------
# 3. Etapa de PRODUCCIÓN: dosis anual (kg/ha/año) según el análisis de suelo
#    BT32 Tablas 16–19 · MC2013 Tabla 7 · LIB2022 Tabla 63 (cafetal a libre exposición y > 7.500 plantas/ha)
#    Lista de (límite superior inclusivo, dosis). None = sin límite superior.
# ---------------------------------------------------------------------------
TABLA_PRODUCCION = {
    "N": ("materia_organica", [(8, 300), (12, 280), (16, 260), (20, 240), (None, 260)]),
    "P2O5": ("fosforo", [(10, 60), (20, 40), (30, 21), (None, 0)]),
    "K2O": ("potasio", [(0.2, 300), (0.4, 260), (0.6, 180), (0.8, 140), (None, 100)]),
    "MgO": ("magnesio", [(0.3, 60), (0.6, 40), (0.9, 15), (None, 0)]),
    "S": ("azufre", [(6, 50), (12, 25), (None, 0)]),
}
# Sin análisis de suelo: dosis altas de cada elemento (criterio base). MC2013 Tabla 8 · AT424.
CRITERIO_BASE = {"N": 300, "P2O5": 50, "K2O": 260, "MgO": 50, "S": 50}
# Cuando hay síntomas de deficiencia y no hay análisis de suelo: dosis de corrección de AT478.
CORRECCION_SIN_ANALISIS = {"N": 300, "P2O5": 60, "K2O": 300, "MgO": 60, "S": 50}
# Boro: sólo si el suelo es bajo (< 0,2 mg/kg) o hay deficiencia confirmada. 2–3 kg B/ha/año (AT478), en dos aplicaciones.
BORO_CORRECCION = 2.5
NOMBRE_NUTRIENTE = {"N": "nitrógeno", "P2O5": "fósforo", "K2O": "potasio", "MgO": "magnesio", "S": "azufre", "B": "boro"}


def dosis_produccion(nutriente, valor, sombra="muy_bajo", densidad=7500, correccion=False):
    """Dosis anual (kg/ha/año) de N, P2O5, K2O, MgO o S.

    `valor` es el resultado del análisis (MO %, P mg/kg, K, Mg cmol/kg, S mg/kg) o None si no hay análisis.
    `correccion=True`: sin análisis se usan las dosis de corrección de AT478 en lugar del criterio base.
    Devuelve (kg_ha, texto con el cálculo paso a paso).
    """
    factor, tabulado = factor_sombra(sombra, densidad)
    contexto = f"{NOMBRE_DENSIDAD[banda_densidad(densidad)]}, sombra {dict(SOMBRAS)[sombra].split(' · ')[1]}"
    if valor is None:
        base = (CORRECCION_SIN_ANALISIS if correccion else CRITERIO_BASE)[nutriente]
        texto = f"Sin análisis de suelo: dosis de {'corrección' if correccion else 'criterio base'} de Cenicafé {base} kg/ha"
    else:
        campo, escalones = TABLA_PRODUCCION[nutriente]
        base = next(dosis for limite, dosis in escalones if limite is None or float(valor) <= limite)
        _, nombre, unidad, *_ = RANGO[campo]
        texto = f"{nombre} {f'{float(valor):g}'.replace('.', ',')} {unidad}".strip() + f" → {base} kg/ha (Cenicafé)"
    dosis = base * factor
    # Potasio muy alto bajo sombra media: Cenicafé suspende la aplicación (MC2013 Tabla 7).
    if nutriente == "K2O" and valor is not None and float(valor) > 0.8 and sombra == "medio":
        dosis = 0
    texto += f" × {f'{factor:g}'.replace('.', ',')} por {contexto}" if factor != 1 else ""
    return _redondear(dosis), texto


# ---------------------------------------------------------------------------
# 4. Etapa de LEVANTE (siembra → 18 meses): gramos por PLANTA según el análisis de suelo
#    LIB2022 Tabla 60 · MC2013 Tabla 5 · BT32 Tablas 6–8 · AT423 (plan general sin análisis)
# ---------------------------------------------------------------------------
MESES_LEVANTE = (2, 6, 10, 14, 18)
N_LEVANTE = {  # g de N por planta, por meses después de la siembra
    "bajo": {2: 7, 6: 9, 10: 12, 14: 14, 18: 16},   # MO ≤ 8 %  (total 58 g)
    "alto": {2: 5, 6: 7, 10: 9, 14: 12, 18: 14},    # MO > 8 %  (total 47 g)
}
P_LEVANTE = {2: 4, 10: 5, 18: 6}                    # g de P2O5 por planta si P ≤ 30 mg/kg
K_LEVANTE = {"muy_bajo": {10: 5, 18: 10},           # K ≤ 0,2 cmol/kg
             "bajo": {18: 10}}                      # 0,2 < K ≤ 0,4
MG_LEVANTE = {"muy_bajo": {10: 2, 18: 3},           # Mg ≤ 0,3 cmol/kg
              "bajo": {18: 3}}                      # 0,3 < Mg ≤ 0,9
P_CRITICO_LEVANTE = 30.0                            # mg/kg: por encima no se espera respuesta (BT32)
P_ARRANQUE_G = 4                                    # g de P2O5 al mes 2 si P > 30 pero el almácigo no recibió fósforo

# Composición de los fertilizantes simples del plan de levante (fracción del nutriente)
UREA_N, DAP_N, DAP_P2O5, KCL_K2O, KIESERITA_MGO, KIESERITA_S, OXIDO_MG_MGO = 0.46, 0.18, 0.46, 0.60, 0.25, 0.20, 0.88


def dosis_levante(mo=None, p=None, k=None, mg=None, almacigo_con_fosforo=None):
    """{nutriente: {mes: g/planta}} para los meses 2, 6, 10, 14 y 18 después de la siembra.

    Sin dato de un parámetro se usa la dosis más alta (plan general, AT423): MO ≤ 8 %, P ≤ 30, K ≤ 0,2, Mg ≤ 0,3.
    `almacigo_con_fosforo`: True si el almácigo recibió el fósforo recomendado (se omite la primera aplicación de P,
    BT32 §3.6); False si no lo recibió (se aplica el P de "arranque" aun con P alto).
    """
    n = N_LEVANTE["alto" if mo is not None and float(mo) > 8 else "bajo"]
    p_bajo = p is None or float(p) <= P_CRITICO_LEVANTE
    fosforo = dict(P_LEVANTE) if p_bajo else ({2: P_ARRANQUE_G} if almacigo_con_fosforo is False else {})
    if p_bajo and almacigo_con_fosforo:
        fosforo.pop(2, None)
    kv = None if k is None else float(k)
    potasio = K_LEVANTE["muy_bajo"] if kv is None or kv <= 0.2 else K_LEVANTE["bajo"] if kv <= 0.4 else {}
    mv = None if mg is None else float(mg)
    magnesio = MG_LEVANTE["muy_bajo"] if mv is None or mv <= 0.3 else MG_LEVANTE["bajo"] if mv <= 0.9 else {}
    return {"N": dict(n), "P2O5": fosforo, "K2O": dict(potasio), "MgO": dict(magnesio)}


def productos_por_planta(nutrientes):
    """Gramos de fertilizante simple por planta para un evento: {'N':7,'P2O5':4} -> urea, DAP, KCl, Kieserita.

    El N del DAP se descuenta de la urea (como en AT423 Tabla 2). El óxido de Mg se informa aparte porque se
    aplica separado (segrega al mezclarse).
    """
    dap = nutrientes.get("P2O5", 0) / DAP_P2O5
    urea = max(nutrientes.get("N", 0) - dap * DAP_N, 0) / UREA_N
    kcl = nutrientes.get("K2O", 0) / KCL_K2O
    mgo = nutrientes.get("MgO", 0)
    return {"urea": urea, "dap": dap, "kcl": kcl, "kieserita": mgo / KIESERITA_MGO,
            "oxido_mg": mgo / OXIDO_MG_MGO}


def calendario_levante(**analisis):
    """Lista de eventos del plan de levante: [{'mes', 'nutrientes', 'productos', 'mezcla_g'}], ordenada."""
    dosis = dosis_levante(**analisis)
    eventos = []
    for mes in MESES_LEVANTE:
        nutrientes = {nut: tabla[mes] for nut, tabla in dosis.items() if mes in tabla}
        if not nutrientes:
            continue
        prod = productos_por_planta(nutrientes)
        mezcla = prod["urea"] + prod["dap"] + prod["kcl"] + prod["kieserita"]
        eventos.append({"mes": mes, "nutrientes": nutrientes, "productos": prod, "mezcla_g": mezcla})
    return eventos


# ---------------------------------------------------------------------------
# 5. Renovación por ZOCA: g/planta a los 2 y 6 meses; desde el mes 12, como cafetal en producción
#    BT32 Tablas 9–11 · LIB2022
# ---------------------------------------------------------------------------
MESES_ZOCA = (2, 6)
N_ZOCA = {"bajo": {2: 14, 6: 16}, "alto": {2: 12, 6: 14}}  # MO ≤ 8 % / > 8 %
P_ZOCA = {6: 6}    # g P2O5 si P ≤ 30 mg/kg
K_ZOCA = {6: 10}   # g K2O si K ≤ 0,4 cmol/kg
INICIO_FERTILIZACION_ZOCA = "2 o 3 meses después del corte, luego de seleccionar los chupones (hasta 6 meses en algunos sitios)"


def calendario_zoca(mo=None, p=None, k=None):
    n = N_ZOCA["alto" if mo is not None and float(mo) > 8 else "bajo"]
    fosforo = P_ZOCA if p is None or float(p) <= P_CRITICO_LEVANTE else {}
    potasio = K_ZOCA if k is None or float(k) <= 0.4 else {}
    eventos = []
    for mes in MESES_ZOCA:
        nutrientes = {"N": n[mes]}
        if mes in fosforo:
            nutrientes["P2O5"] = fosforo[mes]
        if mes in potasio:
            nutrientes["K2O"] = potasio[mes]
        prod = productos_por_planta(nutrientes)
        eventos.append({"mes": mes, "nutrientes": nutrientes, "productos": prod,
                        "mezcla_g": prod["urea"] + prod["dap"] + prod["kcl"]})
    return eventos


# ---------------------------------------------------------------------------
# 6. Corrección de la acidez · encalado
#    BT32 Tablas 1–4, 12, 20–21 · MC2013 Tablas 18–22 · AT466 · LIB2022 Tablas 35–37
# ---------------------------------------------------------------------------
PH_OPTIMO = (5.0, 5.5)
AL_INOCUO = 1.0
# Dosis en gramos por hoyo (30×30×30 cm) o por planta, según pH y Ca intercambiable (Ca ≤ 1,5 | 1,5–3,0 | > 3,0)
CAL_SIEMBRA = [(4.0, (120, 100, 80)), (5.0, (100, 80, 60)), (5.5, (40, 0, 0))]   # en la siembra y a los 12 meses
CAL_ZOCA = [(4.0, (140, 120, 100)), (5.0, (120, 100, 80)), (5.5, (40, 0, 0))]    # 8 meses después de la zoca
# Producción: kg/ha cada 2 años, en el intermedio de dos fertilizaciones
CAL_PRODUCCION = [(4.0, (1400, 1200, 1000)), (4.5, (1200, 1000, 800)), (5.0, (1000, 800, 600)), (5.5, (400, 0, 0))]
CAL_MAX_G_PLANTA = 250          # no exceder por planta en producción (BT32 §3.8.4)
CAL_MAX_T_HA_JOVEN = 2.0        # más de 2 t/ha afecta cafetales jóvenes (BT32, Suárez de Castro y Rodríguez)
VOLUMEN_PILON_CC = 2000         # volumen del pilón del almácigo (bolsa 17 × 23 cm)
VOLUMEN_HOYO_BASE_CC = 27000    # hoyo de 30 × 30 × 30 cm
PRNT_MINIMO = 75                # % mínimo recomendado para café (REV73, citando a Malavolta)
CAL_PH_DOLOMITA_M3 = (1.0, 0.2) # 1 kg de caliza dolomítica por m³ de suelo sube el pH ≈ 0,2 (LIB2022, almácigo)
CAL_SUSTRATO_MAX_KG_M3 = 5.0    # tope prudente: el sobreencalamiento del sustrato reduce el crecimiento (LIB2022 Fig. 46)
MG_UMBRAL_FUENTE = 0.9          # cmol/kg: con Mg ≤ 0,9 se usa caliza dolomítica
P_UMBRAL_FUENTE = 30.0          # mg/kg


def _fila_cal(tabla, ph):
    return next((dosis for limite, dosis in tabla if ph <= limite), None)


def _columna_ca(ca):
    return 0 if ca is None or float(ca) <= 1.5 else 1 if float(ca) <= 3.0 else 2


def cal_por_hoyo(ph, ca, etapa="levante"):
    """g de cal por hoyo (30×30×30) o por planta. 0 si no hace falta encalar; None si no hay pH."""
    if ph is None:
        return None
    fila = _fila_cal(CAL_ZOCA if etapa == "zoca" else CAL_SIEMBRA, float(ph))
    return 0 if fila is None else fila[_columna_ca(ca)]


def cal_produccion_kg_ha(ph, ca, densidad=None):
    """kg/ha de cal cada 2 años (producción). Se limita a 250 g por planta si se conoce la densidad."""
    if ph is None:
        return None
    fila = _fila_cal(CAL_PRODUCCION, float(ph))
    dosis = 0 if fila is None else fila[_columna_ca(ca)]
    if dosis and densidad:
        dosis = min(dosis, CAL_MAX_G_PLANTA * int(densidad) / 1000)
    return dosis


def ajustar_cal_al_hoyo(g_hoyo_base, volumen_cc):
    """BT32 Tabla 3: [(VH − 2.000) × CCR] / 25.000. Para 25×25×30 cm (18.750 cc) 100 g pasan a 67 g."""
    return max(0, (volumen_cc - VOLUMEN_PILON_CC) * g_hoyo_base / (VOLUMEN_HOYO_BASE_CC - VOLUMEN_PILON_CC))


def volumen_hoyo_cc(largo, ancho, profundo):
    return largo * ancho * profundo


def fuente_de_cal(mg, p, produccion=False):
    """Elige la enmienda según Mg y P del suelo (BT32 Tablas 4 y 21). Devuelve (producto del catálogo, explicación)."""
    mg_bajo = mg is not None and float(mg) <= MG_UMBRAL_FUENTE
    if mg_bajo:
        return "dolomita", "Mg ≤ 0,9 cmol/kg: caliza dolomítica (aporta calcio y magnesio)."
    pv = None if p is None else float(p)
    if produccion:
        if pv is not None and pv <= 10:
            return "cal_agricola", ("Mg alto y P ≤ 10 mg/kg: Cenicafé sugiere roca fosfórica acidulada o escorias Thomas "
                                    "(≥ 10 % de P₂O₅ asimilable). Debe cotizarse aparte; el plan costea cal agrícola.")
        if pv is not None and pv <= 20:
            return "cal_agricola", ("Mg alto y P entre 10 y 20 mg/kg: Cenicafé sugiere roca fosfórica de baja concentración "
                                    "(< 10 % de P₂O₅). Debe cotizarse aparte; el plan costea cal agrícola.")
    elif pv is not None and pv <= P_UMBRAL_FUENTE:
        return "cal_agricola", ("Mg alto y P ≤ 30 mg/kg: Cenicafé sugiere una enmienda con fósforo (roca fosfórica, Calfos "
                                "o escorias Thomas). Debe cotizarse aparte; el plan costea cal agrícola.")
    return "cal_agricola", "Mg y P altos: cal agrícola (carbonato de calcio)."


def dolomita_para_sustrato(ph):
    """kg de caliza dolomítica por m³ de suelo para el sustrato del almácigo (LIB2022: 1 kg/m³ sube el pH 0,2)."""
    if ph is None:
        return None
    dosis = (5.0 - float(ph)) / CAL_PH_DOLOMITA_M3[1] * CAL_PH_DOLOMITA_M3[0]
    return min(max(0.0, round(dosis, 1)), CAL_SUSTRATO_MAX_KG_M3)


# ---------------------------------------------------------------------------
# 7. Germinador y almácigo · establecimiento en el hoyo
#    BT32 §3.4–3.6 · LIB2022 «Manejo de la nutrición en la etapa de almácigo / establecimiento»
# ---------------------------------------------------------------------------
GERMINADOR_MESES = 2
ALMACIGO_MESES = (4, 6)
BOLSA_CM = (17, 23)                # bolsa recomendada (ancho × alto)
BOLSA_CC = VOLUMEN_PILON_CC
SUSTRATO_PULPA_1_A_1 = 1           # suelo : pulpa descompuesta, en volumen
SUSTRATO_OTROS_3_A_1 = 3           # suelo : lombrinaza, gallinaza, pollinaza, estiércol o cenichaza
SUSTRATO_AMPLIADO = (6, 9)         # relaciones suelo:abono si el abono no está maduro
P_ALMACIGO_G = 2.0                 # g de P2O5 por bolsa (17 × 23 cm)
N_ALMACIGO_MAX_BENEFICO = 0.6      # g de N por planta: ≤ 0,6 beneficia; > 1,0 es tóxico
N_ALMACIGO_TOXICO = 1.0
K_ALMACIGO_MAX = 2.0               # g de K2O por planta aplicados en superficie; incorporados perjudican
PULPA_HOYO_KG = (3, 6)             # kg de pulpa descompuesta por hoyo de 30×30×30 en suelos pobres en MO
PULPA_MO_BAJA = 6.0                # % de MO: por debajo se recomiendan abonos orgánicos


def fosforo_almacigo():
    """Plan de fósforo del almácigo: un solo evento de 2 g P2O5/bolsa o dos de 1 g (LIB2022); DAP o MAP."""
    return {"p2o5_g": P_ALMACIGO_G, "dap_g": P_ALMACIGO_G / DAP_P2O5, "n_dap_g": P_ALMACIGO_G / DAP_P2O5 * DAP_N,
            "map_g": P_ALMACIGO_G / 0.53, "n_map_g": P_ALMACIGO_G / 0.53 * 0.11}


def sustrato_almacigo(bolsas, proporcion_suelo=1):
    """m³ de suelo y de abono orgánico para llenar `bolsas` (≈ 2 L por bolsa) en proporción suelo:abono."""
    total = bolsas * BOLSA_CC / 1_000_000
    return {"total_m3": total, "suelo_m3": total * proporcion_suelo / (proporcion_suelo + 1),
            "abono_m3": total / (proporcion_suelo + 1)}


# Abonos orgánicos: composición media (% base seca) · MC2013 Tabla 4 (Sadeghian et al., 2010)
ABONOS_ORGANICOS = [
    # nombre, pH, N, P, K, Ca, Mg (%), humedad (%)
    ("Pulpa descompuesta", 5.9, 2.99, 0.19, 2.52, 1.74, 0.40, 58),
    ("Lombrinaza", 6.6, 2.62, 0.41, 2.08, 1.81, 0.40, 61),
    ("Gallinaza", 8.4, 1.49, 1.81, 2.21, 12.28, 0.88, 18),
    ("Pollinaza", 8.7, 2.07, 2.20, 3.03, 5.80, 0.91, 39),
    ("Bovinaza", 8.0, 1.53, 0.69, 1.96, 1.93, 0.81, 39),
    ("Porquinaza", None, 2.21, 1.65, 1.15, 5.40, 1.00, None),
    ("Bocashi", 7.9, 1.31, 1.04, 0.97, 4.02, 0.79, 41),
]
# Aporte de la pulpa fresca (kg) por 100 @ de c.p.s. (1.250 kg): 2.700 kg de pulpa fresca · BT32 Tabla 23
PULPA_APORTE_100_ARROBAS = {"N": 10.2, "P2O5": 1.4, "K2O": 23.8, "CaO": 2.2, "MgO": 0.8, "SO4": 0.4}
PULPA_DOSIS_PRODUCCION_KG = (6, 12)      # kg/árbol/año de pulpa descompuesta (BT32)
LOMBRINAZA_DOSIS_PRODUCCION_KG = (2, 3)  # kg/árbol/año (en cafetales a libre exposición con 10.000 plantas/ha)
ORGANICO_LEVANTE_KG = (4, 6)             # kg/planta/año durante los dos primeros años (LIB2022)
LOMBRINAZA_LEVANTE_KG = (1, 2)           # kg/planta/año (BT32)


# ---------------------------------------------------------------------------
# 8. Época, fraccionamiento y forma de aplicación
#    BT32 §3.8.5–3.8.7 · MC2013 · LIB2022 «Épocas de fertilización»
# ---------------------------------------------------------------------------
LLUVIA_CATEGORIAS = [(1500, "baja"), (2500, "media"), (3500, "alta"), (None, "muy alta")]


def categoria_lluvia(mm_anuales):
    return next(nombre for limite, nombre in LLUVIA_CATEGORIAS if limite is None or mm_anuales < limite)


def fracciones_recomendadas(mm_anuales):
    """2 aplicaciones (≈ cada 6 meses) en zonas secas o años 'El Niño'; 3 (≈ cada 4 meses) en zonas lluviosas."""
    return 3 if mm_anuales >= 2500 else 2


# Lluvia muy alta (> 3.500 mm en años normales): se puede subir ≈ 25 % la cantidad de nutrientes por lavado y no se
# fertiliza en los meses de mayor lluvia (LIB2022 «Épocas de fertilización»).
LLUVIA_MUY_ALTA_MM, AUMENTO_LLUVIA_MUY_ALTA = 3500, 0.25
# Sin datos de lluvia de la finca: épocas de ejemplo para la zona centro del país (AT424): 1.ª entre marzo y abril,
# 2.ª entre agosto y septiembre y 3.ª en diciembre. (mes, día) en la mitad de cada ventana.
EPOCAS_ZONA_CENTRO = {2: [(4, 1), (9, 1)], 3: [(4, 1), (9, 1), (12, 15)]}
# Zona unimodal: la primera adición con la entrada de las aguas y la última dos meses antes de que terminen (LIB2022).
UNIMODAL_MESES_ANTES_DEL_FIN = 2

# Regla de oportunidad: suelo húmedo en los primeros 5–10 cm y alta probabilidad de que lo siga estando 2 meses.
SEPARACION_CAL_NITROGENO_SEMANAS = 4   # AT466 sugiere encalar ≈ 2 meses antes o después de fertilizar
# La efectividad de la fertilización se revisa con el diagnóstico visual de las plantas (AT478) y con un nuevo análisis
# de suelo 3 a 4 meses después de fertilizar (BT32). Cenicafé no publica tiempos de recuperación de las hojas.
MUESTREO = {"submuestras_ha": (5, 6), "profundidad_cm": 20, "peso_kg": 1.0, "meses_tras_fertilizar": (3, 4),
            "envio_dias": (4, 5), "costo_cop_2008": 40000}
# ---------------------------------------------------------------------------
# 9. Composición de los fertilizantes (fracción del nutriente) · MC2013 Tabla 16 · AT424 Tabla 6 · AT478
#    Sólo productos que Cenicafé lista para café. El sulfato de magnesio que cita AT478 es la kieserita (25 % MgO).
# ---------------------------------------------------------------------------
COMPOSICION_FERTILIZANTES = {
    "urea": {"N": 0.46},
    "nitron": {"N": 0.26},                                  # Nitrón (nitrato de amonio cálcico)
    "sulfato_amonio": {"N": 0.21, "S": 0.24},
    "dap": {"N": 0.18, "P2O5": 0.46},
    "map": {"N": 0.11, "P2O5": 0.53},
    "kcl": {"K2O": 0.60},
    "sop": {"K2O": 0.50, "S": 0.17},                        # sulfato de potasio
    "kieserita": {"MgO": 0.25, "S": 0.20},
    "oxido_magnesio": {"MgO": 0.88},
    "borax": {"B": 0.11},                                   # AT478: bórax 11 % B, borato 48 15 % B, Solubor 20 % B
    "compuesto_cafe": {"N": 0.17, "P2O5": 0.06, "K2O": 0.18, "MgO": 0.02, "S": 0.02, "B": 0.002},   # 17-6-18-2
    "compuesto_25_4_24": {"N": 0.25, "P2O5": 0.04, "K2O": 0.24},
}

# ---------------------------------------------------------------------------
# 10. Severidad de una deficiencia: se juzga en CAMPO por la frecuencia de los síntomas en el lote, no en una foto.
#     LIB2022 Tabla 56 · MC2013 · AT478 Tabla 1 (Sadeghian, 2013)
# ---------------------------------------------------------------------------
FRECUENCIA_SINTOMAS = [
    ("muy_frecuente", "Muy frecuentes · en muchas plantas del lote", "Deficiencia severa",
     "Nutrición muy deficiente: la producción relativa es muy baja."),
    ("ocasional", "Ocasionales · en algunas plantas", "Deficiencia latente",
     "Nutrición deficiente: la producción relativa es baja aunque casi no se vean síntomas."),
    ("rara", "Rara vez · casos aislados", "Sin deficiencia general",
     "Con síntomas raros Cenicafé considera la nutrición correcta: se recomienda revisar esa planta (raíz, plagas, daño)."),
]
SIN_EVALUAR = "Sin evaluar en campo"


def severidad_por_frecuencia(frecuencia):
    """(severidad, explicación) según LIB2022 Tabla 56; (SIN_EVALUAR, None) si no se ha respondido."""
    for clave, _, severidad, texto in FRECUENCIA_SINTOMAS:
        if clave == frecuencia:
            return severidad, texto
    return SIN_EVALUAR, None


# Análisis foliar (MC2013 Tabla 25): rangos normales
FOLIAR_NORMAL = [("Nitrógeno (N)", "2,30 – 2,80 %"), ("Fósforo (P)", "0,10 – 0,18 %"), ("Potasio (K)", "1,50 – 2,00 %"),
                 ("Calcio (Ca)", "0,50 – 1,30 %"), ("Magnesio (Mg)", "0,30 – 0,40 %"), ("Azufre (S)", "0,17 – 0,22 %"),
                 ("Manganeso (Mn)", "150 – 220 mg/kg"), ("Hierro (Fe)", "90 – 140 mg/kg"), ("Boro (B)", "40 – 60 mg/kg")]

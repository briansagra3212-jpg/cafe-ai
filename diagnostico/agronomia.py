"""Motor de recomendaciones agronómicas para deficiencias nutricionales en café.

Convierte un diagnóstico (clase + confianza + verificación de campo) y el contexto de la finca (área del lote, densidad,
etapa, sombra, análisis de suelo) en un plan de manejo cuantificado:
  - opciones de corrección (al suelo, enmienda) con productos alternativos,
  - dosis por hectárea, total del lote y gramos por planta,
  - fraccionamiento, calendario con fechas y costo estimado,
  - interpretación del análisis de suelo y encalado,
  - diagnóstico diferencial con verificación de síntomas en campo,
  - prioridad, efectividad del tratamiento (fotos de seguimiento) y lista de compras.

Todas las dosis y rangos salen de los documentos oficiales de Cenicafé / FNC reunidos en `cenicafe.py`
(Boletín Técnico 32, Manual del cafetero 2013, Nutrición del café 2022, Avances Técnicos 423, 424, 466 y 478).
No reemplazan la recomendación de un ingeniero agrónomo.
"""
import math
from datetime import timedelta

from django.utils import timezone

from . import cenicafe, precios as precios_oficiales
from .inference import DISPLAY_LABELS, NUTRIENT_INFO

AVISO_LEGAL = ("Recomendación orientativa basada en los criterios técnicos publicados por Cenicafé y la Federación "
               "Nacional de Cafeteros. Confírmala con un análisis de suelo y con un ingeniero agrónomo antes de aplicar.")


def fmt(valor):
    """Número con coma decimal para textos en español: 76.8 -> '76,8'."""
    return f"{valor:g}".replace(".", ",") if isinstance(valor, float) else str(valor)


# ---------------------------------------------------------------------------
# Catálogo de productos que Cenicafé lista para café (MC2013 Tabla 16, AT424 Tabla 6, AT478).
# ley = fracción del nutriente declarado en "nutriente" (como óxido cuando aplica).
# precio_kg = respaldo sólo si no hay precio del DANE ni del usuario (ver precios.py: se marca «sin fuente oficial»).
# ---------------------------------------------------------------------------
_C = cenicafe.COMPOSICION_FERTILIZANTES
PRODUCTOS = {
    "urea": {"nombre": "Urea", "grado": "46 % N", "nutriente": "N", "ley": _C["urea"]["N"], "precio_kg": 3000, "bulto": 50},
    "nitron": {"nombre": "Nitrón (nitrato de amonio cálcico)", "grado": "26 % N", "nutriente": "N", "ley": _C["nitron"]["N"], "precio_kg": 2800, "bulto": 50},
    "sulfato_amonio": {"nombre": "Sulfato de amonio", "grado": "21 % N + 24 % S", "nutriente": "N", "ley": _C["sulfato_amonio"]["N"], "precio_kg": 2600, "bulto": 50},
    "dap": {"nombre": "DAP (fosfato diamónico)", "grado": "18-46-0", "nutriente": "P₂O₅", "ley": _C["dap"]["P2O5"], "precio_kg": 3800, "bulto": 50},
    "roca_fosforica": {"nombre": "Roca fosfórica", "grado": "28 % P₂O₅ total, liberación lenta", "nutriente": "P₂O₅", "ley": 0.28, "precio_kg": 1200, "bulto": 50},
    "kcl": {"nombre": "Cloruro de potasio (KCl)", "grado": "60 % K₂O", "nutriente": "K₂O", "ley": _C["kcl"]["K2O"], "precio_kg": 3200, "bulto": 50},
    "sop": {"nombre": "Sulfato de potasio", "grado": "50 % K₂O + 17 % S", "nutriente": "K₂O", "ley": _C["sop"]["K2O"], "precio_kg": 6000, "bulto": 50},
    "kieserita": {"nombre": "Kieserita (sulfato de magnesio)", "grado": "25 % MgO + 20 % S", "nutriente": "MgO", "ley": _C["kieserita"]["MgO"], "precio_kg": 2800, "bulto": 50},
    "oxido_magnesio": {"nombre": "Óxido de magnesio", "grado": "88 % MgO · se aplica aparte", "nutriente": "MgO", "ley": _C["oxido_magnesio"]["MgO"], "precio_kg": 4500, "bulto": 25},
    "borax": {"nombre": "Bórax", "grado": "11 % B", "nutriente": "B", "ley": _C["borax"]["B"], "precio_kg": 9000, "bulto": 25},
    "dolomita": {"nombre": "Cal dolomita", "grado": "≈ 30 % CaO + 18 % MgO", "nutriente": "enmienda", "ley": 1, "precio_kg": 600, "bulto": 50},
    "cal_agricola": {"nombre": "Cal agrícola (CaCO₃)", "grado": "≈ 50 % CaO", "nutriente": "enmienda", "ley": 1, "precio_kg": 550, "bulto": 50},
    "yeso": {"nombre": "Yeso agrícola (sulfato de calcio)", "grado": "20–30 % CaO + 15 % S", "nutriente": "enmienda", "ley": 1, "precio_kg": 700, "bulto": 50},
}

# Incompatibilidades de mezcla (BT32 §3.8.7, AT466, MC2013).
INCOMPATIBLES = [
    ({"urea", "sulfato_amonio", "nitron", "dap"}, {"dolomita", "cal_agricola"},
     "No se debe mezclar la cal con fertilizantes nitrogenados ni fosfóricos: se pierde nitrógeno por volatilización y el fósforo "
     "se vuelve insoluble. Deben separarse al menos 4 semanas (Cenicafé sugiere encalar unos 2 meses antes o después de fertilizar)."),
]

# ---------------------------------------------------------------------------
# Tratamiento de cada deficiencia según Cenicafé. Las dosis NO se inventan:
#  - etapa de producción: se leen de las tablas por análisis de suelo (cenicafe.dosis_produccion);
#  - levante (y zoca el primer año): gramos por planta de AT478 («Corrección»);
#  - Fe y Mn no se corrigen con producto sino manejando el pH.
# La fertilización foliar NO se recomienda: Cenicafé no ha demostrado beneficio en la producción (BT32, MC2013, LIB2022)
# y para el hierro la desaconseja expresamente por su baja eficiencia (AT478).
# ---------------------------------------------------------------------------
TRATAMIENTOS = {
    "nitrogen-N": {
        "nutriente": "N", "fuentes": ["AT478", "BT32", "MC2013"],
        "levante": {"g_planta": 30, "fracciones": 3, "intervalo": 120, "productos": ["urea", "nitron", "sulfato_amonio"]},
        "produccion": {"fracciones": 2, "intervalo": 180, "productos": ["urea", "nitron", "sulfato_amonio"]},
        "como": "Se aplica al voleo en el plato del árbol, sin quitar la hojarasca, con el suelo húmedo en los primeros 5–10 cm y "
                "lluvia probable en los dos meses siguientes. En plantas jóvenes se ubica cerca del tallo sin tocarlo. "
                "La dosis sale de la materia orgánica del suelo: a menos materia orgánica, más nitrógeno.",
    },
    "phosphorus-P": {
        "nutriente": "P2O5", "fuentes": ["AT478", "BT32", "LIB2022"],
        "levante": {"g_planta": 10, "fracciones": 2, "intervalo": 120, "productos": ["dap", "roca_fosforica"]},
        "produccion": {"fracciones": 1, "intervalo": 0, "productos": ["dap", "roca_fosforica"]},
        "como": "Localizado en la zona de raíces: el fósforo casi no se mueve en el suelo. El DAP es la fuente más usada y aporta "
                "también nitrógeno; descuéntalo de la urea. La roca fosfórica actúa lento y solo en suelos ácidos.",
    },
    "potassium-K": {
        "nutriente": "K2O", "fuentes": ["AT478", "BT32", "MC2013"],
        "levante": {"g_planta": 10, "fracciones": 2, "intervalo": 120, "productos": ["kcl", "sop"]},
        "produccion": {"fracciones": 2, "intervalo": 180, "productos": ["kcl", "sop"]},
        "como": "Se fracciona con el suelo húmedo. El potasio es el segundo nutriente en importancia después del nitrógeno; "
                "se prefiere sulfato de potasio si además se requiere azufre. No se debe exceder la dosis: el exceso de potasio induce "
                "deficiencia de magnesio.",
    },
    "magnesium-Mg": {
        "nutriente": "MgO", "fuentes": ["AT478", "BT32", "LIB2022"],
        "levante": {"g_planta": 5, "fracciones": 2, "intervalo": 120, "productos": ["kieserita", "oxido_magnesio"]},
        "produccion": {"fracciones": 2, "intervalo": 180, "productos": ["kieserita", "oxido_magnesio"]},
        "como": "Al suelo, en el plato. Si el pH es menor de 5,0, la caliza dolomítica corrige la acidez y aporta magnesio a la vez. "
                "Conviene reducir el potasio: compite con el magnesio. La kieserita se puede mezclar con urea, DAP y KCl; el óxido de "
                "magnesio (88 % MgO), más fino, se aplica por aparte.",
        "manejo": ["Se recomienda racionalizar la fertilización potásica y nitrogenada: el exceso de K agrava la deficiencia de Mg."],
    },
    "calcium-Ca": {
        "nutriente": "Ca", "fuentes": ["AT478", "BT32", "AT466"],
        "como": "El calcio se aporta corrigiendo la acidez con cal según el análisis de suelo. No reemplaces la cal por nitrato de "
                "calcio ni por «cales líquidas»: no corrigen el pH ni el aluminio.",
    },
    "boron-B": {
        "nutriente": "B", "fuentes": ["AT478", "LIB2022"],
        "levante": {"g_planta": 0.3, "fracciones": 2, "intervalo": 120, "productos": ["borax"]},
        "produccion": {"fracciones": 2, "intervalo": 150, "productos": ["borax"]},
        "como": "Se distribuye de forma muy uniforme y en dos aplicaciones: el margen entre deficiencia y toxicidad es estrecho. "
                "En levante Cenicafé sugiere 0,2–0,4 g de B por planta según la edad. Fuentes: bórax (11 % B), borato 48 (15 % B) "
                "y Solubor (20 % B). No se debe repetir sin análisis.",
        "manejo": ["La deficiencia de boro se previene con materia orgánica, conservación del suelo y B en el plan en suelos "
                   "pobres en materia orgánica y con B bajo (< 0,2 mg/kg)."],
    },
    "iron-Fe": {
        "nutriente": "Fe", "fuentes": ["AT478"],
        "manejo": [
            "Cenicafé no recomienda la aplicación foliar de hierro: su eficiencia es baja.",
            "La causa suele estar en el suelo: pH cercano a 7,0, exceso de agua y mala aireación, dosis altas de cal o uso de "
            "glifosato. Se recomienda revisar el pH y el drenaje, y evitar el sobre-encalamiento.",
            "Si el pH es alto, los fertilizantes nitrogenados acidificantes, en particular el sulfato de amonio, ayudan a bajarlo "
            "y aumentan la disponibilidad de hierro.",
        ],
    },
    "manganese-Mn": {
        "nutriente": "Mn", "fuentes": ["AT478"],
        "manejo": [
            "Es una deficiencia poco frecuente: suele aparecer en áreas pequeñas con pH cercano a la neutralidad (por ejemplo, "
            "donde se arrojan cenizas cerca de las viviendas).",
            "La clave es evitar que el pH supere 5,5: no se debe encalar sin análisis de suelo ni en exceso.",
            "Si el área afectada es considerable, baja el pH con sulfato de amonio o flor de azufre.",
        ],
    },
}
CAMPO_SUELO = {"N": "materia_organica", "P2O5": "fosforo", "K2O": "potasio", "MgO": "magnesio"}

PRECAUCIONES_GENERALES = [
    "Usar guantes, gafas y tapabocas al manipular y aplicar fertilizantes.",
    "Aplicar con el suelo húmedo en los primeros 5–10 cm y con alta probabilidad de lluvia en los siguientes dos meses; evitar los aguaceros fuertes inmediatos.",
    "Esparcir al voleo en el plato del árbol sin quitar la hojarasca (con la cal sí: limpiar el plato antes); el plato debe estar libre de arvenses agresivas.",
    "Mezclar los fertilizantes el mismo día de aplicarlos: son sales y se humedecen con el aire.",
]
PRECAUCIONES = {
    "boron-B": ["El boro es tóxico con pequeños excesos: no repetir aplicaciones sin análisis de suelo o de tejido."],
    "iron-Fe": ["No encalar: el pH alto empeora la disponibilidad de hierro.", "Revisar el drenaje; el encharcamiento induce la clorosis."],
    "manganese-Mn": ["No encalar si el pH supera 5,5: reduce la disponibilidad de manganeso."],
    "potassium-K": ["Un exceso de potasio puede inducir deficiencia de magnesio: respeta la dosis."],
    "calcium-Ca": ["El exceso de cal causa clorosis por falta de hierro y manganeso y es muy difícil de revertir: no exceder la dosis y aplicarla completa (fraccionarla la hace menos efectiva)."],
    "nitrogen-N": ["Fraccionar el nitrógeno reduce pérdidas. La urea acidifica el suelo (el sulfato de amonio lo hace el doble): usar solo la dosis necesaria."],
    "magnesium-Mg": ["Si el potasio del suelo es alto (> 0,8 cmol/kg), una fuente soluble de magnesio cada año es más efectiva que cambiar las relaciones del suelo."],
}

# ---------------------------------------------------------------------------
# Diagnóstico diferencial: preguntas de campo y respuesta esperada por deficiencia.
# ---------------------------------------------------------------------------
# Síntomas de cada deficiencia según AT478 (Cenicafé, 2017).
PREGUNTAS = {
    "viejas": "¿Los síntomas aparecen primero en las hojas viejas (bajeras o de la zona productiva)?",
    "nuevas": "¿Los síntomas aparecen en hojas nuevas o brotes?",
    "general": "¿La hoja se pone amarilla de forma pareja, incluidas las nervaduras?",
    "intervenal": "¿El amarillamiento es entre nervaduras, que siguen verdes?",
    "bordes": "¿Hay necrosis (tejido seco) en la punta y los bordes de la hoja?",
    "deformes": "¿Hay hojas nuevas curvadas hacia abajo, con bordes ondulados, o brotes y yemas muertos?",
    "bronce": "¿Hay manchas rojizas en hojas viejas con amarillamiento desigual?",
    "grandes": "¿Las hojas nuevas salen más grandes de lo normal, verde claro parejo y con nervaduras algo más oscuras?",
    "humedo": "¿El suelo se encharca, se encaló en exceso o se usa glifosato cerca de la planta?",
}
ESPERADO = {
    "nitrogen-N": {"viejas": True, "general": True, "intervenal": False, "nuevas": False},
    "phosphorus-P": {"viejas": True, "bronce": True, "general": False},
    "potassium-K": {"viejas": True, "bordes": True, "general": False},
    "magnesium-Mg": {"viejas": True, "intervenal": True, "bordes": False},
    "calcium-Ca": {"nuevas": True, "deformes": True, "viejas": False},
    "boron-B": {"nuevas": True, "deformes": True, "viejas": False},
    "iron-Fe": {"nuevas": True, "intervenal": True, "humedo": True, "grandes": False},
    "manganese-Mn": {"nuevas": True, "grandes": True, "intervenal": False},
    "healthy": {"general": False, "bordes": False, "deformes": False, "intervenal": False},
}

# Rangos del análisis de suelo para café (0–20 cm): ver cenicafe.RANGOS_SUELO (Cenicafé, LIB2022 Tabla 54).
RANGOS_SUELO = cenicafe.RANGOS_SUELO
DENSIDAD_REFERENCIA = 5000


def textos_vigentes(diagnostico):
    """Reemplaza en memoria la causa y el plan guardados por los textos actuales revisados contra AT478."""
    from .inference import CAUSES, PLANS
    clave = clave_de(diagnostico.deficiencia)
    if clave in CAUSES:
        diagnostico.causa_probable, diagnostico.plan_accion = CAUSES[clave], PLANS[clave]
    return diagnostico


def clave_de(deficiencia):
    """Clave interna ('iron-Fe') a partir del texto guardado; acepta también etiquetas antiguas en inglés."""
    texto = (deficiencia or "").strip()
    for clave, nombre in DISPLAY_LABELS.items():
        if texto == nombre or texto.lower() == clave.lower():
            return clave
    return ""


def _num(valor):
    return float(valor) if valor is not None else None


def _redondear(valor, paso=None):
    if paso:
        return round(valor / paso) * paso
    if valor >= 100:
        return round(valor)
    if valor >= 10:
        return round(valor, 1)
    return round(valor, 2)


# ---------------------------------------------------------------------------
# Suelo
# ---------------------------------------------------------------------------

def _encalado(valores, etapa, densidad):
    """Dosis de cal según pH y calcio (Cenicafé: BT32 Tablas 2, 12 y 20; MC2013 Tablas 20–22).

    Devuelve un dict con la dosis o None si no hace falta encalar.
    """
    ph, ca = valores.get("ph"), valores.get("calcio")
    if ph is None or ph > cenicafe.PH_OPTIMO[1]:
        return None
    producto, fuente_txt = cenicafe.fuente_de_cal(valores.get("magnesio"), valores.get("fosforo"),
                                                  produccion=etapa == "produccion")
    ph_txt, ca_txt = fmt(float(round(ph, 2))), (fmt(float(round(ca, 2))) if ca is not None else None)
    base = f"pH {ph_txt}" + (f" y calcio {ca_txt} cmol/kg" if ca_txt else "") + " — la acidez limita la absorción de nutrientes."
    if etapa == "produccion":
        kg_ha = cenicafe.cal_produccion_kg_ha(ph, ca, densidad)
        if not kg_ha:
            return None
        return {"kg_ha": kg_ha, "t_ha": round(kg_ha / 1000, 2), "g_planta": round(kg_ha * 1000 / max(densidad, 1)),
                "producto": producto, "motivo": base, "fuente": fuente_txt, "frecuencia": "cada 2 años",
                "momento": "En el intermedio de dos fertilizaciones, con el plato limpio de arvenses y hojarasca.",
                "calculo": f"Cenicafé (BT32 Tabla 20): {int(kg_ha):,} kg/ha de cal cada 2 años según pH y calcio; máximo "
                           f"{cenicafe.CAL_MAX_G_PLANTA} g por planta.".replace(",", "."),
                "fraccionar": False}
    g = cenicafe.cal_por_hoyo(ph, ca, etapa)
    if not g:
        return None
    kg_ha = g * densidad / 1000
    cuando = ("8 meses después de la zoca" if etapa == "zoca"
              else "al sembrar (incorporada en el hoyo) y de nuevo a los 12 meses (en superficie, sobre el plato)")
    return {"kg_ha": kg_ha, "t_ha": round(kg_ha / 1000, 2), "g_planta": g, "producto": producto, "motivo": base,
            "fuente": fuente_txt, "frecuencia": "una vez" if etapa == "zoca" else "2 veces (siembra y 12 meses)",
            "momento": f"{cuando.capitalize()}.",
            "calculo": f"Cenicafé ({'BT32 Tabla 12' if etapa == 'zoca' else 'BT32 Tabla 2'}): {g} g de cal por planta "
                       f"(hoyo de 30×30×30 cm) según pH y calcio.",
            "fraccionar": False}


def interpretar_suelo(analisis, etapa="produccion", densidad=DENSIDAD_REFERENCIA):
    """Nivel de cada parámetro, relaciones entre bases y necesidad de encalado (criterios de Cenicafé)."""
    if not analisis:
        return None
    filas, niveles, valores, alertas = [], {}, {}, []
    for campo, nombre, unidad, bajo, alto, clave in cenicafe.RANGOS_SUELO:
        valor = _num(getattr(analisis, campo, None))
        if valor is None:
            continue
        nivel = cenicafe.nivel_suelo(campo, valor)
        valores[campo] = valor
        filas.append({"campo": campo, "nombre": nombre, "valor": valor, "unidad": unidad, "nivel": nivel,
                      "rango": cenicafe.rango_texto(campo), "informativo": campo in cenicafe.INFORMATIVOS})
        if clave:
            niveles[clave] = nivel
    ph, al = valores.get("ph"), valores.get("aluminio")
    ca, mg, k = valores.get("calcio"), valores.get("magnesio"), valores.get("potasio")

    extra = []
    derivados = cenicafe.cice_y_saturacion(ca, mg, k, al)
    if derivados:
        extra.append({"campo": "cice", "nombre": "CICE (Ca+Mg+K+Al)", "valor": derivados["cice"], "unidad": "cmol/kg",
                      "nivel": cenicafe.nivel_cice(derivados["cice"]), "rango": "3 – 6", "informativo": False})
        if al is not None and derivados["sat_al"] is not None:
            extra.append({"campo": "sat_al", "nombre": "Saturación de aluminio", "valor": derivados["sat_al"], "unidad": "%",
                          "nivel": cenicafe.nivel_sat_al(derivados["sat_al"]), "rango": "≤ 30", "informativo": False})
            if derivados["sat_al"] > 30:
                alertas.append(f"Saturación de aluminio {fmt(round(derivados['sat_al'], 1))} %: por encima de 30 % el "
                               "rendimiento del cafetal se reduce de forma significativa.")
    filas += extra

    relaciones = []
    if ca and mg:
        r = ca / mg
        relaciones.append({"nombre": "Ca/Mg", "valor": fmt(round(r, 1)), "ideal": "≈ 3 (ref. 6:2:1)",
                           "estado": "adecuado" if cenicafe.CA_MG_BAJA <= r <= cenicafe.CA_MG_ALTA else "desbalance"})
        if r > cenicafe.CA_MG_ALTA:
            alertas.append("Relación Ca/Mg mayor de 6: puede afectar la absorción de magnesio.")
        elif r < cenicafe.CA_MG_BAJA:
            alertas.append("Relación Ca/Mg menor de 1,5: puede afectar la absorción de calcio.")
    if mg and k:
        relaciones.append({"nombre": "Mg/K", "valor": fmt(round(mg / k, 1)), "ideal": "ref. 2", "estado": "referencia"})
    if ca and k:
        relaciones.append({"nombre": "Ca/K", "valor": fmt(round(ca / k, 1)), "ideal": "ref. 6", "estado": "referencia"})
    if k is not None and mg is not None and k > 0.8 and mg <= 0.9:
        alertas.append("Potasio alto (> 0,8 cmol/kg) con magnesio bajo o medio: el potasio compite con el magnesio. "
                       "Se recomienda suspender o reducir el potasio y aplicar una fuente soluble de magnesio.")

    if ph is not None and ph > cenicafe.PH_OPTIMO[1]:
        alertas.append(f"pH {fmt(float(round(ph, 2)))}: por encima de 5,5 se reduce la disponibilidad de hierro, manganeso, zinc y "
                       "boro. No se debe encalar; Cenicafé señala que el sulfato de amonio ayuda a bajar el pH.")
    if al is not None and al > cenicafe.AL_INOCUO:
        alertas.append(f"Aluminio {fmt(float(round(al, 2)))} cmol/kg: sobre 1,0 hay riesgo de toxicidad. En suelos de origen "
                       "volcánico el laboratorio suele sobreestimarlo; conviene guiarse por el pH.")
    mo = valores.get("materia_organica")
    if mo is not None and mo < cenicafe.PULPA_MO_BAJA:
        alertas.append(f"Materia orgánica {fmt(float(round(mo, 1)))} %: por debajo de 6 % Cenicafé recomienda aplicar pulpa de café "
                       "descompuesta u otros abonos orgánicos para mejorar el suelo.")
    if "boro" in valores and valores["boro"] < cenicafe.RANGO["boro"][3]:
        alertas.append("Boro bajo (< 0,2 mg/kg): se incluye en el plan de fertilización. Cenicafé considera los rangos de "
                       "micronutrientes meramente informativos.")

    encalado = _encalado(valores, etapa, densidad)
    if encalado is None and ph is not None and cenicafe.PH_OPTIMO[0] <= ph <= cenicafe.PH_OPTIMO[1] and (ca is None or ca > 1.5):
        alertas.append("pH y calcio adecuados: Cenicafé no recomienda encalar.")
    elif encalado is None and ph is not None and ph > cenicafe.PH_OPTIMO[1] and ca is not None and ca < 1.5:
        alertas.append("Calcio bajo con pH alto: no se usa cal; Cenicafé recomienda yeso agrícola (≈ 350 kg/ha/año).")
    return {"analisis": analisis, "filas": filas, "niveles": niveles, "valores": valores, "relaciones": relaciones,
            "alertas": alertas, "encalado": encalado, "etapa": etapa}


# ---------------------------------------------------------------------------
# Corrección de deficiencias
# ---------------------------------------------------------------------------

def _contexto(diagnostico):
    finca, lote = diagnostico.finca, diagnostico.lote
    if lote and finca:
        area, alcance = float(finca.area_por_lote_ha), f"{lote.etiqueta} (L{lote.numero})"
    elif finca:
        area, alcance = float(finca.area_ha), f"toda la finca {finca.nombre}"
    else:
        area, alcance = 1.0, "1 hectárea de referencia"
    densidad = finca.densidad if finca else DENSIDAD_REFERENCIA
    etapa = finca.etapa if finca else "produccion"
    sombra = finca.sombra if finca else "muy_bajo"
    return {"area_ha": round(area, 2), "alcance": alcance, "densidad": densidad, "plantas": round(area * densidad),
            "etapa": etapa, "etapa_nombre": dict(getattr(finca, "ETAPAS", [])).get(etapa, "Producción"),
            "sombra": sombra, "tiene_finca": bool(finca), "tiene_lote": bool(lote)}


def _producto_edafico(codigo, requerimiento, ctx, fracciones):
    """Producto necesario para aportar `requerimiento` kg de nutriente/ha en cada una de las `fracciones`."""
    p = PRODUCTOS[codigo]
    precio = precios_oficiales.precio_referencia(codigo, p["precio_kg"])
    kg_ha = requerimiento / p["ley"]
    kg_area = kg_ha * ctx["area_ha"]
    total = kg_area * fracciones
    return {
        "codigo": codigo, "nombre": p["nombre"], "grado": p["grado"],
        "kg_ha": _redondear(kg_ha), "kg_area": _redondear(kg_area),
        "g_planta": _redondear(kg_ha * 1000 / max(ctx["densidad"], 1)),
        "total_kg": _redondear(total), "bultos": math.ceil(total / p["bulto"]) if total else 0, "bulto_kg": p["bulto"],
        "costo": round(total * precio, -2), "precio_kg": precio,
    }


def _nota_suelo(clave, suelo):
    """Mensaje según el nivel del nutriente en el análisis de suelo."""
    nivel = (suelo or {}).get("niveles", {}).get(clave)
    if nivel == "bajo":
        return "El análisis de suelo confirma nivel bajo: Cenicafé recomienda las dosis más altas de su tabla para este nutriente."
    if nivel == "alto":
        return ("El suelo tiene nivel alto de este nutriente: la deficiencia visible suele deberse a bloqueo (pH, drenaje, "
                "antagonismo con otros nutrientes, raíces) más que a falta. Cenicafé sólo recomienda dosis de sostenimiento "
                "o ninguna; se recomienda revisar primero esas causas.")
    if nivel in ("medio", "adecuado"):
        return "El suelo reporta nivel medio: Cenicafé recomienda cubrir las necesidades de la plantación; conviene revisar también raíces, drenaje y pH."
    return None


def _requerimiento_correccion(clave, tratamiento, ctx, suelo):
    """(kg de nutriente por ha en total al año, fracciones, intervalo, texto) de la deficiencia, o None."""
    juvenil = ctx["etapa"] in ("levante", "zoca")
    nutriente = tratamiento["nutriente"]
    if juvenil and "levante" in tratamiento:
        r = tratamiento["levante"]
        anual = r["g_planta"] * ctx["densidad"] / 1000
        texto = (f"{fmt(float(r['g_planta']))} g de {cenicafe.NOMBRE_NUTRIENTE.get(nutriente, nutriente)} por planta al año "
                 f"(Cenicafé, AT478), repartidos en {r['fracciones']} aplicaciones")
        return anual, r["fracciones"], r["intervalo"], texto
    if "produccion" not in tratamiento:
        return None
    r = tratamiento["produccion"]
    if nutriente == "B":
        valor = (suelo or {}).get("valores", {}).get("boro")
        anual = cenicafe.BORO_CORRECCION
        texto = "2–3 kg de B por hectárea al año (Cenicafé, AT478), en dos aplicaciones"
        if valor is not None and valor >= 0.4:
            return None
    else:
        valor = (suelo or {}).get("valores", {}).get(CAMPO_SUELO[nutriente])
        anual, texto = cenicafe.dosis_produccion(nutriente, valor, ctx["sombra"], ctx["densidad"], correccion=True)
        if anual <= 0:
            return None
    return anual, r["fracciones"], r["intervalo"], texto


def opciones_de_correccion(clave, diagnostico, ctx, suelo):
    tratamiento = TRATAMIENTOS.get(clave)
    if not tratamiento:
        return [], None, []
    nota_suelo = _nota_suelo(clave, suelo)
    opciones, manejo = [], list(tratamiento.get("manejo", []))

    enc = (suelo or {}).get("encalado")
    if clave == "calcium-Ca" or enc:
        if enc:
            kg_ha = enc["kg_ha"]
            base = f"según análisis de suelo: {enc['motivo']}"
            productos = [enc["producto"]] + [c for c in ("dolomita", "cal_agricola") if c != enc["producto"]]
            como = (f"{enc['momento']} {enc['fuente']} Se esparce de forma homogénea sobre toda la zona de raíces, sin mezclarla con "
                    "fertilizantes nitrogenados ni fosfóricos, y se aplica completa, sin fraccionarla.")
            opciones.append({"tipo": "enmienda", "titulo": "Enmienda / encalado", "base": base, "fracciones": 1, "intervalo": 0,
                             "como": como,
                             "productos": [_producto_edafico(c, kg_ha, ctx, 1) for c in productos]})
        elif clave == "calcium-Ca":
            ph = (suelo or {}).get("valores", {}).get("ph")
            if suelo is None:
                manejo.append("Cenicafé no recomienda encalar sin análisis de suelo: debe registrarse para calcular la dosis de cal según el "
                              "pH y el calcio.")
            elif ph is not None and ph > cenicafe.PH_OPTIMO[1]:
                kg_ha = 350 if ctx["etapa"] == "produccion" else 20 * ctx["densidad"] / 1000
                opciones.append({"tipo": "enmienda", "titulo": "Aporte de calcio sin cal", "base":
                                 "pH sobre 5,5: no se usa cal; yeso agrícola (≈ 350 kg/ha/año en producción, 20 g/planta en levante)",
                                 "fracciones": 1, "intervalo": 0, "como": tratamiento["como"],
                                 "productos": [_producto_edafico("yeso", kg_ha, ctx, 1)]})
            else:
                manejo.append("El análisis no muestra acidez ni calcio bajo que justifiquen cal. Se recomienda revisar el pH, la humedad (déficit "
                              "hídrico prolongado) y el balance con magnesio y potasio.")

    req = _requerimiento_correccion(clave, tratamiento, ctx, suelo)
    if req:
        anual, fracciones, intervalo, texto = req
        nutriente = tratamiento["nutriente"]
        juvenil = ctx["etapa"] in ("levante", "zoca") and "levante" in tratamiento
        r = tratamiento["levante" if juvenil else "produccion"]
        por_fraccion = anual / fracciones
        opciones.append({
            "tipo": "edafica", "titulo": "Fertilización al suelo", "opcional": False,
            "base": f"{texto}: {fmt(float(_redondear(por_fraccion)))} kg de {nutriente.replace('2O5', '₂O₅').replace('2O', '₂O')}/ha por fracción",
            "fracciones": fracciones, "intervalo": intervalo, "como": tratamiento["como"],
            "productos": [_producto_edafico(c, por_fraccion, ctx, fracciones) for c in r["productos"]]})
    elif suelo and "produccion" in tratamiento and clave != "calcium-Ca" and ctx["etapa"] == "produccion":
        manejo.append("Con este análisis de suelo la tabla de Cenicafé no pide aplicar más de este nutriente: se debe corregir primero la "
                      "causa del bloqueo (pH, drenaje, raíces, antagonismo).")
    return opciones, nota_suelo, manejo


# ---------------------------------------------------------------------------
# Calendario
# ---------------------------------------------------------------------------

def inicio_de(diagnostico):
    return timezone.localtime(diagnostico.creado_en).date() if diagnostico.creado_en else timezone.localdate()


def _paso(inicio, dias, accion, tipo):
    fecha = inicio + timedelta(days=dias)
    return {"dia": dias, "fecha": fecha.isoformat(), "periodo": f"Día {dias} · {fecha:%d/%m/%Y}",
            "accion": accion, "tipo": tipo, "completado": False}


def calendario(clave, diagnostico, opciones, inicio=None):
    inicio = inicio or timezone.localdate()
    pasos = []
    confirmar = confianza_baja(diagnostico)
    pasos.append(_paso(inicio, 0, "Verificar los síntomas en campo (preguntas del diagnóstico diferencial) y tomar una foto "
                                  "de referencia con la misma luz." + (" La confianza es baja: tomar muestra de suelo y "
                                  "tejido antes de aplicar al suelo." if confirmar else ""), "control"))
    if clave == "healthy":
        pasos.append(_paso(inicio, 30, "Revisar hojas nuevas, plagas y riego. Repetir el análisis de hojas si se observan cambios.", "control"))
        pasos.append(_paso(inicio, 90, "Programar el análisis de suelo anual para el plan de fertilización de mantenimiento.", "control"))
        return pasos

    opciones = [o for o in opciones if not o.get("opcional")]
    desfase_suelo = 0
    for op in opciones:
        principal = op["productos"][0]
        if op["tipo"] == "enmienda":
            pasos.append(_paso(inicio, 2, f"Encalado: {fmt(principal['kg_area'])} kg de {principal['nombre']} en el área "
                                          f"({fmt(principal['kg_ha'])} kg/ha).", "enmienda"))
            desfase_suelo = 28  # Cenicafé: separar la cal del nitrógeno al menos 4 semanas
    for op in opciones:
        if op["tipo"] != "edafica":
            continue
        principal = op["productos"][0]
        primera = max(7, desfase_suelo) + (14 if confirmar else 0)
        for n in range(op["fracciones"]):
            pasos.append(_paso(inicio, primera + n * op["intervalo"],
                               f"Fracción {n + 1}/{op['fracciones']} al suelo: {fmt(principal['kg_area'])} kg de {principal['nombre']} "
                               f"({fmt(principal['g_planta'])} g por planta).", "edafica"))
    pasos.append(_paso(inicio, 30, "Tomar una foto de seguimiento de las hojas nuevas (recordatorio del sistema): la IA la compara con "
                                   "el diagnóstico inicial. Cenicafé evalúa la fertilización con el diagnóstico visual de las plantas.",
                       "control"))
    # Cenicafé (BT32): la muestra de suelo se toma 3 a 4 meses después de la última fertilización.
    ultima = max((p["dia"] for p in pasos if p["tipo"] in ("edafica", "enmienda")), default=0)
    m1, m2 = cenicafe.MUESTREO["meses_tras_fertilizar"]
    pasos.append(_paso(inicio, ultima + m1 * 30, f"Tomar una muestra de suelo ({m1}–{m2} meses después de la última fertilización, "
                                                 "Cenicafé) y, si la deficiencia persiste, una de tejido foliar para ajustar el plan.",
                       "control"))
    pasos.sort(key=lambda p: p["dia"])
    return pasos


# ---------------------------------------------------------------------------
# Diagnóstico diferencial y verificación de campo
# ---------------------------------------------------------------------------

def diferencial(diagnostico):
    probs = diagnostico.probabilidades or {}
    candidatos = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[:3]
    candidatos = [(c, p) for i, (c, p) in enumerate(candidatos) if i == 0 or p >= 5]
    if not candidatos:
        clave = clave_de(diagnostico.deficiencia)
        candidatos = [(clave, float(diagnostico.confianza or 0))] if clave else []
    ids = []
    for clave, _ in candidatos:
        for q in ESPERADO.get(clave, {}):
            if q not in ids:
                ids.append(q)
    ids = ids[:7]
    respuestas = diagnostico.verificacion or {}
    resultado = []
    for clave, prob in candidatos:
        esperado = ESPERADO.get(clave, {})
        contestadas = [q for q in esperado if respuestas.get(q) in ("si", "no")]
        coincide = sum(1 for q in contestadas if (respuestas[q] == "si") == esperado[q])
        info = NUTRIENT_INFO.get(clave, {})
        resultado.append({
            "clave": clave, "nombre": DISPLAY_LABELS.get(clave, clave), "probabilidad": round(prob, 1),
            "simbolo": info.get("simbolo", "✓"), "zona": info.get("zona", "Sin síntomas típicos"),
            "coincidencias": coincide, "contestadas": len(contestadas), "total": len(esperado),
            "concordancia": round(coincide * 100 / len(contestadas)) if contestadas else None,
        })
    principal = resultado[0] if resultado else None
    veredicto = None
    if principal and principal["contestadas"] >= 2:
        mejor = max(resultado, key=lambda r: (r["concordancia"] or 0, r["probabilidad"]))
        if mejor["clave"] != principal["clave"] and (mejor["concordancia"] or 0) > (principal["concordancia"] or 0):
            veredicto = {"tipo": "revisar", "texto": f"Los síntomas de campo se parecen más a {mejor['nombre'].lower()} "
                                                      f"({mejor['concordancia']} % de coincidencia). Se recomienda confirmar con análisis de tejido antes de aplicar."}
        elif (principal["concordancia"] or 0) >= 75:
            veredicto = {"tipo": "confirmado", "texto": f"Los síntomas de campo respaldan el diagnóstico "
                                                          f"({principal['concordancia']} % de coincidencia)."}
        else:
            veredicto = {"tipo": "dudoso", "texto": "Los síntomas de campo no son concluyentes. Se recomienda tomar muestra de tejido "
                                                     "foliar para confirmar."}
    return {"candidatos": resultado, "preguntas": [{"id": q, "texto": PREGUNTAS[q], "respuesta": respuestas.get(q, "")}
                                                   for q in ids], "veredicto": veredicto}


# ---------------------------------------------------------------------------
# Prioridad
# ---------------------------------------------------------------------------

def severidad(diagnostico):
    """Severidad de Cenicafé (LIB2022 Tabla 56): según la frecuencia de los síntomas en el lote que reporta el productor."""
    frecuencia = (diagnostico.verificacion or {}).get("frecuencia", "")
    opciones = [{"id": c, "texto": etiqueta, "severidad": sev} for c, etiqueta, sev, _ in cenicafe.FRECUENCIA_SINTOMAS]
    if clave_de(diagnostico.deficiencia) == "healthy":
        return {"nivel": "No aplica", "texto": None, "evaluada": True, "frecuencia": frecuencia, "opciones": []}
    nivel, texto = cenicafe.severidad_por_frecuencia(frecuencia)
    return {"nivel": nivel, "texto": texto, "evaluada": nivel != cenicafe.SIN_EVALUAR, "frecuencia": frecuencia,
            "opciones": opciones}


def confianza_alta(diagnostico):
    """v4 usa su nivel calibrado (alta ≥ 99,9 %); EfficientNet conserva el umbral de 85 %."""
    if getattr(diagnostico, "es_v4", False):
        return diagnostico.nivel_confianza == "alta"
    return float(diagnostico.confianza or 0) >= 85


def confianza_baja(diagnostico):
    """v4: nivel calibrado «baja» (< 95 %); EfficientNet: menos de 65 %."""
    if getattr(diagnostico, "es_v4", False):
        return diagnostico.nivel_confianza == "baja"
    return float(diagnostico.confianza or 0) < 65


def prioridad(diagnostico, clave, suelo=None):
    """Orden de atención del sistema (no es una cifra de Cenicafé): suma criterios que se muestran como razones."""
    if clave == "healthy":
        return {"nivel": "Baja", "puntaje": 10, "razones": ["No se detecta deficiencia."]}
    puntos, razones = 0, []
    sev = severidad(diagnostico)["nivel"]
    if sev == "Deficiencia severa":
        puntos += 40
        razones.append("Síntomas muy frecuentes en el lote (deficiencia severa, Cenicafé)")
    elif sev == "Deficiencia latente":
        puntos += 25
        razones.append("Síntomas ocasionales en el lote (deficiencia latente, Cenicafé)")
    elif sev == "Sin deficiencia general":
        razones.append("Síntomas aislados en el lote")
    else:
        puntos += 15
        razones.append("Frecuencia en el lote sin evaluar")
    if confianza_alta(diagnostico):
        puntos += 15
        razones.append("Diagnóstico con confianza alta")
    if diagnostico.lote and diagnostico.lote.estado == "enfermo":
        puntos += 15
        razones.append("El lote ya está marcado como enfermo")
    if diagnostico.finca_id:
        from .models import DiagnosticoHoja
        repetidos = DiagnosticoHoja.objects.filter(finca_id=diagnostico.finca_id, deficiencia=diagnostico.deficiencia) \
            .exclude(pk=diagnostico.pk).count()
        if repetidos:
            puntos += min(repetidos * 8, 20)
            razones.append(f"{repetidos} caso{'s' if repetidos > 1 else ''} previo{'s' if repetidos > 1 else ''} en la finca")
    if clave in ("nitrogen-N", "potassium-K") and diagnostico.finca and diagnostico.finca.etapa == "produccion":
        puntos += 10
        razones.append("Nutriente clave para la producción de grano")
    if (suelo or {}).get("niveles", {}).get(clave) == "bajo":
        puntos += 15
        razones.append("El análisis de suelo confirma la deficiencia")
    if (suelo or {}).get("encalado"):
        puntos += 10
        razones.append("Suelo ácido que requiere encalado")
    if diagnostico.estado_efectivo == "insuficiente":
        puntos += 10
        razones.append("El tratamiento anterior fue insuficiente")
    nivel = "Crítica" if puntos >= 75 else "Alta" if puntos >= 55 else "Media" if puntos >= 35 else "Baja"
    return {"nivel": nivel, "puntaje": min(puntos, 100), "razones": razones}


# ---------------------------------------------------------------------------
# Efectividad del tratamiento (fotos de seguimiento analizadas por la IA)
# ---------------------------------------------------------------------------

def efectividad(diagnostico):
    clave = clave_de(diagnostico.deficiencia)
    serie = [{"fecha": diagnostico.creado_en.strftime("%d/%m"), "prob": (diagnostico.probabilidades or {}).get(clave),
              "sano": (diagnostico.analisis_imagen or {}).get("composicion", {}).get("sano"), "etiqueta": "Inicial",
              "deficiencia": diagnostico.deficiencia}]
    for s in diagnostico.seguimientos.all():
        if not s.probabilidades:
            continue
        serie.append({"fecha": s.creada_en.strftime("%d/%m"), "prob": s.probabilidades.get(clave),
                      "sano": (s.analisis_imagen or {}).get("composicion", {}).get("sano"),
                      "etiqueta": s.nota or "Seguimiento", "deficiencia": s.deficiencia})
    if len(serie) < 2 or clave == "healthy":
        return {"serie": serie, "veredicto": None}
    inicial, ultimo = serie[0], serie[-1]
    dp = (ultimo["prob"] or 0) - (inicial["prob"] or 0)
    ds = (ultimo["sano"] or 0) - (inicial["sano"] or 0) if inicial["sano"] is not None and ultimo["sano"] is not None else 0
    meses = (timezone.now() - diagnostico.iniciado_en).days / 30
    limite = cenicafe.MUESTREO["meses_tras_fertilizar"][1]
    # Umbrales del sistema sobre las mediciones de las fotos (probabilidad de la clase y % de tejido sano).
    if ultimo["deficiencia"] == "Planta saludable" or dp <= -20 or ds >= 10:
        estado, texto = "mejora", "Las fotos muestran menos síntomas. Se recomienda mantener el plan y completar las fracciones pendientes."
    elif dp >= 10 or ds <= -10:
        estado, texto = "empeora", ("Las fotos muestran más síntomas. Se recomienda revisar si la aplicación se hizo, el drenaje y el pH, "
                                    "y considerar un análisis de tejido.")
    else:
        estado, texto = "estable", ("Aún sin cambios claros entre las fotos. Conviene comparar hojas que brotaron después de la aplicación: "
                                    "las que ya tenían síntomas no vuelven a verse sanas.")
    if estado != "mejora" and meses > limite:
        texto += (f" Ya pasaron más de {limite} meses: Cenicafé evalúa con un análisis de suelo 3–4 meses después de fertilizar; "
                  "si no hubo mejora, marque el tratamiento como insuficiente.")
    return {"serie": serie, "veredicto": {"estado": estado, "texto": texto,
                                          "delta_prob": round(dp, 1), "delta_sano": round(ds, 1)}}


# ---------------------------------------------------------------------------
# Plan completo
# ---------------------------------------------------------------------------

def suelo_para(diagnostico):
    if not diagnostico.finca_id:
        return None
    qs = diagnostico.finca.analisis_suelo.all()
    if diagnostico.lote_id:
        propio = qs.filter(lote_id=diagnostico.lote_id).first()
        if propio:
            return propio
    return qs.filter(lote__isnull=True).first() or qs.first()


def _incompatibilidades(opciones):
    codigos = {p["codigo"] for o in opciones for p in o["productos"][:1]}
    return [texto for a, b, texto in INCOMPATIBLES if codigos & a and codigos & b]


def plan(diagnostico, inicio=None):
    clave = clave_de(diagnostico.deficiencia)
    ctx = _contexto(diagnostico)
    analisis = suelo_para(diagnostico)
    suelo = interpretar_suelo(analisis, ctx["etapa"], ctx["densidad"])
    opciones, nota_suelo, manejo = opciones_de_correccion(clave, diagnostico, ctx, suelo)
    costo_min = sum(min(p["costo"] for p in o["productos"]) for o in opciones if not o.get("opcional"))
    registradas = list(diagnostico.aplicaciones.all()) if diagnostico.pk else []
    for op in opciones:
        nombres = {p["nombre"] for p in op["productos"]}
        op["hechas"] = sum(1 for a in registradas if a.producto in nombres)
    return {
        "clave": clave,
        "nutriente": NUTRIENT_INFO.get(clave),
        "contexto": ctx,
        "opciones": opciones,
        "manejo": manejo,
        "fuentes": [cenicafe.FUENTES[k] for k in TRATAMIENTOS.get(clave, {}).get("fuentes", [])],
        "costo_estimado": costo_min,
        "suelo": suelo,
        "nota_suelo": nota_suelo,
        "prioridad": prioridad(diagnostico, clave, suelo),
        "diferencial": diferencial(diagnostico),
        "precauciones": PRECAUCIONES.get(clave, []) + PRECAUCIONES_GENERALES,
        "incompatibilidades": _incompatibilidades(opciones),
        "calendario": calendario(clave, diagnostico, opciones, inicio),
        "confirmar_primero": confianza_baja(diagnostico),
        "severidad": severidad(diagnostico),
        "aviso": AVISO_LEGAL,
    }


def lista_de_compras(finca):
    """Suma de productos recomendados (opción principal) para los diagnósticos activos de la finca."""
    from .models import DiagnosticoHoja
    activos = (DiagnosticoHoja.objects.filter(finca=finca, estado__in=[DiagnosticoHoja.EN_PROCESO, DiagnosticoHoja.INSUFICIENTE])
               .exclude(deficiencia="Planta saludable").select_related("lote", "finca").order_by("-creado_en"))
    vistos, items, casos = set(), {}, []
    for d in activos:
        firma = (d.lote_id, d.deficiencia)
        if firma in vistos:
            continue  # solo el diagnóstico más reciente por lote y deficiencia
        vistos.add(firma)
        p = plan(d)
        casos.append({"diagnostico": d, "prioridad": p["prioridad"]["nivel"], "costo": p["costo_estimado"]})
        for op in p["opciones"]:
            if op.get("opcional"):
                continue
            prod = op["productos"][0]
            item = items.setdefault(prod["codigo"], {"nombre": prod["nombre"], "grado": prod["grado"], "kg": 0, "costo": 0,
                                                     "bulto_kg": PRODUCTOS[prod["codigo"]]["bulto"], "usos": set()})
            item["kg"] += prod["total_kg"]
            item["costo"] += prod["costo"]
            item["usos"].add(d.lote.codigo if d.lote else "Finca")
    lista = []
    for item in items.values():
        item["kg"] = _redondear(item["kg"])
        item["bultos"] = math.ceil(item["kg"] / item["bulto_kg"]) if item["kg"] else 0
        item["usos"] = ", ".join(sorted(item["usos"]))
        lista.append(item)
    lista.sort(key=lambda i: -i["costo"])
    return {"items": lista, "casos": casos, "total": sum(i["costo"] for i in lista)}

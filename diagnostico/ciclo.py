"""Guía de nutrición desde el inicio de la planta: del análisis de suelo y el germinador hasta la zoca.

Arma el contenido de la página «Guía desde el inicio». Los textos y las cifras provienen de los documentos de
Cenicafé / FNC (ver `cenicafe.FUENTES`); aquí sólo se ordenan por etapa y se personalizan con los datos de la finca:
análisis de suelo, densidad, área, fecha de siembra y etapa. Si no hay finca se usan valores de referencia.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from . import agronomia, cenicafe, precios as precios_oficiales
from .agronomia import PRODUCTOS, fmt
from .nutricion import add_months

ORDEN = ["analisis", "germinador", "almacigo", "hoyo", "levante", "transicion", "produccion", "zoca", "seguimiento"]
ETAPA_ACTUAL = {"levante": "levante", "produccion": "produccion", "zoca": "zoca"}


def n1(valor, decimales=1):
    """Número con coma decimal; sin decimales si es entero (4.0 -> '4', 4.35 -> '4,3')."""
    if valor is None:
        return "—"
    valor = float(valor)
    texto = f"{valor:.{decimales}f}".rstrip("0").rstrip(".") if decimales else f"{round(valor)}"
    return texto.replace(".", ",") or "0"


def miles(valor):
    return f"{round(float(valor)):,}".replace(",", ".")


def _entero(valor, defecto, minimo=1, maximo=10_000_000):
    try:
        return min(max(int(float(str(valor).replace(".", "").replace(",", "."))), minimo), maximo)
    except (TypeError, ValueError):
        return defecto


def _decimal(valor, defecto, minimo, maximo):
    try:
        return min(max(float(str(valor).replace(",", ".")), minimo), maximo)
    except (TypeError, ValueError):
        return defecto


def _fuentes(*claves):
    return [dict(cenicafe.FUENTES[c], clave=c) for c in claves]


def _tabla(cab, filas, nota=""):
    return {"cab": cab, "filas": filas, "nota": nota}


def _analisis_de(finca):
    if not finca:
        return None
    qs = finca.analisis_suelo.all()
    return qs.filter(lote__isnull=True).first() or qs.first()


# ---------------------------------------------------------------------------
# Etapas
# ---------------------------------------------------------------------------

def _etapa_analisis(ctx):
    filas = []
    for campo, nombre, unidad, bajo, alto, _ in cenicafe.RANGOS_SUELO:
        if campo == "aluminio":
            filas.append([nombre, "—", f"hasta {n1(alto)}", f"más de {n1(alto)}: riesgo de toxicidad", unidad])
            continue
        filas.append([nombre, f"menos de {n1(bajo)}", f"{n1(bajo)} – {n1(alto)}", f"más de {n1(alto)}", unidad])
    personal = None
    suelo = ctx["suelo"]
    if suelo:
        a = suelo["analisis"]
        edad_dias = (ctx["hoy"] - a.fecha).days
        clave = [f for f in suelo["filas"] if f["campo"] in ("ph", "materia_organica", "fosforo", "potasio", "magnesio", "calcio", "azufre")]
        personal = {"fecha": a.fecha, "dias": edad_dias, "vencido": edad_dias > 730, "filas": clave,
                    "alertas": suelo["alertas"][:3]}
    return {
        "id": "analisis", "num": 0, "titulo": "Análisis del suelo antes de empezar", "cuando": "Antes de sembrar", "duracion": "1 vez cada 2 años",
        "resumen": "Todo plan de nutrición parte del análisis de suelo. Con él se aplica sólo lo que el cultivo necesita, en la cantidad "
                   "correcta; sin él, hay que usar dosis altas «por si acaso» y crece el riesgo económico y ambiental. Cenicafé reporta "
                   "que menos del 5 % de los caficultores lo usa con frecuencia.",
        "cifras": [("5 – 6", "submuestras por hectárea"), ("20 cm", "de profundidad, en el plato del árbol"),
                   ("≈ 1 kg", "de muestra compuesta"), ("2 años", "dura el análisis")],
        "pasos": [
            ("Divida la finca en lotes", "Un lote por cada tipo de suelo, topografía, densidad de siembra, nivel de sombra, edad de la plantación y manejo."),
            ("Escoja el momento", "Tome la muestra al menos 3 a 4 meses después de la última fertilización y con el suelo húmedo. En lotes nuevos, "
                                  "téngala lista antes de sembrar: la cal sólo se puede incorporar al suelo en la siembra."),
            ("Recoge las submuestras", "Use herramientas limpias (el barreno holandés con punta de acero inoxidable es el que menos daña las raíces). "
                                       "Recorra el lote en zigzag y tome 5 a 6 submuestras por hectárea, en el plato del árbol y a 20 cm de profundidad; "
                                       "si hay cultivos intercalados, tome también en las calles."),
            ("Mezcle y empaque", "Junte las submuestras en un balde limpio y llene una bolsa plástica nueva con ≈ 1 kg. Rotule: fecha, vereda, finca, lote, "
                                "variedad, edad, densidad, sombra, última fertilización (con los productos) y si se aplicó cal o pulpa."),
            ("Envíela pronto", "Que llegue al laboratorio en 4 a 5 días; si va a demorar, séquela sobre un papel limpio. Elija un laboratorio serio, "
                               "que use las mismas metodologías con que se definieron los rangos de Cenicafé."),
            ("Pida el análisis de «fertilidad»", "pH, materia orgánica, fósforo, potasio, calcio, magnesio, aluminio y textura al tacto. Cenicafé recomienda además el azufre."),
            ("Registro en la aplicación", "Con el análisis, el plan toma de las tablas de Cenicafé la dosis orientativa de cada nutriente y calcula el encalado."),
        ],
        "tabla": _tabla(["Parámetro", "Bajo", "Medio", "Alto", "Unidad"], filas,
                        "Rangos de Cenicafé para café (Tabla 54, Nutrición del café 2022). Los de hierro, manganeso, zinc y boro son informativos. "
                        "Bajo → dosis altas; medio → la cantidad que cubre las necesidades; alto → sólo reponer la cosecha o nada."),
        "notas": ["El análisis no mide los nutrientes disponibles: mide un índice que, calibrado, indica qué tan probable es que el cultivo responda al abono.",
                  "«Los resultados del laboratorio no pueden ser mejores que la muestra»: la mayoría de resultados raros vienen de un mal muestreo."],
        "personal": personal, "fuentes": _fuentes("BT32", "MC2013", "LIB2022"),
    }


def _etapa_germinador(ctx):
    return {
        "id": "germinador", "num": 1, "titulo": "Germinador: sin abono", "cuando": "Mes 0 – 2", "duracion": "≈ 2 meses",
        "resumen": "Las semillas se siembran en arena y no necesitan fertilizante: las reservas de la propia semilla alimentan a la plántula "
                   "(la «chapola») hasta que se desarrolla por completo.",
        "cifras": [("0 g", "de fertilizante"), ("≈ 2 meses", "hasta el trasplante a la bolsa")],
        "pasos": [
            ("Cuide las condiciones", "Lo único que necesita es humedad adecuada, oscuridad y temperatura."),
            ("Vigile la sanidad", "El manejo fitosanitario es la prioridad en esta etapa; no el abono."),
        ],
        "errores": ["Abonar el germinador no ayuda: los nutrientes de la semilla bastan."],
        "fuentes": _fuentes("BT32"),
    }


def _etapa_almacigo(ctx):
    finca, densidad = ctx["finca"], ctx["densidad"]
    plantas = _entero(ctx["params"].get("plantas"), round(float(finca.area_ha) * densidad) if finca else densidad)
    otro = ctx["params"].get("mezcla") == "otro"
    proporcion = cenicafe.SUSTRATO_OTROS_3_A_1 if otro else cenicafe.SUSTRATO_PULPA_1_A_1
    sustrato = cenicafe.sustrato_almacigo(plantas, proporcion)
    p = cenicafe.fosforo_almacigo()
    ph = ctx["valores"].get("ph")
    dolomita = cenicafe.dolomita_para_sustrato(ph)
    calc = {
        "plantas": plantas, "mezcla": "otro" if otro else "pulpa", "proporcion": proporcion,
        "total_m3": n1(sustrato["total_m3"]), "suelo_m3": n1(sustrato["suelo_m3"]), "abono_m3": n1(sustrato["abono_m3"]),
        "dap_kg": n1(plantas * p["dap_g"] / 1000), "map_kg": n1(plantas * p["map_g"] / 1000),
        "dap_g": n1(p["dap_g"]), "map_g": n1(p["map_g"]), "n_dap_g": n1(p["n_dap_g"], 2), "n_map_g": n1(p["n_map_g"], 2),
        "dolomita_kg_m3": None if dolomita is None else n1(dolomita), "ph": None if ph is None else n1(ph, 2),
        "dolomita_total_kg": None if not dolomita else n1(dolomita * sustrato["total_m3"]),
        "con_finca": bool(finca),
    }
    return {
        "id": "almacigo", "num": 2, "titulo": "Almácigo: el sustrato y el fósforo", "cuando": "Mes 2 – 8", "duracion": "4 a 6 meses",
        "resumen": "Desde que la chapola pasa a la bolsa hasta que se siembra en el campo. Aquí la planta responde bien a los abonos orgánicos y al "
                   "fósforo; casi nada más. Un buen almácigo se nota en las primeras cosechas.",
        "cifras": [("1 : 1", "suelo : pulpa descompuesta (en volumen)"), ("17 × 23 cm", "bolsa recomendada (≈ 2 L)"),
                   ("2 g", "de P₂O₅ por bolsa"), ("≤ 0,6 g", "de N por planta; más de 1 g es tóxico")],
        "pasos": [
            ("Prepare el sustrato", "Mezcle suelo con pulpa de café bien descompuesta en proporción 1 : 1 por volumen: alcanza para suplir los nutrientes del almácigo. "
                                    "Con lombrinaza, gallinaza, estiércol de res, pollinaza o cenichaza use 3 partes de suelo por 1 de abono. "
                                    "El contenido de materia orgánica del suelo no obliga a cambiar la proporción."),
            ("Que el abono esté maduro", "El abono sin descomponer puede intoxicar las plantas. Si pasa, use relaciones más amplias (6 : 1 hasta 9 : 1) y "
                                         "aplique DAP, que baja el pH y frena las bacterias que lo siguen descomponiendo."),
            ("Use la bolsa correcta", "Con bolsas de 17 × 23 cm y buena mezcla se llevan al campo plantas más vigorosas y además se enriquece el hoyo; el efecto "
                                      "llega hasta las primeras cosechas. Una bolsa pequeña y un sustrato pobre obligan a abonar antes en el campo."),
            ("Fósforo: el más limitante", f"Dosis para la bolsa de 17 × 23 cm: {n1(cenicafe.P_ALMACIGO_G)} g de P₂O₅ por planta (≈ {n1(p['dap_g'])} g de DAP o "
                                          f"≈ {n1(p['map_g'])} g de MAP), un mes después del trasplante a la bolsa, o fraccionada en dos de 1,0 g al mes y a los 3 meses. "
                                          "Con bolsa de 15 × 21 cm basta la primera aplicación si se trasplanta antes de los 4 meses."),
            ("Nitrógeno: casi nada", "Más de 1,0 g de N por planta es tóxico y ≤ 0,6 g beneficia. Ya lo aporta el DAP o el MAP en la dosis de fósforo: no use urea."),
            ("Potasio y magnesio", "El potasio (hasta 2,0 g de K₂O por planta) sirve si se aplica en superficie; incorporado al suelo perjudica. "
                                   "Las fuentes solubles de magnesio, como el sulfato, también dañan por salinidad."),
            ("Corrija la acidez", "Mezclar 1 kg de caliza dolomítica por m³ de suelo sube el pH ≈ 0,2 unidades en promedio (con pH ≤ 4,5, 2,5 kg/m³ llevan el suelo a ≈ 5,0 y "
                                  "el aluminio por debajo de 1 cmol/kg). Pasarse de cal baja el crecimiento. Los abonos orgánicos ya corrigen parte de la acidez."),
        ],
        "calculadora": calc,
        "errores": ["Los fertilizantes foliares sólo «maquillan» el color de las hojas: no mejoran el crecimiento en almácigo.",
                    "Tampoco dieron resultado el silicio, las rocas fosfóricas producidas en el país ni, de forma consistente, las micorrizas comerciales.",
                    "Aplicar urea o potasio mezclado con el suelo de la bolsa: es tóxico."],
        "fuentes": _fuentes("LIB2022", "BT32", "AT466"),
    }


def _etapa_hoyo(ctx):
    densidad, v = ctx["densidad"], ctx["valores"]
    params = ctx["params"]
    largo = _decimal(params.get("hoyo_largo"), 30, 15, 80)
    ancho = _decimal(params.get("hoyo_ancho"), 30, 15, 80)
    hondo = _decimal(params.get("hoyo_hondo"), 30, 15, 80)
    volumen = cenicafe.volumen_hoyo_cc(largo, ancho, hondo)
    ph, ca = v.get("ph"), v.get("calcio")
    base = cenicafe.cal_por_hoyo(ph, ca, "levante")
    cal = None
    if base is not None:
        ajustado = cenicafe.ajustar_cal_al_hoyo(base, volumen) if base else 0
        producto, fuente = cenicafe.fuente_de_cal(v.get("magnesio"), v.get("fosforo"))
        plantas = ctx["plantas"]
        cal = {"base_g": base, "g": round(ajustado), "producto": PRODUCTOS[producto]["nombre"], "fuente": fuente,
               "kg_ha": n1(ajustado * densidad / 1000), "t_ha_alta": ajustado * densidad / 1000 > cenicafe.CAL_MAX_T_HA_JOVEN * 1000,
               "kg_finca": miles(ajustado * plantas / 1000), "ph": n1(ph, 2), "ca": None if ca is None else n1(ca, 2)}
    mo = v.get("materia_organica")
    pulpa = None
    if mo is not None and mo < 8:
        pulpa = {"kg": cenicafe.PULPA_HOYO_KG, "t_ha": (cenicafe.PULPA_HOYO_KG[0] * densidad / 1000, cenicafe.PULPA_HOYO_KG[1] * densidad / 1000)}
    return {
        "id": "hoyo", "num": 3, "titulo": "Preparación del hoyo: cal y materia orgánica", "cuando": "Día de la siembra", "duracion": "1 vez",
        "resumen": "Lo que se haga al sembrar se refleja en los dos próximos ciclos de renovación (15 a 20 años). Es la única oportunidad de "
                   "incorporar la cal al suelo sin dañar raíces, y de dejar el hoyo con materia orgánica.",
        "cifras": [("30×30×30 cm", "hoyo recomendado, mayor si el suelo es muy ácido"), ("40 – 120 g", "de cal por hoyo según pH y calcio"),
                   ("3 – 6 kg", "de pulpa descompuesta por hoyo si hay poca materia orgánica"), ("< 2 t/ha", "de cal: más perjudica al cafetal joven")],
        "pasos": [
            ("Tenga el análisis a la mano", "Define si hay que encalar. Sin análisis no encale: el exceso de cal es muy difícil de corregir."),
            ("Abra hoyos grandes", "Con 30 × 30 × 30 cm (más si el pH es < 4,0 – 4,5) se neutraliza la acidez en un volumen mayor de suelo."),
            ("Calcule la cal", "La dosis depende del pH y del calcio (ver tabla) y está dada para un hoyo de 30 × 30 × 30 cm; ajústela si el hoyo es distinto "
                               "con la fórmula [(volumen − 2.000 cc) × dosis] / 25.000 cc."),
            ("Mézclela de verdad", "Revuelva la cal de forma homogénea con el suelo del hoyo y siembre el colino sobre esa mezcla. Si se espolvorea en las "
                                   "paredes o queda en capas se forman costras que no sirven. No la mezcle con fertilizantes nitrogenados ni fosfóricos."),
            ("Agregue materia orgánica", "En suelos pobres en materia orgánica incorpore pulpa de café descompuesta (3 a 6 kg por hoyo de 30 × 30 × 30). Si hay poca, "
                                        "priorice los «filos» y sitios con más erosión. Si usa gallinaza o pollinaza, averigüe si traen cal."),
            ("Fósforo de arranque", "Si el almácigo no recibió fósforo, aplíquelo en el campo aunque el suelo tenga más de 30 mg/kg de P: hasta 15 g de P₂O₅ por planta en los "
                                    "primeros 18 meses, localizado cerca de las raíces."),
            ("Cuide el tallo", "Ningún fertilizante debe tocar el tallo de la planta."),
        ],
        "tabla": _tabla(["pH del suelo", "Ca ≤ 1,5", "Ca 1,5 – 3,0", "Ca > 3,0"],
                        [["pH ≤ 4,0", "120 g", "100 g", "80 g"], ["4,0 < pH ≤ 5,0", "100 g", "80 g", "60 g"], ["5,0 < pH ≤ 5,5", "40 g", "0", "0"]],
                        "Gramos de cal por hoyo de 30×30×30 cm (Boletín Técnico 32, Tabla 2). Con pH > 5,5 no se encala. "
                        "Si el calcio es bajo y el pH adecuado, 40 g de cal o 20 g de yeso por planta."),
        "calculadora_hoyo": {"largo": n1(largo), "ancho": n1(ancho), "hondo": n1(hondo), "volumen": miles(volumen), "cal": cal,
                             "plantas": miles(ctx["plantas"]), "densidad": miles(densidad)},
        "pulpa": pulpa,
        "errores": ["Más de 2 t/ha de cal frena el crecimiento del cafetal joven.", "Sobre-encalar causa clorosis por falta de hierro y manganeso, y casi no se revierte.",
                    "Cambiar la cal por nitrato de calcio o «cales líquidas»: no corrigen el pH ni el aluminio."],
        "fuentes": _fuentes("BT32", "AT466", "LIB2022", "REV73"),
    }


def _fila_evento(e, base, hoy):
    fecha = add_months(base, e["mes"]) if base else None
    estado = None
    if fecha:
        dias = (fecha - hoy).days
        estado = "pasada" if dias < -30 else "proxima" if dias <= 45 else "futura"
    prod = e["productos"]
    n = e["nutrientes"]
    return {"mes": e["mes"], "fecha": fecha, "estado": estado,
            "N": n.get("N"), "P2O5": n.get("P2O5"), "K2O": n.get("K2O"), "MgO": n.get("MgO"),
            "urea": round(prod["urea"]) or None, "dap": round(prod["dap"]) or None, "kcl": round(prod["kcl"]) or None,
            "kieserita": round(prod["kieserita"]) or None, "oxido": n1(prod["oxido_mg"]) if prod["oxido_mg"] else None,
            "mezcla": round(e["mezcla_g"])}


def _totales(eventos, densidad):
    suma = {"urea": 0.0, "dap": 0.0, "kcl": 0.0, "kieserita": 0.0}
    nut = {"N": 0, "P2O5": 0, "K2O": 0, "MgO": 0}
    for e in eventos:
        for c in suma:
            suma[c] += e["productos"][c]
        for n in nut:
            nut[n] += e["nutrientes"].get(n, 0)
    kg_ha = {c: g * densidad / 1000 for c, g in suma.items()}
    costo = sum(kg_ha[c] * precios_oficiales.precio_referencia(c, PRODUCTOS[c]["precio_kg"]) for c in kg_ha)
    return {"nutrientes": nut, "gramos": {c: round(g) for c, g in suma.items()}, "kg_ha": {c: n1(v, 0) for c, v in kg_ha.items()},
            "costo_ha": round(costo, -3), "nutrientes_kg_ha": {n: n1(v * densidad / 1000) for n, v in nut.items()}}


def _etapa_levante(ctx):
    v, hoy, base, densidad = ctx["valores"], ctx["hoy"], ctx["base"], ctx["densidad"]
    eventos = cenicafe.calendario_levante(mo=v.get("materia_organica"), p=v.get("fosforo"), k=v.get("potasio"), mg=v.get("magnesio"))
    filas = [_fila_evento(e, base, hoy) for e in eventos]
    cal12 = cenicafe.cal_por_hoyo(v.get("ph"), v.get("calcio"), "levante")
    total = _totales(eventos, densidad)
    propio = ctx["suelo"] is not None
    return {
        "id": "levante", "num": 4, "titulo": "Levante: de la siembra a los 18 meses", "cuando": "Mes 1 – 18", "duracion": "18 meses",
        "resumen": "Las dosis se piensan por planta, no por hectárea, y crecen con la edad. El nitrógeno es lo que más necesita (en todas las aplicaciones), "
                   "seguido del fósforo; el potasio y el magnesio entran cuando la planta va a florecer y a llenar frutos. "
                   "Sin nitrógeno, la primera cosecha puede caer hasta un 40 %.",
        "cifras": [("5 aplicaciones", "a los 2, 6, 10, 14 y 18 meses de sembrar"), ("47 – 58 g", "de N por planta en 18 meses"),
                   ("15 g", "de P₂O₅ por planta (si P ≤ 30 mg/kg)"), ("3 – 4 meses", "entre aplicaciones, según la lluvia")],
        "pasos": [
            ("Empiece al mes 1 o 2", "Inicie la fertilización a partir del primer o segundo mes después de sembrar y repítala cada 3 a 4 meses según el elemento. "
                                     "Con colinos pequeños o mal nutridos en el almácigo, empiece a los pocos días, al comenzar las lluvias."),
            ("Revise la humedad", "Aplique cuando los primeros 5 a 10 cm del suelo estén húmedos y haya alta probabilidad de lluvia en los dos meses siguientes."),
            ("Ubíquelo donde están las raíces", "Las primeras 2 o 3 aplicaciones, cerca del tallo sin tocarlo. En el segundo año, cuando el tallo está leñoso, al voleo en el plato."),
            ("Suba la dosis con la edad", "Use la tabla de abajo: los gramos están ajustados al análisis de suelo. Sin análisis, aplique las dosis más altas (plan general)."),
            ("Encale de nuevo al año", "Repita la misma cal a los 12 meses, esta vez en superficie, sobre el plato limpio de arvenses y hojarasca; no la fraccione."),
            ("Micronutrientes sólo si hace falta", "Rara vez faltan en esta etapa (suelos con MO > 8 %). Si hay certeza de deficiencia (frecuente: boro en Antioquia y Huila, a veces zinc), "
                                                   "aplique 0,2 a 0,4 g de cada uno por planta, según la edad; descarte antes patógenos, raíces malformadas o herbicidas."),
            ("Abono orgánico, si lo hay", "4 a 6 kg por planta al año de pulpa descompuesta, lombrinaza (1 a 2 kg), gallinaza o pollinaza (más ricas en fósforo, sirven para las primeras). "
                                             "Puede reemplazar total o parcialmente al químico si las cantidades son suficientes."),
        ],
        "levante": {"filas": filas, "con_fecha": bool(base), "propio": propio, "total": total, "cal12": cal12,
                    "oxido_texto": " y ".join(f"{f['oxido']} g a los {f['mes']} meses" for f in filas if f["oxido"]),
                    "fecha_cal12": add_months(base, 12) if base and cal12 else None, "edad": ctx["edad"],
                    "origen": "con los resultados del análisis de suelo" if propio else
                              "con el plan general de Cenicafé (sin análisis: dosis más altas de cada elemento)"},
        "notas": ["En levante la sombra no se tiene en cuenta para ajustar las dosis.",
                  "Mantener el plato limpio de arvenses agresivas y controlar la erosión: así el abono y la materia orgánica no se pierden.",
                  "Si el almácigo ya recibió el fósforo recomendado, se puede omitir la primera aplicación de P (mes 1–2).",
                  "Con cal dolomítica incorporada en el hoyo, el magnesio queda cubierto al menos un año.",
                  "En suelos ácidos se usa urea o nitrato de amonio; el sulfato de amonio acidifica el doble y se reserva para suelos de pH alto o para dar azufre."],
        "errores": ["Excluir el nitrógeno: es el nutriente que más limita la producción.", "Aplicar en época seca o con el suelo seco: el abono no se disuelve y la planta no lo toma.",
                    "Tocar el tallo con el fertilizante."],
        "fuentes": _fuentes("AT423", "LIB2022", "BT32", "MC2013"),
    }


def _etapa_transicion(ctx):
    return {
        "id": "transicion", "num": 5, "titulo": "Primera floración y paso a producción", "cuando": "Mes 10 – 24", "duracion": "8 a 12 meses",
        "resumen": "La primera floración llega a los 10–12 meses de sembrado y, por práctica, el levante se da por terminado a los 18. Desde ahí el cafetal "
                   "forma frutos y hojas a la vez, y las dosis dejan de expresarse en gramos por planta para pasar a kg por hectárea al año.",
        "pasos": [
            ("Cambie la etapa de la finca", "A los 18 meses edite la finca y marque «Producción» (o «Zoca» si se renueva): el plan pasa de gramos por planta a kg/ha por año."),
            ("Repita el análisis de suelo", "Tómelo entre 3 y 4 meses después de la última fertilización: las dosis de producción salen de ese resultado."),
            ("Primera fertilización de producción", "Se hace entre los 18 y 24 meses de sembrado, según el desarrollo de la plantación."),
            ("Anticipe el magnesio y el potasio", "La demanda de potasio y magnesio aumenta con el llenado de frutos; el magnesio suele fallar primero en las ramas productivas."),
            ("Planee a 18 meses", "Una cosecha tarda cerca de 18 meses en formarse (≈ 8 del fruto y ≈ 10 de los nudos): lo que se fertiliza hoy se ve en la cosecha actual y en la siguiente."),
        ],
        "fuentes": _fuentes("BT32", "LIB2022"),
    }


def _etapa_produccion(ctx):
    escalones = {
        "N": ("Nitrógeno (N)", "Materia orgánica", [("≤ 8 %", 300), ("8 – 12 %", 280), ("12 – 16 %", 260), ("16 – 20 %", 240), ("> 20 %", 260)]),
        "P2O5": ("Fósforo (P₂O₅)", "Fósforo del suelo", [("≤ 10 mg/kg", 60), ("10 – 20", 40), ("20 – 30", 21), ("> 30", 0)]),
        "K2O": ("Potasio (K₂O)", "Potasio del suelo", [("≤ 0,2 cmol/kg", 300), ("0,2 – 0,4", 260), ("0,4 – 0,6", 180), ("0,6 – 0,8", 140), ("> 0,8", 100)]),
        "MgO": ("Magnesio (MgO)", "Magnesio del suelo", [("≤ 0,3 cmol/kg", 60), ("0,3 – 0,6", 40), ("0,6 – 0,9", 15), ("> 0,9", 0)]),
        "S": ("Azufre (S)", "Azufre del suelo", [("≤ 6 mg/kg", 50), ("6 – 12", 25), ("> 12", 0)]),
    }
    tabla = [[nombre, par, "   ·   ".join(f"{rango}: {kg}" for rango, kg in tramos)] for nombre, par, tramos in escalones.values()]
    factores = [[nombre, f"{n1(cenicafe.FACTOR_SOMBRA[(clave, 'alta')][0], 2)}", f"{n1(cenicafe.FACTOR_SOMBRA[(clave, 'media')][0], 2)}",
                 f"{n1(cenicafe.FACTOR_SOMBRA[(clave, 'baja')][0], 2)}"] for clave, nombre in cenicafe.SOMBRAS]
    personal = None
    finca = ctx["finca"]
    if finca and finca.etapa == "produccion":
        dosis = {n: cenicafe.dosis_produccion(n, ctx["valores"].get(c), finca.sombra, finca.densidad)[0]
                 for n, c in (("N", "materia_organica"), ("P2O5", "fosforo"), ("K2O", "potasio"), ("MgO", "magnesio"), ("S", "azufre"))}
        personal = {"dosis": dosis, "con_suelo": ctx["suelo"] is not None, "sombra": finca.get_sombra_display(), "densidad": miles(finca.densidad)}
    return {
        "id": "produccion", "num": 6, "titulo": "Producción: reponer lo que sale con la cosecha", "cuando": "Desde el mes 18", "duracion": "toda la vida productiva",
        "resumen": "El nitrógeno y el potasio mandan, seguidos del fósforo, el magnesio y el azufre; el calcio lo da el encalado y los micronutrientes (sobre todo el boro) "
                   "sólo si el análisis o los síntomas lo piden. Sin fertilizar, la producción puede caer más del 40 %; sin nitrógeno, hasta el 80 %.",
        "cifras": [("2 – 3", "aplicaciones al año"), ("cada 2 años", "encalado, entre dos fertilizaciones"), ("6 : 1 : 5 : 1 : 1", "relación N : P₂O₅ : K₂O : MgO : S"),
                   ("2 años", "dura el análisis")],
        "pasos": [
            ("Parta del análisis de suelo", "La dosis de cada nutriente sale de su nivel en el suelo (tabla). Use fuentes simples (urea, DAP, KCl, kieserita…): "
                                            "con la misma cantidad de nutrientes, la mezcla física produce igual que los compuestos granulados y cuesta menos."),
            ("Ajuste por densidad y sombra", "Multiplique por el factor de la tabla de abajo: 1,00 para más de 7.500 plantas/ha con menos de 35 % de sombra. "
                                             "Con sombra de más de 55 % el cafetal casi no responde al abono."),
            ("Fraccione según la lluvia", "2 aplicaciones al año (cada ≈ 6 meses) en zonas secas o años «El Niño»; 3 (cada ≈ 4 meses) en zonas lluviosas o años «La Niña»; "
                                          "en zonas con más de 3.500 mm se podría aumentar ≈ 25 % y no fertilizar en los meses de más lluvia. DAP y óxido de magnesio, en una sola dosis al año."),
            ("Escoja el momento", "Cuando el suelo esté húmedo en los primeros 5–10 cm y vaya a seguir así por dos meses. En zonas bimodales, al empezar las lluvias; en unimodales, "
                                  "con la entrada de las aguas y la segunda 1 o 2 meses antes de que terminen. Rinde más abonar en los 2–3 primeros meses tras la floración que 2 meses antes de la cosecha."),
            ("Aplique así", "Al voleo en el plato del árbol (entre el tallo y la gotera), sin quitar la hojarasca y con el plato libre de arvenses agresivas. Corona, media luna o banda no producen más."),
            ("Encale cada 2 años", "Según pH y calcio (el plan lo calcula): una sola vez, sin fraccionar, limpiando antes el plato, ≈ 2 meses antes o después de fertilizar. Máximo 250 g de cal por planta."),
            ("Sume lo orgánico", "Pulpa descompuesta 6–12 kg por árbol al año, o lombrinaza 2–3 kg, pueden reemplazar parte del químico. 100 @ de café dejan ≈ 2.700 kg de pulpa fresca que equivalen a ≈ 70 kg de fertilizantes comerciales."),
            ("Cuide el suelo, no sólo el abono", "El abono rinde más con desyerbas oportunas, prácticas de conservación que controlen la erosión (se va la capa superficial, rica en materia orgánica y nitrógeno), "
                                                  "aprovechamiento de los residuos orgánicos de la finca y, donde hay sequías largas, árboles de sombra como el guamo (Inga), que aportan materia orgánica. "
                                                  "Usar sólo el nitrógeno necesario también frena la acidificación."),
            ("Registre y evalúe", "Anote producción por lote y lo aplicado en la bitácora; compare años. Un buen plan mantiene hojas en las ramas con frutos hasta la cosecha."),
        ],
        "tabla": _tabla(["Nutriente", "Se mira en", "Dosis (kg/ha/año) según el nivel del suelo"], tabla,
                        "Para más de 7.500 plantas/ha y sombra < 35 % (Boletín Técnico 32, Tablas 16–19; Manual del cafetero 2013, Tabla 7). Sin análisis: N 300 · P₂O₅ 50 · K₂O 260 · MgO 50 · S 50."),
        "tabla2": _tabla(["Nivel de sombra", "> 7.500 pl/ha", "5.000 – 7.500", "< 5.000"], factores,
                         "Factor por el que se multiplican las dosis. Las combinaciones que Cenicafé no tabula usan la columna contigua."),
        "personal": personal,
        "errores": ["Usar una fórmula «de siempre» sin saber qué necesita el suelo.", "Aplicar la dosis de potasio de más: induce deficiencia de magnesio.",
                    "Fertilizar en el mes más seco o en el aguacero.", "Sobre-encalar."],
        "fuentes": _fuentes("BT32", "MC2013", "AT424", "LIB2022"),
    }


def _etapa_zoca(ctx):
    v, hoy, base, densidad = ctx["valores"], ctx["hoy"], ctx["base"], ctx["densidad"]
    eventos = cenicafe.calendario_zoca(mo=v.get("materia_organica"), p=v.get("fosforo"), k=v.get("potasio"))
    filas = [_fila_evento(e, base if ctx["finca"] and ctx["finca"].etapa == "zoca" else None, hoy) for e in eventos]
    cal8 = cenicafe.cal_por_hoyo(v.get("ph"), v.get("calcio"), "zoca")
    return {
        "id": "zoca", "num": 7, "titulo": "Renovación por zoca", "cuando": "Meses 2 – 18 después del corte", "duracion": "12 meses",
        "resumen": "Al zoquear se pierde hasta el 60 % de la biomasa de raíces, por eso la respuesta al abono llega tarde. La planta crece más rápido que una siembra "
                   "nueva: las dosis son mayores. Desde el mes 12 se abona como cafetal en producción.",
        "pasos": [
            ("Espere para abonar", "Empiece 2 a 3 meses después del corte y de seleccionar los chupones (en algunos sitios se puede esperar hasta 6 meses sin perder la primera cosecha)."),
            ("Dosis del primer año", "N a los 2 y 6 meses; fósforo y potasio, a los 6 meses (tabla). Desde los meses 12 y 18, kg/ha como cafetal en producción."),
            ("Encale a los 8 meses", "La cal es algo mayor que en siembra nueva (140 g con pH ≤ 4,0 y Ca ≤ 1,5; 40 g con pH 5,0–5,5 y Ca ≤ 1,5), en superficie y sin fraccionar."),
            ("Podas menos fuertes", "En calavera o pulmón mueren menos raíces: la recuperación es más rápida y se puede empezar 2 a 3 meses después, al llegar las lluvias, con las dosis más altas."),
        ],
        "zoca": {"filas": filas, "cal8": cal8, "propio": ctx["suelo"] is not None},
        "tabla": _tabla(["Contenido de MO", "Nutriente", "Mes 2", "Mes 6"],
                        [["MO ≤ 8 %", "N (g/planta)", "14", "16"], ["MO > 8 %", "N (g/planta)", "12", "14"],
                         ["P ≤ 30 mg/kg", "P₂O₅ (g/planta)", "—", "6"], ["K ≤ 0,4 cmol/kg", "K₂O (g/planta)", "—", "10"]],
                        "Boletín Técnico 32, Tablas 9–11. Mes = meses después de la zoca."),
        "fuentes": _fuentes("BT32", "LIB2022", "MC2013"),
    }


SINTOMAS = [
    ("Nitrógeno (N)", "móvil", "Hojas viejas", "Amarillamiento parejo; caída de hojas en ramas productivas; pocos brotes. En casos graves, hojas nuevas amarillas y muerte descendente."),
    ("Fósforo (P)", "móvil", "Hojas viejas", "Amarillamiento desparejo con manchas rojizas. En plantas muy jóvenes: poco crecimiento y hojas verde opaco."),
    ("Potasio (K)", "móvil", "Hojas viejas", "Necrosis en la punta y los bordes; defoliación si es severo."),
    ("Magnesio (Mg)", "móvil", "Hojas viejas", "Amarillo entre las nervaduras (que siguen verdes) y caída de hojas en las ramas con frutos."),
    ("Calcio (Ca)", "inmóvil", "Hojas nuevas", "Clorosis en los bordes; hojas onduladas; muerte de puntos de crecimiento en casos graves."),
    ("Azufre (S)", "inmóvil", "Hojas nuevas", "Amarillamiento parejo de hojas nuevas; las viejas cerca del ápice (3.º y 4.º par) siguen verdes."),
    ("Boro (B)", "inmóvil", "Brotes y hojas nuevas", "Manchas café en brotes, muerte de yemas terminales, «verde aceituna» en V invertida en hojas viejas, corchosidad en nervaduras y en la base del fruto."),
    ("Zinc (Zn)", "inmóvil", "Hojas nuevas", "Hojas pequeñas, lanceoladas y con clorosis entre nervaduras; entrenudos cortos."),
    ("Manganeso (Mn)", "inmóvil", "Hojas nuevas", "Hojas más grandes de lo normal, verde claro parejo con nervaduras algo más oscuras. Poco frecuente."),
    ("Hierro (Fe)", "inmóvil", "Hojas nuevas", "Amarillo verdoso a casi blanco con nervaduras verdes formando una red fina. Casi siempre es pH alto, encharcamiento o exceso de cal."),
]


def _etapa_seguimiento(ctx):
    return {
        "id": "seguimiento", "num": 8, "titulo": "Seguimiento: síntomas, hojas y registros", "cuando": "Siempre", "duracion": "continuo",
        "resumen": "Es más importante tener un buen plan de nutrición que saber reconocer los síntomas; aun así, las plantas avisan. Compare siempre con plantas normales del mismo lote.",
        "pasos": [
            ("Dónde mirar según la edad", "Nutrientes móviles (N, P, K, Mg): en plantas de menos de 2 años, las hojas viejas de las ramas bajeras; después, la zona productiva, y se acentúa con la maduración "
                                          "de los frutos. Nutrientes inmóviles (Ca, S, B, Zn, Mn, Fe): hojas nuevas de todas las ramas, a cualquier edad."),
            ("Confirme con la IA y con el campo", "Suba una foto de la hoja en «Nueva hoja» y responda las preguntas de verificación. Otras causas (plagas, raíces, herbicidas) dan síntomas parecidos."),
            ("Análisis foliar (opcional)", "Tómelo 6 meses antes de la cosecha: 20 plantas al azar por lote homogéneo, 4 ramas de la zona productiva por planta, la hoja del 3.º o 4.º nudo desde el ápice, "
                                           "en la mañana, en bolsa de papel y sin suelo ni polvo. Si hay sospecha, muestree por separado plantas normales y afectadas."),
            ("Lleve registros", "Producción por lote y año, fechas, productos y cantidades: permiten juzgar si el plan funciona."),
        ],
        "sintomas": SINTOMAS,
        "foliar": cenicafe.FOLIAR_NORMAL,
        "errores": ["Fertilizar por el color de la hoja sin confirmar: pueden ser raíces, plagas, agua o herbicidas.",
                    "Corregir hierro o manganeso con foliares: Cenicafé no los recomienda; se corrige el pH, el drenaje y el exceso de cal."],
        "fuentes": _fuentes("AT478", "MC2013", "VAL"),
    }


MITOS = [
    ("Fertilizantes foliares", "Las hojas los absorben, pero Cenicafé no ha demostrado beneficio en la producción, ni en almácigo ni en producción. Para el hierro la vía foliar se desaconseja."),
    ("Compuestos granulados «rinden más»", "En ensayos en tres localidades, la mezcla física de fuentes simples produjo igual que el complejo granulado con las mismas cantidades de nutrientes; cuesta menos."),
    ("Aplicar en media luna, corona o tapar el abono", "No hay diferencia en producción frente al voleo en el plato. El voleo sin quitar la hojarasca es lo más barato."),
    ("Nitrato de calcio o «cal líquida» para la acidez", "No modifican el pH ni controlan el aluminio. El yeso baja el aluminio pero no sube el pH."),
    ("Encalar sin análisis", "La cal sólo sirve si hay acidez; el exceso causa deficiencias de hierro y manganeso muy difíciles de corregir."),
    ("Mucha urea, «porque es barata»", "El nitrógeno acidifica el suelo: 300 kg N/ha al año bajaron el pH 0,27 y la capacidad de retener nutrientes 25 % en cuatro años."),
]


def _mapa_etapas(ctx):
    return [
        {"id": "analisis", "cuando": "Antes de sembrar", "que": "Análisis de suelo"},
        {"id": "germinador", "cuando": "Mes 0–2", "que": "Germinador (sin abono)"},
        {"id": "almacigo", "cuando": "Mes 2–8", "que": "Almácigo: sustrato + fósforo"},
        {"id": "hoyo", "cuando": "Siembra", "que": "Hoyo: cal y materia orgánica"},
        {"id": "levante", "cuando": "Mes 2·6·10·14·18", "que": "Fertilización por edad"},
        {"id": "transicion", "cuando": "Mes 10–24", "que": "Floración y paso a producción"},
        {"id": "produccion", "cuando": "Desde el mes 18", "que": "Kg/ha por análisis de suelo"},
        {"id": "zoca", "cuando": "Tras el corte", "que": "Renovación por zoca"},
        {"id": "seguimiento", "cuando": "Siempre", "que": "Síntomas, hojas y registros"},
    ]


def _conservar(params, propios):
    """Parámetros GET de las otras calculadoras, para no perderlos al enviar un formulario."""
    pares = params.lists() if hasattr(params, "lists") else [(k, [v]) for k, v in params.items()]
    return [(k, v) for k, valores in pares for v in valores if k not in propios and k != "finca"]


def _siguiente(finca, etapas, hoy):
    """Próxima acción de nutrición de la finca elegida."""
    if not finca:
        return None
    por_id = {e["id"]: e for e in etapas}
    editar = reverse("finca_editar", args=[finca.pk])
    if finca.etapa in ("levante", "zoca"):
        bloque = por_id["levante" if finca.etapa == "levante" else "zoca"]
        filas = bloque["levante"]["filas"] if finca.etapa == "levante" else bloque["zoca"]["filas"]
        if not finca.fecha_siembra:
            return {"titulo": "Registre la fecha de " + ("siembra" if finca.etapa == "levante" else "zoqueo"),
                    "detalle": "Con ella se programa cada fertilización por edad del cultivo.", "url": editar}
        base = finca.fecha_siembra
        for f in filas:
            fecha = add_months(base, f["mes"])
            if fecha >= hoy - timedelta(days=30):
                n = {k: f[k] for k in ("N", "P2O5", "K2O", "MgO") if f.get(k)}
                nutr = " + ".join(f"{v} g {k.replace('2O5', '₂O₅').replace('2O', '₂O')}" for k, v in n.items())
                return {"titulo": f"Mes {f['mes']}: {f['mezcla']} g de mezcla por planta", "detalle": f"{fecha:%d/%m/%Y} · {nutr}",
                        "url": "#levante" if finca.etapa == "levante" else "#zoca"}
        return {"titulo": "Paso a la etapa de producción", "detalle": "Cambie la etapa de la finca para calcular las dosis en kg/ha.", "url": editar}
    return {"titulo": "Revisar el plan anual de fertilización", "detalle": "Dosis por lote, mezcla al menor costo y calendario según la lluvia.",
            "url": reverse("plan_nutricional", args=[finca.pk])}


def construir(finca, params=None, hoy=None):
    """Contexto completo de la página para una finca (o sin finca, con valores de referencia)."""
    params = params or {}
    hoy = hoy or timezone.localdate()
    analisis = _analisis_de(finca)
    densidad = finca.densidad if finca else agronomia.DENSIDAD_REFERENCIA
    suelo = agronomia.interpretar_suelo(analisis, "levante", densidad) if analisis else None
    base = finca.fecha_siembra if finca else None
    edad = None
    if base:
        edad = max((hoy.year - base.year) * 12 + hoy.month - base.month, 0)
    ctx = {"finca": finca, "params": params, "hoy": hoy, "densidad": densidad, "suelo": suelo,
           "valores": (suelo or {}).get("valores", {}), "base": base, "edad": edad,
           "plantas": round(float(finca.area_ha) * densidad) if finca else densidad}
    etapas = [f(ctx) for f in (_etapa_analisis, _etapa_germinador, _etapa_almacigo, _etapa_hoyo, _etapa_levante,
                                _etapa_transicion, _etapa_produccion, _etapa_zoca, _etapa_seguimiento)]
    actual = ETAPA_ACTUAL.get(finca.etapa) if finca else None
    return {"etapas": etapas, "mapa": _mapa_etapas(ctx), "actual": actual, "edad": edad, "base": base, "suelo": suelo,
            "siguiente": _siguiente(finca, etapas, hoy),
            "conservar_almacigo": _conservar(params, {"plantas", "mezcla"}),
            "conservar_hoyo": _conservar(params, {"hoyo_largo", "hoyo_ancho", "hoyo_hondo"}),
            "precios_info": precios_oficiales.vigentes(), "mitos": MITOS, "fuentes": _fuentes(*cenicafe.FUENTES.keys()), "hoy": hoy,
            "densidad": densidad, "plantas": ctx["plantas"], "con_analisis": analisis is not None}

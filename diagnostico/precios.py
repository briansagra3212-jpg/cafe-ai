"""Precios de los insumos: oficiales del DANE (SIPSA-I) cuando hay internet y estimados cuando no.

Fuente: Sistema de Información de Precios y Abastecimiento del Sector Agropecuario, componente de Insumos y Factores
Asociados a la Producción Agropecuaria (SIPSA-I), del DANE. Se publica en datos.gov.co como un ZIP con CSV (no hay
API fila a fila), y se actualiza con meses de rezago: «actualizado» significa «lo último que publicó el DANE».

Flujo:
  1. `actualizar()` busca en el catálogo de datos.gov.co el conjunto SIPSA-I más reciente, descarga el ZIP, toma la
     mediana nacional del precio por kilo de los últimos 3 meses de cada producto y la guarda en `PrecioReferencia`.
  2. `vigentes()` entrega el precio de cada producto: el oficial guardado o, si no hay (sin conexión o producto que el
     DANE no reporta), el estimado incluido aquí, calculado con SIPSA-I 2025 (oct–dic).
  3. Los precios propios que escribe el usuario en el plan siempre mandan sobre ambos.
"""
import csv
import io
import json
import re
import statistics
import threading
import urllib.parse
import urllib.request
import zipfile
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

CATALOGO_URL = "https://www.datos.gov.co/api/catalog/v1?" + urllib.parse.urlencode(
    {"q": "SIPSA - I Insumos y Factores Asociados", "limit": 20})
VISTA_URL = "https://www.datos.gov.co/api/views/{id}.json"
USER_AGENT = "CafeAI-precios/1.0"
FUENTE = "DANE · SIPSA-I (datos.gov.co)"
MAX_DESCARGA = 100 * 1024 * 1024        # 100 MB comprimido
MAX_DESCOMPRIMIDO = 600 * 1024 * 1024  # 600 MB descomprimido
VIGENCIA_DIAS = 30           # a partir de aquí se intenta actualizar de nuevo
REINTENTO_HORAS = 6          # espera entre intentos automáticos fallidos

# Estimados (COP/kg) calculados con la mediana nacional de SIPSA-I 2025, oct–dic. Los productos que el DANE no reporta
# (kieserita, sulfato de potasio, bórax, Nitrón, óxido de magnesio, yeso) NO tienen precio oficial: se muestran como
# «sin fuente oficial» para que el productor escriba el de su almacén.
ESTIMADOS = {"urea": 2720, "dap": 4200, "kcl": 2240, "sulfato_amonio": 1595, "dolomita": 340, "cal_agricola": 360,
              "compuesto_cafe": 3000, "compuesto_25_4_24": 2680, "roca_fosforica": 641}
PERIODO_ESTIMADO = "SIPSA-I 2025 (oct–dic)"

# producto -> (patrón del nombre, patrón a excluir, kg mínimos/máximos del bulto)
PATRONES = {
    "urea": (r"\bUREA\b.*46|46.*\bUREA\b", r"FOLIAR|SOLUBLE", (25, 50)),
    "dap": (r"\bDAP\b|FOSFATO DIAM.NICO", r"SOLUBLE", (25, 50)),
    "kcl": (r"CLORURO DE POTASIO|\bKCL\b", r"SOLUBLE|CRISTALES", (25, 50)),
    "sulfato_amonio": (r"SULFATO DE AMONIO", r"", (25, 50)),
    "dolomita": (r"DOLOMITA", r"", (25, 50)),
    "cal_agricola": (r"CAL AGR.COLA|CARBONATO DE CALCIO", r"", (25, 50)),
    "compuesto_cafe": (r"17-6-18-2", r"", (25, 50)),
    "compuesto_25_4_24": (r"25-4-24", r"", (25, 50)),
    "roca_fosforica": (r"ROCA FOSF|FOSFORITA", r"", (25, 50)),
    "kieserita": (r"KIESERITA|SULFATO DE MAGNESIO", r"SOLUBLE|HEPTAHIDRAT|FOLIAR", (25, 50)),
    "oxido_magnesio": (r".XIDO DE MAGNESIO", r"", (25, 50)),
    "borax": (r"B.RAX", r"", (25, 50)),
    "sop": (r"SULFATO DE POTASIO", r"SOLUBLE", (25, 50)),
}
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}


def _get(url, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)


def _mes_clave(texto):
    """'dic-25' -> (2025, 12) para ordenar; None si no se entiende."""
    m = re.match(r"\s*([a-záéíóú]{3})\D*(\d{2,4})", texto.lower())
    if not m or m.group(1) not in MESES:
        return None
    anio = int(m.group(2))
    return (anio + 2000 if anio < 100 else anio, MESES[m.group(1)])


def calcular_desde_zip(contenido, meses=3):
    """Mediana nacional del precio por kg (COP) de cada producto, con los últimos `meses` del archivo.

    Devuelve ({codigo: {'precio_kg', 'n'}}, 'oct–dic 2025'). Lanza ValueError si el archivo no es el esperado.
    """
    z = zipfile.ZipFile(io.BytesIO(contenido))
    if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
        raise ValueError("el ZIP descomprimido es demasiado grande")
    nombre = next((n for n in z.namelist() if n.lower().endswith(".csv") and "insumos agr" in n.lower()), None)
    if not nombre:
        raise ValueError("El ZIP no trae el CSV de insumos agrícolas.")
    texto = z.read(nombre).decode("utf-8", errors="replace")
    delimitador = ";" if texto.split("\n", 1)[0].count(";") > 3 else ","
    lector = csv.reader(io.StringIO(texto), delimiter=delimitador)
    next(lector, None)
    filas = []
    for fila in lector:
        if len(fila) < 8:
            continue
        clave = _mes_clave(fila[0])
        if clave:
            filas.append((clave, fila[3].upper(), fila[6], fila[7]))
    if not filas:
        raise ValueError("El CSV de insumos no tiene filas legibles.")
    recientes = sorted({f[0] for f in filas})[-meses:]
    patrones = {c: (re.compile(i), re.compile(e) if e else None, r) for c, (i, e, r) in PATRONES.items()}
    muestras = {c: [] for c in PATRONES}
    for clave, articulo, unidad, precio in filas:
        if clave not in recientes:
            continue
        partes = unidad.split("|")
        if len(partes) < 3 or not partes[0].upper().startswith("BULTO") or not partes[2].isdigit():
            continue
        kg = int(partes[2])
        valor = re.sub(r"\D", "", precio)
        if not valor or kg <= 0:
            continue
        for codigo, (incluye, excluye, (kmin, kmax)) in patrones.items():
            if incluye.search(articulo) and not (excluye and excluye.search(articulo)) and kmin <= kg <= kmax:
                muestras[codigo].append(int(valor) / kg)
    resultado = {c: {"precio_kg": round(statistics.median(v)), "n": len(v)} for c, v in muestras.items() if len(v) >= 3}
    a, b = recientes[0], recientes[-1]
    periodo = f"{list(MESES)[a[1] - 1]}–{list(MESES)[b[1] - 1]} {b[0]}" if a != b else f"{list(MESES)[b[1] - 1]} {b[0]}"
    return resultado, periodo


def url_ultimo_zip():
    """Busca en datos.gov.co el conjunto SIPSA-I más reciente y devuelve la URL de su ZIP."""
    with _get(CATALOGO_URL, 12) as r:
        datos = json.loads(r.read().decode("utf-8"))
    candidatos = []
    for item in datos.get("results", []):
        recurso = item.get("resource", {})
        nombre = recurso.get("name", "")
        if re.search(r"SIPSA\s*-\s*I\b", nombre) and "Insumos" in nombre + recurso.get("description", ""):
            anios = [int(a) for a in re.findall(r"20\d\d", nombre)]
            candidatos.append((max(anios) if anios else 0, recurso.get("updatedAt", ""), recurso.get("id")))
    if not candidatos:
        raise ValueError("No se encontró el conjunto SIPSA-I en datos.gov.co.")
    ident = sorted(candidatos)[-1][2]
    with _get(VISTA_URL.format(id=ident), 12) as r:
        vista = json.loads(r.read().decode("utf-8"))
    url = (vista.get("metadata", {}).get("accessPoints") or {}).get("application/zip")
    if not url:
        raise ValueError("El conjunto no publica un ZIP descargable.")
    return url


def actualizar(timeout=180):
    """Descarga y guarda los precios oficiales. Devuelve (ok, mensaje). Nunca lanza por falta de conexión."""
    from .models import PrecioReferencia
    cache.set("precios_ultimo_intento", timezone.now(), 60 * 60 * 24)
    try:
        url = url_ultimo_zip()
        with _get(url, timeout) as r:
            contenido = r.read(MAX_DESCARGA + 1)
        if len(contenido) > MAX_DESCARGA:
            raise ValueError("el archivo es demasiado grande")
        precios, periodo = calcular_desde_zip(contenido)
    except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as error:
        return False, f"No se pudo consultar el DANE ({error.__class__.__name__}). Se siguen mostrando los precios anteriores o estimados."
    if not precios:
        return False, "El archivo del DANE no trajo precios de los productos del plan."
    ahora = timezone.now()
    for codigo, d in precios.items():
        PrecioReferencia.objects.update_or_create(
            codigo=codigo, defaults={"precio_kg": d["precio_kg"], "periodo": periodo, "observaciones": d["n"], "actualizado_en": ahora})
    cache.delete("precios_vigentes")
    return True, f"Precios actualizados con {FUENTE}: {len(precios)} productos, periodo {periodo}."


def vigentes():
    """{'precios': {codigo: COP/kg}, 'origen': {codigo: 'dane'|'estimado'}, 'periodo', 'actualizado', 'estado'}"""
    guardado = cache.get("precios_vigentes")
    if guardado:
        return guardado
    from .models import PrecioReferencia
    filas = {p.codigo: p for p in PrecioReferencia.objects.all()}
    precios, origen = dict(ESTIMADOS), {c: "estimado" for c in ESTIMADOS}  # los demás: «sin_fuente»
    for codigo, p in filas.items():
        precios[codigo], origen[codigo] = p.precio_kg, "dane"
    actualizado = max((p.actualizado_en for p in filas.values()), default=None)
    periodo = next((p.periodo for p in filas.values()), None)
    info = {"precios": precios, "origen": origen, "periodo": periodo or PERIODO_ESTIMADO, "actualizado": actualizado,
            "oficial": bool(filas), "fuente": FUENTE,
            "vencido": actualizado is None or timezone.now() - actualizado > timedelta(days=VIGENCIA_DIAS)}
    cache.set("precios_vigentes", info, 300)
    return info


def precio_referencia(codigo, defecto):
    """COP/kg vigente del producto; `defecto` si no hay oficial ni estimado."""
    return vigentes()["precios"].get(codigo, defecto)


def intentar_en_segundo_plano():
    """Si los precios están vencidos, intenta actualizarlos sin bloquear la página (útil al volver la conexión)."""
    from django.conf import settings
    if not getattr(settings, "PRECIOS_ACTUALIZACION_AUTOMATICA", True) or not vigentes()["vencido"]:
        return False
    ultimo = cache.get("precios_ultimo_intento")
    if ultimo and timezone.now() - ultimo < timedelta(hours=REINTENTO_HORAS):
        return False
    cache.set("precios_ultimo_intento", timezone.now(), 60 * 60 * 24)
    threading.Thread(target=actualizar, daemon=True).start()
    return True

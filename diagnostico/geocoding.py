"""Búsqueda de direcciones combinando varios proveedores.

Proveedores, consultados en paralelo:
  - Google Geocoding (solo si hay GOOGLE_MAPS_API_KEY): la mejor cobertura de direcciones urbanas.
  - Esri / ArcGIS World Geocoder: direcciones exactas y veredas en Colombia. Con ARCGIS_API_KEY
    se pide con forStorage=true (necesario según sus términos para guardar el resultado).
  - Photon (OpenStreetMap, komoot): búsqueda difusa, lugares y números de casa.
  - Nominatim (OpenStreetMap): respaldo, calles y municipios.

También entiende coordenadas pegadas ("1.8447, -76.0457", formato grados/minutos/segundos)
y enlaces de Google Maps (incluidos los cortos maps.app.goo.gl).
"""
import json
import math
import re
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

from django.conf import settings

USER_AGENT = "CafeAI-diagnostico/1.0"
TIMEOUT = 7

# Orden de precisión: menor = más preciso.
PRECISION = {
    "exacta": (0, "Dirección exacta"),
    "calle": (1, "Calle"),
    "lugar": (2, "Lugar"),
    "vereda": (3, "Localidad / vereda"),
    "municipio": (4, "Municipio"),
    "region": (5, "Región"),
    "coordenadas": (0, "Coordenadas"),
}

ABREVIATURAS = [
    (r"\b(?:cra|kra|kr|cr|carr|crr)\.?(?=\s*\d)", "Carrera"),
    (r"\b(?:cll|cl|cal)\.?(?=\s*\d)", "Calle"),
    (r"\b(?:av|avda)\.?(?=\s)", "Avenida"),
    (r"\b(?:dg|diag)\.?(?=\s*\d)", "Diagonal"),
    (r"\b(?:tv|trans|tr)\.?(?=\s*\d)", "Transversal"),
    (r"\bak\.?(?=\s*\d)", "Avenida Carrera"),
    (r"\bac\.?(?=\s*\d)", "Avenida Calle"),
    (r"\bvda\.?(?=\s)", "Vereda"),
    (r"\bmpio\.?(?=\s)", "Municipio"),
]


def normalizar(texto):
    """Expande abreviaturas de nomenclatura colombiana: 'Cra 4 #6-50' -> 'Carrera 4 # 6-50'."""
    t = " ".join(texto.split())
    for patron, reemplazo in ABREVIATURAS:
        t = re.sub(patron, reemplazo, t, flags=re.IGNORECASE)
    t = re.sub(r"\s*(?:#|n[°ºo.]\s*|no\.?\s+)\s*(\d)", r" # \1", t, flags=re.IGNORECASE)
    return t


def sin_numero_de_casa(texto):
    """'Carrera 4 # 6-50, Pitalito' -> 'Carrera 4, Pitalito' (OSM rara vez tiene placas en Colombia)."""
    return re.sub(r"\s#\s*[\w-]+(?:\s*-\s*\w+)?", "", texto).strip(" ,")


# ---------- Coordenadas y enlaces de Google Maps ----------

_NUM = r"-?\d{1,3}(?:\.\d+)?"
_DMS = r"(\d{1,3})\s*°\s*(\d{1,2})\s*['′]\s*(\d{1,2}(?:\.\d+)?)\s*(?:\"|″|'')?\s*([NSEWO])"
HOSTS_ENLACE_CORTO = {"maps.app.goo.gl", "goo.gl", "g.co"}


def _valida(lat, lon):
    return -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)


def _coordenadas_en(texto):
    patrones = [
        r"@(" + _NUM + r"),(" + _NUM + r")",               # .../@1.84,-76.04,17z
        r"!3d(" + _NUM + r")!4d(" + _NUM + r")",           # data=!3d1.84!4d-76.04
        r"[?&](?:q|ll|query|center|destination)=(" + _NUM + r")(?:,|%2C)\s*(" + _NUM + r")",
        r"^\s*\(?(" + _NUM + r")\s*[,;\s]\s*(" + _NUM + r")\)?\s*$",  # 1.8447, -76.0457
    ]
    for patron in patrones:
        m = re.search(patron, texto, flags=re.IGNORECASE)
        if m:
            lat, lon = float(m.group(1)), float(m.group(2))
            if _valida(lat, lon):
                return lat, lon
    partes = re.findall(_DMS, texto, flags=re.IGNORECASE)
    if len(partes) == 2:
        valores = []
        for grados, minutos, segundos, hemisferio in partes:
            v = float(grados) + float(minutos) / 60 + float(segundos) / 3600
            valores.append((-v if hemisferio.upper() in "SWO" else v, hemisferio.upper()))
        (a, ha), (b, _) = valores
        lat, lon = (a, b) if ha in "NS" else (b, a)
        if _valida(lat, lon):
            return lat, lon
    return None


def _resolver_enlace_corto(texto):
    """Sigue la redirección de maps.app.goo.gl para obtener la URL completa (solo hosts de Google)."""
    m = re.search(r"https?://([\w.-]+)/\S+", texto)
    if not m or m.group(1).lower() not in HOSTS_ENLACE_CORTO:
        return None
    try:
        peticion = urllib.request.Request(m.group(0), headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(peticion, timeout=TIMEOUT) as r:
            return urllib.parse.unquote(r.geturl())
    except Exception:
        return None


def desde_coordenadas_o_enlace(texto):
    coords = _coordenadas_en(urllib.parse.unquote(texto))
    if not coords and re.search(r"https?://", texto):
        destino = _resolver_enlace_corto(texto)
        coords = _coordenadas_en(destino) if destino else None
    if not coords:
        return None
    lat, lon = coords
    return {"nombre": f"{lat:.6f}, {lon:.6f}", "detalle": "Ubicación exacta a partir de coordenadas",
            "lat": lat, "lon": lon, "precision": "coordenadas", "fuente": "Coordenadas", "puntaje": 100}


# ---------- Proveedores ----------

def _get_json(url, headers=None):
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(peticion, timeout=TIMEOUT) as r:
        return json.load(r)


def _pais():
    return (getattr(settings, "GEOCODER_PAIS", "CO") or "").upper()


def google(consulta):
    clave = getattr(settings, "GOOGLE_MAPS_API_KEY", "")
    if not clave:
        return []
    params = {"address": consulta, "key": clave, "language": "es"}
    if _pais():
        params["region"] = _pais().lower()
    datos = _get_json("https://maps.googleapis.com/maps/api/geocode/json?" + urllib.parse.urlencode(params))
    tipos = {"street_address": "exacta", "premise": "exacta", "subpremise": "exacta", "route": "calle",
             "point_of_interest": "lugar", "establishment": "lugar", "neighborhood": "vereda",
             "sublocality": "vereda", "locality": "municipio", "administrative_area_level_2": "municipio"}
    resultados = []
    for d in datos.get("results", [])[:5]:
        precision = next((tipos[t] for t in d.get("types", []) if t in tipos), "region")
        principal, _, resto = d["formatted_address"].partition(", ")
        loc = d["geometry"]["location"]
        resultados.append({"nombre": principal, "detalle": resto, "lat": loc["lat"], "lon": loc["lng"],
                           "precision": precision, "fuente": "Google", "puntaje": 100})
    return resultados


def esri(consulta):
    params = {"f": "json", "SingleLine": consulta, "maxLocations": 5, "langCode": "ES",
              "outFields": "Addr_type,PlaceName,City,Region"}
    if _pais():
        params["countryCode"] = {"CO": "COL"}.get(_pais(), _pais())
    clave = getattr(settings, "ARCGIS_API_KEY", "")
    if clave:
        params.update({"token": clave, "forStorage": "true"})
    datos = _get_json("https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?"
                      + urllib.parse.urlencode(params))
    tipos = {"PointAddress": "exacta", "Subaddress": "exacta", "StreetAddress": "exacta", "StreetInt": "calle",
             "StreetName": "calle", "StreetAddressExt": "calle", "POI": "lugar", "Locality": "vereda",
             "Neighborhood": "vereda", "District": "vereda", "City": "municipio", "Subregion": "municipio",
             "Postal": "municipio", "Region": "region", "Country": "region"}
    resultados = []
    for c in datos.get("candidates", []):
        if c.get("score", 0) < 75:
            continue
        principal, _, resto = c["address"].partition(", ")
        resultados.append({"nombre": principal, "detalle": resto, "lat": c["location"]["y"], "lon": c["location"]["x"],
                           "precision": tipos.get(c["attributes"].get("Addr_type"), "lugar"),
                           "fuente": "Esri", "puntaje": c["score"]})
    return resultados


def photon(consulta):
    params = {"q": consulta, "limit": 8}
    if _pais() == "CO":
        params.update({"lat": 4.6, "lon": -74.1})  # sesgo hacia Colombia
    datos = _get_json("https://photon.komoot.io/api/?" + urllib.parse.urlencode(params))
    tipos = {"house": "exacta", "street": "calle", "locality": "vereda", "district": "vereda",
             "city": "municipio", "county": "municipio", "state": "region", "country": "region"}
    resultados = []
    for f in datos.get("features", []):
        p = f["properties"]
        if _pais() and p.get("countrycode", "").upper() != _pais():
            continue
        calle = " ".join(x for x in [p.get("street"), p.get("housenumber")] if x)
        nombre = p.get("name") or calle or p.get("city") or ""
        detalle = ", ".join(x for x in [calle if calle != nombre else "", p.get("district"), p.get("city"),
                                        p.get("state")] if x)
        lon, lat = f["geometry"]["coordinates"]
        precision = tipos.get(p.get("type"), "lugar")
        if precision == "exacta" and p.get("name"):
            precision = "lugar"  # negocio o sitio con nombre, no una placa
        resultados.append({"nombre": nombre, "detalle": detalle, "lat": lat, "lon": lon,
                           "precision": precision, "fuente": "OpenStreetMap", "puntaje": 85})
    return resultados


def nominatim(consulta):
    params = {"q": consulta, "format": "jsonv2", "limit": 5, "accept-language": "es", "addressdetails": 0}
    if _pais():
        params["countrycodes"] = _pais().lower()
    datos = _get_json("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params))
    resultados = []
    for d in datos:
        rango = int(d.get("place_rank", 30))
        precision = ("exacta" if rango >= 28 else "calle" if rango >= 26 else "vereda" if rango >= 17
                     else "municipio" if rango >= 13 else "region")
        principal, _, resto = d["display_name"].partition(", ")
        resultados.append({"nombre": principal, "detalle": resto, "lat": float(d["lat"]), "lon": float(d["lon"]),
                           "precision": precision, "fuente": "OpenStreetMap", "puntaje": 70})
    return resultados


# ---------- Combinación ----------

def _distancia_m(a, b):
    dlat = (a["lat"] - b["lat"]) * 111320
    dlon = (a["lon"] - b["lon"]) * 111320 * math.cos(math.radians(a["lat"]))
    return math.hypot(dlat, dlon)


PALABRAS_VACIAS = {"calle", "carrera", "avenida", "diagonal", "transversal", "vereda", "municipio", "finca",
                   "barrio", "sector", "colombia", "departamento", "del", "los", "las", "por", "via"}
ORDEN_CON_PLACA = ["coordenadas", "exacta", "calle", "lugar", "vereda", "municipio", "region"]
ORDEN_SIN_PLACA = ["coordenadas", "vereda", "municipio", "lugar", "calle", "exacta", "region"]


def _plano(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def _relevancia(resultado, palabras):
    """Fracción de palabras significativas de la consulta (municipio, vereda, nombre) presentes en el resultado."""
    if not palabras:
        return 1
    texto = _plano(f"{resultado['nombre']} {resultado['detalle']}")
    return sum(1 for p in palabras if p in texto) / len(palabras)


def combinar(listas, consulta=""):
    """Une resultados, quita duplicados cercanos (<150 m) y ordena por relevancia, precisión y puntaje."""
    palabras = [p for p in re.findall(r"[a-zñ]{4,}", _plano(consulta)) if p not in PALABRAS_VACIAS]
    # Lo escrito tras la última coma suele ser el municipio/departamento: debe coincidir.
    contexto = [p for p in re.findall(r"[a-zñ]{4,}", _plano(consulta.rpartition(",")[2])) if p not in PALABRAS_VACIAS]         if "," in consulta else []
    orden = ORDEN_CON_PLACA if re.search(r"#|\d+\s*-\s*\d+", consulta) else ORDEN_SIN_PLACA
    todos = [r for lista in listas for r in lista]
    for r in todos:
        r["relevancia"] = _relevancia(r, palabras)
        if contexto and _relevancia(r, contexto) == 0:
            r["relevancia"] *= 0.3
        r["relevancia"] = round(r["relevancia"], 2)
    if any(r["relevancia"] > 0 for r in todos):
        todos = [r for r in todos if r["relevancia"] > 0]
    todos.sort(key=lambda r: (-r["relevancia"], orden.index(r["precision"]), -r["puntaje"]))
    unicos, vistos = [], set()
    for r in todos:
        # Mismo nombre y lugar (p. ej. tramos de una calle) o a menos de 150 m: se muestra una sola vez.
        firma = (_plano(r["nombre"]), _plano(r["detalle"]).split(",")[0].strip())
        if firma in vistos or any(_distancia_m(r, u) < 150 for u in unicos):
            continue
        vistos.add(firma)
        r["precision_nombre"] = PRECISION[r["precision"]][1]
        unicos.append(r)
    return unicos[:8]


def buscar(consulta):
    """Devuelve (resultados, errores). Nunca lanza: los proveedores caídos se omiten."""
    directo = desde_coordenadas_o_enlace(consulta)
    if directo:
        directo["precision_nombre"] = PRECISION["coordenadas"][1]
        return [directo], []
    texto = normalizar(consulta)
    corto = sin_numero_de_casa(texto)
    tareas = [(google, texto), (esri, texto), (photon, texto), (nominatim, corto)]
    if corto != texto:
        tareas += [(photon, corto), (esri, corto)]
    if "," in texto:
        tareas.append((esri, texto.split(",", 1)[1].strip()))  # respaldo: solo municipio/departamento
    listas, errores = [], []
    with ThreadPoolExecutor(max_workers=len(tareas)) as pool:
        futuros = {pool.submit(fn, q): fn.__name__ for fn, q in tareas}
        hechos, pendientes = wait(futuros, timeout=TIMEOUT + 2)
        for futuro in hechos:
            try:
                listas.append(futuro.result())
            except Exception:
                errores.append(futuros[futuro])
        errores.extend(futuros[f] for f in pendientes)
    return combinar(listas, texto), errores

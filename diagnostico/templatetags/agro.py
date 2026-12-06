from django import template

register = template.Library()


def _miles(valor):
    try:
        return f"{round(float(valor)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return valor


@register.filter
def miles(valor):
    """1043500 -> 1.043.500 (separador de miles colombiano)."""
    return _miles(valor)


@register.filter
def pesos(valor):
    """1043500 -> $1.043.500"""
    return f"${_miles(valor or 0)}"


@register.filter
def bulto(precio_kg):
    """2720 -> $136.000 (bulto de 50 kg)."""
    try:
        return f"${_miles(float(precio_kg) * 50)}"
    except (TypeError, ValueError):
        return ""


@register.filter
def clave(diccionario, llave):
    """{{ dosis|clave:"N" }} -> valor del diccionario."""
    try:
        return diccionario.get(llave)
    except AttributeError:
        return None


@register.filter
def nutriente(codigo):
    """'P2O5' -> 'P₂O₅'."""
    return {"P2O5": "P₂O₅", "K2O": "K₂O"}.get(codigo, codigo)


@register.filter
def restar(a, b):
    try:
        return (a or 0) - (b or 0)
    except TypeError:
        return None


@register.filter
def etiqueta(deficiencia):
    """Nombre en español aunque el diagnóstico antiguo haya guardado la clave en inglés («nitrogen-N»)."""
    from ..agronomia import clave_de
    from ..inference import DISPLAY_LABELS
    return DISPLAY_LABELS.get(clave_de(deficiencia), deficiencia)

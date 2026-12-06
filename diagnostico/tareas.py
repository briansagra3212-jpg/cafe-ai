"""«¿Qué hago hoy?»: la tarea más urgente del productor y las siguientes, ordenadas por prioridad.

Fuentes: recomendaciones del agrónomo, revisiones de seguimiento de los diagnósticos, fracciones del plan nutricional,
análisis de suelo vencidos y los pasos de primer uso. Cada tarea trae un botón principal grande (pensado para el campo).
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from .models import AnalisisSuelo, DiagnosticoHoja, Finca, PlanNutricional, Recomendacion

URGENCIA = {"vencida": 0, "hoy": 1, "alta": 2, "pronto": 3, "media": 4, "baja": 5}


def _cuando(dias):
    if dias < 0:
        return f"Vencida hace {-dias} día{'s' if dias != -1 else ''}", "vencida"
    if dias == 0:
        return "Para hoy", "hoy"
    if dias <= 7:
        return f"En {dias} día{'s' if dias != 1 else ''}", "pronto"
    return f"En {dias} días", "media"


def tareas(usuario, limite=12):
    hoy = timezone.localdate()
    lista = []
    fincas = list(Finca.objects.filter(usuario=usuario))

    # 1. Primer uso
    if not fincas:
        lista.append({"clave": "primer-finca", "urgencia": "alta", "icono": "finca", "titulo": "Registrar la finca",
                      "detalle": "Con la finca y sus lotes cada diagnóstico queda ubicado en el mapa.",
                      "boton": "Registrar finca", "url": reverse("finca_nueva") + "?next=bienvenida"})
    if not DiagnosticoHoja.objects.filter(usuario=usuario, demostracion=False).exists():
        lista.append({"clave": "primer-foto", "urgencia": "alta", "icono": "camara", "titulo": "Tomar la foto de una hoja",
                      "detalle": "Elija una hoja con síntomas: el modelo identifica la deficiencia en segundos.",
                      "boton": "Tomar foto", "url": reverse("subir")})

    # 2. Recomendaciones del agrónomo
    for r in Recomendacion.objects.filter(finca__usuario=usuario, estado__in=("pendiente", "en_curso")).select_related("finca", "lote", "autor__perfil"):
        if r.fecha_limite:
            cuando, urgencia = _cuando((r.fecha_limite - hoy).days)
            urgencia = urgencia if urgencia in ("vencida", "hoy") else ("alta" if r.prioridad == "alta" else urgencia)
        else:
            cuando, urgencia = "Sin fecha límite", r.prioridad
        autor = getattr(getattr(r.autor, "perfil", None), "nombre_visible", r.autor.get_username())
        lista.append({"clave": f"rec-{r.pk}", "urgencia": urgencia, "icono": "agronomo", "titulo": r.titulo,
                      "detalle": f"Recomendación de {autor} · {r.finca.nombre}{' · ' + r.lote.codigo if r.lote else ''}",
                      "cuando": cuando, "boton": "Ver recomendación", "url": reverse("recomendacion", args=[r.pk]),
                      "hecho": reverse("recomendacion", args=[r.pk]), "recomendacion": r})

    # 3. Revisiones de seguimiento (foto de las hojas nuevas): la más urgente sola y el resto agrupado
    revisiones = []
    for d in DiagnosticoHoja.objects.filter(usuario=usuario, demostracion=False, estado=DiagnosticoHoja.EN_PROCESO,
                                            proxima_revision__isnull=False,
                                            proxima_revision__lte=hoy + timedelta(days=3)).select_related("finca", "lote"):
        cuando, urgencia = _cuando((d.proxima_revision - hoy).days)
        revisiones.append({"clave": f"rev-{d.pk}", "urgencia": urgencia, "icono": "camara",
                           "titulo": f"Foto de seguimiento: {d.titulo}",
                           "detalle": f"{d.deficiencia}{' · ' + d.finca.nombre if d.finca else ''}{' · ' + d.lote.codigo if d.lote else ''}",
                           "cuando": cuando, "boton": "Tomar foto de seguimiento", "url": reverse("detalle", args=[d.pk]) + "#seguimiento",
                           "dia": d.proxima_revision})
    revisiones.sort(key=lambda t: t["dia"], reverse=True)   # la vencida más reciente primero: es la que aún tiene sentido
    lista += revisiones[:1]
    if len(revisiones) > 1:
        resto = revisiones[1:]
        lista.append({"clave": "rev-resto", "urgencia": "media", "icono": "camara",
                      "titulo": f"{len(resto)} foto{'s' if len(resto) != 1 else ''} de seguimiento más",
                      "detalle": "Diagnósticos en proceso con la revisión vencida o cercana.",
                      "boton": "Ver diagnósticos en proceso", "url": reverse("historial") + "?estado=en_proceso"})

    # 4. Plan nutricional: próxima fracción o encalado
    for plan in PlanNutricional.objects.filter(finca__in=fincas).select_related("finca"):
        try:
            from . import nutricion
            datos = nutricion.calcular(plan, nutricion.clima_historico(plan.finca.latitud, plan.finca.longitud))
        except Exception:
            continue
        proxima = datos.get("proxima")
        if proxima and proxima["dias"] <= 14:
            cuando, urgencia = _cuando(proxima["dias"])
            lista.append({"clave": f"fr-{plan.pk}-{proxima['n']}", "urgencia": urgencia, "icono": "abono",
                          "titulo": f"Fertilizar: fracción {proxima['n']} en {plan.finca.nombre}",
                          "detalle": f"{proxima['fecha']:%d/%m/%Y} · {proxima['motivo']}", "cuando": cuando,
                          "boton": "Ver qué aplicar", "url": reverse("plan_nutricional", args=[plan.finca_id]) + f"#fraccion-{proxima['n']}"})
        enc = datos.get("encalado")
        if enc and not enc["hecha"] and (enc["fecha"] - hoy).days <= 14:
            cuando, urgencia = _cuando((enc["fecha"] - hoy).days)
            lista.append({"clave": f"cal-{plan.pk}", "urgencia": urgencia, "icono": "abono", "titulo": f"Encalar en {plan.finca.nombre}",
                          "detalle": f"{enc['fecha']:%d/%m/%Y} · sin fraccionar, con el plato limpio", "cuando": cuando,
                          "boton": "Ver dosis de cal", "url": reverse("plan_nutricional", args=[plan.finca_id]) + "#encalado"})

    # 5. Análisis de suelo
    for f in fincas:
        ultimo = AnalisisSuelo.objects.filter(finca=f).order_by("-fecha").first()
        if ultimo is None or (hoy - ultimo.fecha).days > 730:
            lista.append({"clave": f"suelo-{f.pk}", "urgencia": "baja", "icono": "suelo",
                          "titulo": f"{'Tomar' if ultimo is None else 'Repetir'} el análisis de suelo de {f.nombre}",
                          "detalle": "Sin análisis las dosis se calculan con el criterio general de Cenicafé." if ultimo is None
                          else f"El último es del {ultimo.fecha:%d/%m/%Y}: vale por unos 2 años.",
                          "boton": "Registrar análisis", "url": reverse("suelo_nuevo", args=[f.pk])})

    lista.sort(key=lambda t: URGENCIA.get(t["urgencia"], 9))
    return lista[:limite]

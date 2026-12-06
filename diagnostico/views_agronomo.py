"""Modo agrónomo, asesoría de fincas, recomendaciones, asistente de primer uso y «¿Qué hago hoy?»."""
import logging
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from . import acceso, agronomia, agronomo, nutricion, tareas, trazabilidad
from .forms_agronomo import PerfilForm, RecomendacionForm, ValidacionForm, VisitaForm
from .inference import DISPLAY_LABELS
from .models import Asesoria, DiagnosticoHoja, Finca, InvitacionAsesoria, PlanNutricional, Recomendacion
from .seguridad import limitar

seguridad = logging.getLogger("seguridad")


def solo_agronomo(vista):
    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if not acceso.es_agronomo(request.user):
            raise Http404
        return vista(request, *args, **kwargs)
    return envoltura


# ============================================================================ productor
@login_required
def hoy(request):
    """Pantalla de campo: la tarea más urgente en grande y las siguientes debajo."""
    lista = tareas.tareas(request.user)
    p = acceso.perfil(request.user)
    if p.asistente == "pendiente" and _pasos_asistente(request.user)["listo_para_cerrar"]:
        p.asistente = "completo"
        p.save(update_fields=["asistente"])
    return render(request, "diagnostico/hoy.html", {"principal": lista[0] if lista else None, "siguientes": lista[1:6],
                                                     "total": len(lista), "hoy": timezone.localdate()})


def _pasos_asistente(usuario):
    finca = Finca.objects.filter(usuario=usuario).order_by("creada_en").first()
    diagnostico = DiagnosticoHoja.objects.filter(usuario=usuario, demostracion=False).order_by("creado_en").first()
    pasos = [
        {"n": 1, "titulo": "Registrar la finca", "texto": "Nombre, ubicación en el mapa y número de lotes. Toma un par de minutos.",
         "hecho": bool(finca), "url": reverse("finca_nueva") + "?next=bienvenida", "boton": "Registrar finca",
         "resultado": finca.nombre if finca else ""},
        {"n": 2, "titulo": "Tomar la primera foto", "texto": "Una hoja con síntomas, completa y con buena luz. El modelo responde en segundos.",
         "hecho": bool(diagnostico), "url": reverse("subir") + (f"?finca={finca.pk}" if finca else ""), "boton": "Tomar foto",
         "resultado": DISPLAY_LABELS.get(agronomia.clave_de(diagnostico.deficiencia), diagnostico.deficiencia) if diagnostico else ""},
        {"n": 3, "titulo": "Ver qué hacer", "texto": "La aplicación ordena las tareas del cultivo por urgencia: revisiones, fertilización y recomendaciones.",
         "hecho": False, "url": reverse("hoy"), "boton": "Ver qué hago hoy", "resultado": ""},
    ]
    actual = next((p for p in pasos if not p["hecho"]), pasos[-1])
    return {"pasos": pasos, "actual": actual["n"], "listo_para_cerrar": pasos[0]["hecho"] and pasos[1]["hecho"],
            "diagnostico": diagnostico}


@login_required
def bienvenida(request):
    p = acceso.perfil(request.user)
    if request.method == "POST":
        p.asistente = "omitido"
        p.save(update_fields=["asistente"])
        return redirect("panel")
    if p.es_agronomo:
        return redirect("agronomo_cartera")
    return render(request, "diagnostico/bienvenida.html", _pasos_asistente(request.user))


@login_required
def perfil(request):
    p = acceso.perfil(request.user)
    form = PerfilForm(request.POST or None, instance=p)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Perfil actualizado.")
        return redirect("agronomo_cartera" if p.es_agronomo else "panel")
    return render(request, "diagnostico/perfil.html", {"form": form, "perfil": p})


@login_required
def mi_asesoria(request):
    """El productor da acceso a su agrónomo (código de invitación) y revisa o retira los accesos."""
    fincas = Finca.objects.filter(usuario=request.user)
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "invitar":
            elegidas = fincas.filter(pk__in=[x for x in request.POST.getlist("fincas") if x.isdigit()])
            if elegidas:
                inv = acceso.crear_invitacion(request.user, elegidas, request.POST.get("suelo") == "1")
                request.session["codigo_nuevo"] = inv.codigo
                seguridad.info("invitacion asesoria usuario=%s fincas=%s", request.user.pk, list(elegidas.values_list("pk", flat=True)))
            else:
                messages.error(request, "Seleccione al menos una finca.")
        elif accion == "revocar":
            a = get_object_or_404(Asesoria, pk=request.POST.get("asesoria"), finca__usuario=request.user)
            a.activa, a.revocada_en = False, timezone.now()
            a.save(update_fields=["activa", "revocada_en"])
            seguridad.info("asesoria revocada id=%s usuario=%s", a.pk, request.user.pk)
        elif accion == "anular":
            InvitacionAsesoria.objects.filter(pk=request.POST.get("invitacion"), productor=request.user, usada_en__isnull=True).delete()
        return redirect("mi_asesoria")
    asesorias = Asesoria.objects.filter(finca__usuario=request.user, activa=True).select_related("finca", "agronomo__perfil")
    return render(request, "diagnostico/mi_asesoria.html", {
        "fincas": fincas, "asesorias": asesorias, "codigo_nuevo": request.session.pop("codigo_nuevo", None),
        "invitaciones": [i for i in InvitacionAsesoria.objects.filter(productor=request.user).prefetch_related("fincas") if i.vigente],
        "recomendaciones": Recomendacion.objects.filter(finca__usuario=request.user).select_related("finca", "lote", "autor__perfil")[:40],
        "dias": acceso.DIAS_INVITACION,
    })


@login_required
def recomendacion(request, pk):
    r = get_object_or_404(Recomendacion.objects.select_related("finca", "lote", "autor__perfil", "diagnostico", "analisis"), pk=pk)
    es_dueno = r.finca.usuario_id == request.user.pk
    es_asesor = bool(acceso.asesoria(request.user, r.finca))
    if not (es_dueno or es_asesor):
        raise Http404
    if request.method == "POST":
        estado = request.POST.get("estado")
        if es_dueno and estado in ("en_curso", "hecha"):
            r.estado = estado
            r.respuesta = request.POST.get("respuesta", r.respuesta)[:2000]
            r.atendida_en = timezone.now() if estado == "hecha" else None
            r.save(update_fields=["estado", "respuesta", "atendida_en"])
        elif es_asesor and estado in ("pendiente", "descartada", "hecha"):
            r.estado = estado
            r.save(update_fields=["estado"])
        return redirect(request.POST.get("volver") or reverse("recomendacion", args=[pk]))
    return render(request, "diagnostico/recomendacion.html", {"r": r, "es_dueno": es_dueno, "es_asesor": es_asesor})


# ============================================================================ agrónomo
@solo_agronomo
def agronomo_cartera(request):
    if request.method == "POST":
        if limitar("vincular", request.user.pk, maximo=10, ventana=600):
            messages.error(request, "Demasiados intentos. Espere unos minutos.")
            return redirect("agronomo_cartera")
        vinculadas, error = acceso.usar_invitacion(request.user, request.POST.get("codigo"))
        if error:
            messages.error(request, error)
        else:
            seguridad.info("asesoria vinculada agronomo=%s fincas=%s", request.user.pk, [f.pk for f in vinculadas])
            messages.success(request, f"Finca{'s' if len(vinculadas) != 1 else ''} vinculada{'s' if len(vinculadas) != 1 else ''}: "
                             + ", ".join(f.nombre for f in vinculadas) + ".")
        return redirect("agronomo_cartera")
    datos = agronomo.cartera(request.user)
    return render(request, "diagnostico/agronomo_cartera.html", {
        **datos, "por_validar": agronomo.pendientes_validacion(request.user),
        "recomendaciones": Recomendacion.objects.filter(autor=request.user, estado__in=("pendiente", "en_curso"))
        .select_related("finca", "lote")[:10],
        "perfil": acceso.perfil(request.user),
    })


@solo_agronomo
def agronomo_finca(request, pk):
    finca = acceso.finca_asesorada_o_404(request.user, pk)
    rec_form = RecomendacionForm(finca=finca, prefix="rec")
    visita_form = VisitaForm(finca=finca, prefix="vis")
    if request.method == "POST":
        if request.POST.get("accion") == "recomendacion":
            rec_form = RecomendacionForm(request.POST, finca=finca, prefix="rec")
            if rec_form.is_valid():
                r = rec_form.save(commit=False)
                r.finca, r.autor = finca, request.user
                r.save()
                messages.success(request, "Recomendación enviada al productor.")
                return redirect(f"{reverse('agronomo_finca', args=[pk])}#recomendaciones")
        elif request.POST.get("accion") == "visita":
            visita_form = VisitaForm(request.POST, finca=finca, prefix="vis")
            if visita_form.is_valid():
                v = visita_form.save(commit=False)
                v.finca, v.agronomo = finca, request.user
                v.save()
                visita_form.save_m2m()
                messages.success(request, "Visita registrada.")
                return redirect(f"{reverse('agronomo_finca', args=[pk])}#visitas")
    suelo = agronomo.estado_suelo(finca)
    concord = agronomo.concordancia(finca)
    plan = PlanNutricional.objects.filter(finca=finca).first()
    plan_datos = None
    if plan:
        try:
            plan_datos = nutricion.calcular(plan, nutricion.clima_historico(finca.latitud, finca.longitud))
        except Exception:
            logging.getLogger("django.request").exception("Plan nutricional de la finca %s", pk)
    a = acceso.asesoria(request.user, finca)
    recientes = list(agronomo.diagnosticos_recientes(finca))
    recomendaciones = finca.recomendaciones.select_related("lote", "autor__perfil")
    return render(request, "diagnostico/agronomo_finca.html", {
        "recientes": {"total": len(recientes), "sin_validar": sum(1 for d in recientes if not d.validacion),
                      "con_deficiencia": sum(1 for d in recientes if agronomia.clave_de(d.deficiencia) not in ("healthy", ""))},
        "abiertas": sum(1 for r in recomendaciones if r.abierta), "vencidas": sum(1 for r in recomendaciones if r.vencida),
        "finca": finca, "productor": acceso.perfil(finca.usuario), "asesoria": a,
        "suelo": suelo, "matriz": agronomo.matriz_lotes(finca), "series": agronomo.series_suelo(finca),
        "concordancia": concord, "alertas": agronomo.alertas_finca(finca, suelo, concord),
        "por_lote": agronomo.deficiencias_por_lote(finca),
        "diagnosticos": finca.diagnosticos.filter(demostracion=False).select_related("lote")[:30],
        "analisis": finca.analisis_suelo.select_related("lote"),
        "plan": plan, "plan_datos": plan_datos,
        "recomendaciones": recomendaciones,
        "visitas": finca.visitas.select_related("agronomo__perfil").prefetch_related("lotes"),
        "linea": agronomo.linea_de_tiempo(finca),
        "rec_form": rec_form, "visita_form": visita_form, "hoy": timezone.localdate(),
    })


@solo_agronomo
def agronomo_diagnostico(request, pk):
    d = acceso.diagnostico_visible_o_404(request.user, pk)
    if not d.finca or not acceso.asesoria(request.user, d.finca):
        raise Http404
    form = ValidacionForm(request.POST or None, initial={"estado": d.validacion.get("estado", "confirmado"),
                                                          "clase": d.validacion.get("clase", agronomia.clave_de(d.deficiencia)),
                                                          "nota": d.validacion.get("nota", "")})
    if request.method == "POST" and form.is_valid():
        p = acceso.perfil(request.user)
        clase = form.cleaned_data["clase"] or agronomia.clave_de(d.deficiencia)
        d.validacion = {"estado": form.cleaned_data["estado"], "clase": clase, "clase_nombre": DISPLAY_LABELS.get(clase, clase),
                        "nota": form.cleaned_data["nota"],
                        "por": request.user.pk, "nombre": p.nombre_visible, "matricula": p.matricula,
                        "fecha": timezone.now().isoformat(timespec="seconds")}
        d.save(update_fields=["validacion"])
        messages.success(request, "Validación guardada.")
        return redirect(f"{reverse('agronomo_finca', args=[d.finca_id])}#diagnosticos")
    plan = agronomia.plan(d, inicio=agronomia.inicio_de(d))
    return render(request, "diagnostico/agronomo_diagnostico.html", {
        "d": d, "form": form, "plan": plan, "traza": trazabilidad.para_mostrar(d),
        "probabilidades": sorted(((DISPLAY_LABELS.get(k, k), v) for k, v in (d.probabilidades or {}).items()), key=lambda kv: -kv[1]),
        "suelo": agronomia.interpretar_suelo(agronomia.suelo_para(d), d.finca.etapa, d.finca.densidad), "seguimientos": d.seguimientos.all(), "muestras": d.muestras.all(),
        "aplicaciones": d.aplicaciones.all(), "recomendaciones": d.recomendaciones.all(),
        "rec_form": RecomendacionForm(finca=d.finca, prefix="rec", initial={"diagnostico": d, "lote": d.lote, "tipo": "sanidad",
                                                                            "titulo": f"Corrección de {d.deficiencia.lower()}"}),
    })


@solo_agronomo
def agronomo_informe(request, pk):
    from . import reporte_agronomo
    finca = acceso.finca_asesorada_o_404(request.user, pk)
    pdf = reporte_agronomo.generar(finca, request.user)
    respuesta = HttpResponse(pdf, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'attachment; filename="informe_tecnico_{finca.pk}_{timezone.localdate():%Y%m%d}.pdf"'
    return respuesta

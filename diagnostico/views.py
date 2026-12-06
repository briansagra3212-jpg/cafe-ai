import hashlib
from pathlib import Path
import json

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from datetime import timedelta
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

import logging

from django.http import Http404

from . import acceso, agronomia, cenicafe, ciclo, geocoding, nutricion, precios, tareas, trazabilidad
from .seguridad import ip_cliente, limitar
from .subidas import validar_imagen
from .auth_forms import RegistroForm
from .forms import AnalisisSueloForm, AplicacionForm, DiagnosticoHojaForm, FincaForm, SeguimientoFotoForm
from . import inference
from .inference import DISPLAY_LABELS, NUTRIENT_INFO, SinHojaError, classify_leaf, prediction_metrics, resolver_modelo
from .models import AnalisisSuelo, Aplicacion, DiagnosticoHoja, Finca, FotoMuestra, Lote, PlanNutricional, SeguimientoFoto


seguridad = logging.getLogger("seguridad")


def service_worker(request):
    """/sw.js: en la raíz para que el service worker controle todo el sitio (no sólo /static/)."""
    ruta = settings.BASE_DIR / "static" / "js" / "sw.js"
    respuesta = HttpResponse(ruta.read_text(encoding="utf-8"), content_type="application/javascript; charset=utf-8")
    respuesta["Cache-Control"] = "no-cache"
    respuesta["Service-Worker-Allowed"] = "/"
    return respuesta


def favicon(request):
    """/favicon.ico: los navegadores lo piden aunque la página declare otro ícono; evita el 404 en la consola."""
    respuesta = HttpResponse((settings.BASE_DIR / "static" / "img" / "app" / "icono-192.png").read_bytes(), content_type="image/png")
    respuesta["Cache-Control"] = "public, max-age=604800"
    return respuesta


def sin_conexion(request):
    """Página que el service worker muestra cuando el teléfono no alcanza el servidor de Café AI."""
    return render(request, "offline.html")


def registro(request):
    if not settings.REGISTRO_ABIERTO:
        raise Http404
    if request.method == "POST":
        if limitar("registro", ip_cliente(request), maximo=5, ventana=3600):
            return HttpResponse("Demasiados registros desde esta dirección. Inténtalo más tarde.", status=429)
        form = RegistroForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            seguridad.info("registro usuario=%s ip=%s", usuario.get_username(), ip_cliente(request))
            login(request, usuario)
            return redirect("agronomo_cartera" if acceso.es_agronomo(usuario) else "bienvenida")
    else:
        form = RegistroForm()
    return render(request, "registration/registro.html", {"form": form})


@login_required
def subir_hoja(request):
    fincas = (Finca.objects.filter(usuario=request.user).annotate(total_diagnosticos=Count("diagnosticos"))
              .prefetch_related("lista_lotes"))
    if request.method == "POST":
        form = DiagnosticoHojaForm(request.POST, request.FILES, usuario=request.user)
        es_fetch = request.headers.get("x-requested-with") == "fetch"
        resultado = None
        extras = request.FILES.getlist("fotos_extra")[:inference.MAX_HOJAS_MUESTRA - 1]
        if form.is_valid():
            modelo = resolver_modelo(form.cleaned_data["modelo"])
            try:
                resultado = classify_leaf(request.FILES["foto"], modelo)
                resultados_extra = _analizar_extras(extras, modelo)
                resultado = inference.combinar([resultado] + resultados_extra, modelo)
            except SinHojaError as error:
                # No hay hoja en la foto: se avisa en lugar de inventar un diagnóstico (y en lugar de un error 500).
                if es_fetch:
                    return JsonResponse({"ok": False, "sin_hoja": True, "mensaje": str(error)})
                form.add_error("foto", str(error))
            except Exception:
                logging.getLogger("django.request").exception("Fallo al analizar la imagen subida")
                mensaje = "No se pudo analizar esta imagen. Prueba con otra foto (JPG o PNG) tomada con buena luz."
                if es_fetch:
                    return JsonResponse({"ok": False, "error_analisis": True, "mensaje": mensaje})
                form.add_error("foto", mensaje)
        if resultado is not None:
            diagnostico = form.save(commit=False)
            diagnostico.usuario = request.user
            diagnostico.modelo = modelo
            for campo, valor in resultado.items():
                setattr(diagnostico, campo, valor)
            diagnostico.trazabilidad = trazabilidad.registrar(request.FILES["foto"], modelo, resultado)
            if extras:
                diagnostico.trazabilidad["muestras"] = [{"imagen_sha256": trazabilidad.sha256_archivo(f)} for f in extras]
            diagnostico.proxima_revision = timezone.localdate() + timedelta(days=21)
            diagnostico.cronograma = agronomia.plan(diagnostico)["calendario"]
            diagnostico.save()
            for orden, (archivo, r) in enumerate(zip(extras, resultados_extra), start=2):
                FotoMuestra.objects.create(diagnostico=diagnostico, orden=orden, foto=archivo, deficiencia=r["deficiencia"],
                                           confianza=r["confianza"], probabilidades=r["probabilidades"])
            if request.headers.get("x-requested-with") == "fetch":
                # La pantalla de análisis muestra el resultado real antes de ir al diagnóstico.
                principales = sorted(diagnostico.probabilidades.items(), key=lambda kv: kv[1], reverse=True)[:3]
                return JsonResponse({
                    "ok": True,
                    "url": reverse("detalle", args=[diagnostico.pk]),
                    "deficiencia": diagnostico.deficiencia,
                    "confianza": float(diagnostico.confianza),
                    "principales": [{"nombre": DISPLAY_LABELS.get(k, k), "prob": round(v, 1)} for k, v in principales],
                })
            return redirect("detalle", pk=diagnostico.pk)
        if es_fetch:
            errores = [str(m) for lista in form.errors.values() for m in lista]
            return JsonResponse({"ok": False, "errores": True, "mensaje": " ".join(errores) or "Revise los datos del formulario."})
    else:
        seleccion = request.GET.get("finca")
        if seleccion is None and fincas and request.GET.get("sin_finca") != "1":
            seleccion = fincas[0].pk
        form = DiagnosticoHojaForm(usuario=request.user, initial={"finca": seleccion, "lote": request.GET.get("lote")})
    finca_actual = str(form["finca"].value() or "")
    lote_actual = str(form["lote"].value() or "")
    return render(request, "diagnostico/subir.html", {
        "form": form,
        "fincas": fincas,
        "fincas_json": [_finca_json(f) for f in fincas],
        "finca_actual": finca_actual,
        "lote_actual": lote_actual,
        "sin_finca": request.GET.get("sin_finca") == "1" or (request.method == "POST" and not finca_actual),
        "v4": inference.v4_disponible(),
        "max_extra": inference.MAX_HOJAS_MUESTRA - 1,
    })


def _analizar_extras(archivos, modelo):
    """Hojas adicionales del mismo lote: se validan como la principal y se analizan con el mismo modelo."""
    resultados = []
    for n, archivo in enumerate(archivos, start=2):
        try:
            validar_imagen(archivo)
        except ValidationError as error:
            raise SinHojaError(f"Hoja {n}: {' '.join(error.messages)}")
        try:
            resultados.append(classify_leaf(archivo, modelo))
        except SinHojaError:
            raise SinHojaError(f"No se reconoce una hoja en la foto adicional n.º {n}. Retírela o reemplácela e intente de nuevo.")
    return resultados


def _finca_json(finca_obj):
    return {
        "id": str(finca_obj.pk),
        "nombre": finca_obj.nombre,
        "ubicacion": finca_obj.ubicacion or "Sin dirección registrada",
        "lat": float(finca_obj.latitud) if finca_obj.latitud is not None else None,
        "lon": float(finca_obj.longitud) if finca_obj.longitud is not None else None,
        "area": float(finca_obj.area_ha),
        "lotes": finca_obj.lotes,
        "altitud": f"{finca_obj.altitud} m" if finca_obj.altitud else "—",
        "variedad": finca_obj.variedad or "—",
        "suelo": finca_obj.tipo_suelo or "—",
        "foto": finca_obj.foto.url if finca_obj.foto else "",
        "url": reverse("finca_detalle", args=[finca_obj.pk]),
        "plano": finca_obj.plano(),
    }


@login_required
def historial(request):
    diagnosticos = DiagnosticoHoja.objects.filter(usuario=request.user).select_related("finca", "lote")
    g = request.GET
    f = {"q": g.get("q", "").strip(), "estado": g.get("estado", ""), "finca": g.get("finca", ""), "lote": g.get("lote", ""),
         "deficiencia": g.get("deficiencia", ""), "desde": _fecha(g.get("desde")), "hasta": _fecha(g.get("hasta")),
         "demo": g.get("demo", "")}
    if f["q"]:
        diagnosticos = diagnosticos.filter(titulo__icontains=f["q"])
    if f["estado"] in dict(DiagnosticoHoja.ESTADOS):
        diagnosticos = diagnosticos.filter(estado=f["estado"])
    if f["finca"] == "sin":
        diagnosticos = diagnosticos.filter(finca__isnull=True)
    elif f["finca"].isdigit():
        diagnosticos = diagnosticos.filter(finca_id=int(f["finca"]))
        if f["lote"].isdigit():
            diagnosticos = diagnosticos.filter(lote_id=int(f["lote"]))
    if f["deficiencia"] in DISPLAY_LABELS:
        diagnosticos = diagnosticos.filter(Q(deficiencia=DISPLAY_LABELS[f["deficiencia"]]) | Q(deficiencia=f["deficiencia"]))
    if f["desde"]:
        diagnosticos = diagnosticos.filter(creado_en__date__gte=f["desde"])
    if f["hasta"]:
        diagnosticos = diagnosticos.filter(creado_en__date__lte=f["hasta"])
    if f["demo"] != "1":
        diagnosticos = diagnosticos.filter(demostracion=False)
    fincas_usuario = Finca.objects.filter(usuario=request.user).prefetch_related("lista_lotes")
    activos = sum(1 for k in ("q", "estado", "finca", "deficiencia", "desde", "hasta") if f[k])
    return render(request, "diagnostico/historial.html", {
        "diagnosticos": diagnosticos, "f": f, "fincas": fincas_usuario, "activos": activos,
        "clases": [(k, v) for k, v in DISPLAY_LABELS.items()],
        "evolucion": _evolucion(diagnosticos), "por_clase": _frecuentes(diagnosticos),
        "hay_demos": DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=True).exists(),
        "total_usuario": DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=False).count(),
    })


def _fecha(texto):
    try:
        return timezone.datetime.strptime(texto or "", "%Y-%m-%d").date()
    except ValueError:
        return None


MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _evolucion(diagnosticos):
    """Diagnósticos por mes (con y sin deficiencia), del primer al último mes del filtro; máximo 24 meses."""
    conteo = {}
    for creado, deficiencia in diagnosticos.values_list("creado_en", "deficiencia"):
        local = timezone.localtime(creado)
        mes = (local.year, local.month)
        fila = conteo.setdefault(mes, [0, 0])
        fila[0 if (agronomia.clave_de(deficiencia) or deficiencia) == "healthy" else 1] += 1
    if not conteo:
        return None
    a, m = min(conteo)
    fin = max(conteo)
    meses = []
    while (a, m) <= fin:
        meses.append((a, m))
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    meses = meses[-24:]
    etiquetas = [f"{MESES_CORTOS[mm - 1]} {str(aa)[2:]}" for aa, mm in meses]
    sanas = [conteo.get(k, [0, 0])[0] for k in meses]
    deficiencias = [conteo.get(k, [0, 0])[1] for k in meses]
    return {"etiquetas": etiquetas, "sanas": sanas, "deficiencias": deficiencias,
            "filas": list(zip(etiquetas, deficiencias, sanas))}


@login_required
def panel(request):
    perfil = acceso.perfil(request.user)
    if perfil.es_agronomo and not Finca.objects.filter(usuario=request.user).exists():
        return redirect("agronomo_cartera")
    registros = DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=False)
    finca = Finca.objects.filter(usuario=request.user).order_by("-creada_en").first()
    lista_tareas = tareas.tareas(request.user, limite=4)
    context = {
        "total": registros.count(),
        "saludables": registros.filter(deficiencia__icontains="saludable").count(),
        "en_proceso": registros.filter(estado=DiagnosticoHoja.EN_PROCESO).count(),
        "insuficientes": registros.filter(estado=DiagnosticoHoja.INSUFICIENTE).count(),
        "resueltos": registros.filter(estado=DiagnosticoHoja.RESUELTO).count(),
        "frecuentes": _frecuentes(registros),
        "proximos": registros.filter(proxima_revision__isnull=False, proxima_revision__lte=timezone.localdate() + timedelta(days=7)).order_by("proxima_revision")[:5],
        "hoy": timezone.localdate(),
        "v4": inference.v4_disponible(),
        "finca_reciente": finca,
        "total_fincas": Finca.objects.filter(usuario=request.user).count(),
        "proxima_accion": _proxima_accion(request.user, finca, registros),
        "tarea": lista_tareas[0] if lista_tareas else None, "mas_tareas": max(len(lista_tareas) - 1, 0),
        "asistente": perfil.asistente == "pendiente" and not perfil.es_agronomo,
        "recomendaciones_abiertas": request.user.fincas.filter(recomendaciones__estado__in=("pendiente", "en_curso")).count(),
    }
    return render(request, "diagnostico/panel.html", context)


def _proxima_accion(usuario, finca, registros):
    """Tarjeta «Próxima acción» del inicio en el celular: revisión vencida o cercana, luego la guía de nutrición."""
    hoy = timezone.localdate()
    revision = registros.filter(proxima_revision__isnull=False, estado=DiagnosticoHoja.EN_PROCESO).order_by("proxima_revision").first()
    if revision and revision.proxima_revision <= hoy + timedelta(days=7):
        dias = (revision.proxima_revision - hoy).days
        cuando = "vencida" if dias < 0 else "hoy" if dias == 0 else f"en {dias} día{'s' if dias != 1 else ''}"
        return {"titulo": f"Revisar «{revision.titulo}»", "detalle": f"Foto de seguimiento {cuando}",
                "url": reverse("detalle", args=[revision.pk]) + "#seguimiento", "tipo": "revision"}
    if finca:
        siguiente = ciclo.construir(finca).get("siguiente")
        if siguiente:
            return {**siguiente, "tipo": "nutricion"}
    if not registros.exists():
        return {"titulo": "Analizar la primera hoja", "detalle": "Tome la foto de una hoja con síntomas.", "url": reverse("subir"),
                "tipo": "inicio"}
    return None


def _frecuentes(registros):
    """Deficiencias más diagnosticadas (sin «Planta saludable»), con su porcentaje sobre las deficiencias."""
    conteo = {}
    for valor, n in registros.values_list("deficiencia").annotate(n=Count("id")):
        clave = agronomia.clave_de(valor) or valor   # agrupa etiquetas antiguas en inglés («boron-B») con las actuales
        if clave != "healthy":
            conteo[clave] = conteo.get(clave, 0) + n
    total = sum(conteo.values()) or 1
    mayor = max(conteo.values(), default=1)
    filas = sorted(conteo.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    return [{"deficiencia": DISPLAY_LABELS.get(c, c).replace("Deficiencia de ", "").capitalize(), "total": n,
             "pct": round(n * 100 / total), "altura": round(n * 100 / mayor)} for c, n in filas]


@login_required
def detalle(request, pk):
    diagnostico = get_object_or_404(DiagnosticoHoja, pk=pk, usuario=request.user)
    if request.method == "POST":
        if request.POST.get("accion") == "toggle_step":
            try:
                step_index = int(request.POST["step"])
                diagnostico.cronograma[step_index]["completado"] = not diagnostico.cronograma[step_index].get("completado", False)
                diagnostico.save(update_fields=["cronograma"])
            except (KeyError, IndexError, TypeError, ValueError):
                pass
        elif request.POST.get("accion") == "mark_insufficient":
            diagnostico.estado = DiagnosticoHoja.INSUFICIENTE
            diagnostico.tratamiento_no_suficiente = True
            diagnostico.save(update_fields=["estado", "tratamiento_no_suficiente"])
        elif request.POST.get("accion") == "clear_insufficient":
            diagnostico.estado = DiagnosticoHoja.RESUELTO
            diagnostico.tratamiento_no_suficiente = False
            diagnostico.save(update_fields=["estado", "tratamiento_no_suficiente"])
        elif request.POST.get("accion") == "mark_in_progress":
            diagnostico.estado = DiagnosticoHoja.EN_PROCESO
            diagnostico.tratamiento_no_suficiente = False
            diagnostico.save(update_fields=["estado", "tratamiento_no_suficiente"])
        elif request.POST.get("accion") == "add_followup":
            form = SeguimientoFotoForm(request.POST, request.FILES)
            if form.is_valid():
                seguimiento = form.save(commit=False)
                seguimiento.diagnostico = diagnostico
                try:
                    resultado = classify_leaf(request.FILES["foto"], diagnostico.modelo)
                    seguimiento.deficiencia = resultado["deficiencia"]
                    seguimiento.confianza = resultado["confianza"]
                    seguimiento.probabilidades = resultado["probabilidades"]
                    seguimiento.analisis_imagen = resultado["analisis_imagen"]
                except SinHojaError as error:
                    request.session["seguimiento_mensaje"] = str(error)
                    return redirect(f"{reverse('detalle', args=[pk])}#seguimiento")
                except Exception:
                    pass  # la foto se guarda aunque el análisis falle
                seguimiento.save()
            else:
                request.session["seguimiento_mensaje"] = " ".join(str(m) for lista in form.errors.values() for m in lista)
            return redirect(f"{reverse('detalle', args=[pk])}#seguimiento")
        elif request.POST.get("accion") == "update_notes":
            diagnostico.notas = request.POST.get("notas", "")[:5000]
            diagnostico.save(update_fields=["notas"])
        elif request.POST.get("accion") == "verificacion":
            diagnostico.verificacion = {
                clave: request.POST[f"q_{clave}"] for clave in agronomia.PREGUNTAS
                if request.POST.get(f"q_{clave}") in ("si", "no")
            }
            frecuencia = request.POST.get("frecuencia")
            if frecuencia in {c for c, *_ in cenicafe.FRECUENCIA_SINTOMAS}:
                diagnostico.verificacion["frecuencia"] = frecuencia
            diagnostico.severidad = agronomia.severidad(diagnostico)["nivel"]
            diagnostico.save(update_fields=["verificacion", "severidad"])
            return redirect(f"{reverse('detalle', args=[pk])}#diferencial")
        elif request.POST.get("accion") == "regenerar_plan":
            hechos = {p.get("accion") for p in diagnostico.cronograma if p.get("completado")}
            nuevo = agronomia.plan(diagnostico, inicio=agronomia.inicio_de(diagnostico))["calendario"]
            for paso in nuevo:
                paso["completado"] = paso["accion"] in hechos
            diagnostico.cronograma = nuevo
            diagnostico.save(update_fields=["cronograma"])
        elif request.POST.get("accion") == "registrar_aplicacion":
            form = AplicacionForm(request.POST)
            if form.is_valid():
                aplicacion = form.save(commit=False)
                aplicacion.usuario = request.user
                aplicacion.diagnostico = diagnostico
                aplicacion.finca = diagnostico.finca
                aplicacion.lote = diagnostico.lote
                aplicacion.save()
            return redirect(f"{reverse('detalle', args=[pk])}#bitacora")
        elif request.POST.get("accion") == "eliminar_aplicacion":
            diagnostico.aplicaciones.filter(pk=request.POST.get("aplicacion")).delete()
            return redirect(f"{reverse('detalle', args=[pk])}#bitacora")
        elif request.POST.get("accion") == "lote_estado" and diagnostico.lote:
            if request.POST.get("estado") in dict(Lote.ESTADOS):
                diagnostico.lote.estado = request.POST["estado"]
                diagnostico.lote.save(update_fields=["estado", "actualizado_en"])
        return redirect("detalle", pk=pk)
    _completar_analitica(diagnostico)
    agronomia.textos_vigentes(diagnostico)
    plan = agronomia.plan(diagnostico, inicio=agronomia.inicio_de(diagnostico))
    return render(request, "diagnostico/detalle.html", {
        "diagnostico": diagnostico,
        "followup_form": SeguimientoFotoForm(),
        "seguimiento_mensaje": request.session.pop("seguimiento_mensaje", None),
        "traza": trazabilidad.para_mostrar(diagnostico),
        "graficas": _datos_graficas(diagnostico),
        "nutriente": _nutriente(diagnostico),
        "plan": plan,
        "efectividad": agronomia.efectividad(diagnostico),
        "aplicaciones": diagnostico.aplicaciones.all(),
        "costo_aplicado": sum(a.costo or 0 for a in diagnostico.aplicaciones.all()),
        "aplicacion_form": AplicacionForm(initial=_inicial_aplicacion(plan), auto_id="ap_%s"),
        "catalogo": agronomia.PRODUCTOS.values(),
        "cronograma_antiguo": bool(diagnostico.cronograma) and "fecha" not in diagnostico.cronograma[0],
    })


def _inicial_aplicacion(plan):
    """Prellena el registro de aplicación con la primera opción del plan."""
    for op in plan["opciones"]:
        if op.get("opcional"):
            continue
        prod = op["productos"][0]
        foliar = op["tipo"] == "foliar"
        return {"tipo": op["tipo"], "producto": prod["nombre"], "unidad": "kg",
                "cantidad": prod["kg_aplicacion"] if foliar else prod["kg_area"],
                "area_ha": plan["contexto"]["area_ha"],
                "costo": round((prod["kg_aplicacion"] if foliar else prod["kg_area"]) * prod["precio_kg"], -2)}
    return {"area_ha": plan["contexto"]["area_ha"]}


def _clave_etiqueta(nombre):
    return next((clave for clave, texto in DISPLAY_LABELS.items() if texto == nombre), "")


def _nutriente(diagnostico):
    return NUTRIENT_INFO.get(_clave_etiqueta(diagnostico.deficiencia))


def _completar_analitica(diagnostico):
    """Diagnósticos anteriores a la analítica: se recalculan una vez a partir de la foto guardada."""
    if diagnostico.probabilidades or not diagnostico.foto:
        return
    try:
        with diagnostico.foto.open("rb") as archivo:
            resultado = classify_leaf(archivo, diagnostico.modelo)
    except Exception:
        return
    diagnostico.probabilidades = resultado["probabilidades"]
    diagnostico.analisis_imagen = resultado["analisis_imagen"]
    diagnostico.tiempo_inferencia_ms = resultado["tiempo_inferencia_ms"]
    diagnostico.save(update_fields=["probabilidades", "analisis_imagen", "tiempo_inferencia_ms"])


def _datos_graficas(diagnostico):
    probabilidades = diagnostico.probabilidades or {}
    clases = sorted(
        ({"clave": clave, "nombre": DISPLAY_LABELS.get(clave, clave).replace("Deficiencia de ", "").capitalize(),
          "simbolo": NUTRIENT_INFO.get(clave, {}).get("simbolo", "OK"), "prob": round(valor, 2)}
         for clave, valor in probabilidades.items()),
        key=lambda item: item["prob"], reverse=True,
    )
    historial_finca = []
    resumen_finca = None
    if diagnostico.finca_id:
        registros = DiagnosticoHoja.objects.filter(finca_id=diagnostico.finca_id, usuario=diagnostico.usuario)
        for item in registros.order_by("creado_en")[:24]:
            historial_finca.append({
                "fecha": item.creado_en.strftime("%d/%m"),
                "titulo": item.titulo,
                "deficiencia": item.deficiencia,
                "confianza": float(item.confianza),
                "sano": item.analisis_imagen.get("composicion", {}).get("sano"),
                "actual": item.pk == diagnostico.pk,
            })
        resumen_finca = {
            "total": registros.count(),
            "misma": registros.filter(deficiencia=diagnostico.deficiencia).count(),
            "confianza_media": round(float(registros.aggregate(v=Avg("confianza"))["v"] or 0), 1),
        }
    return {
        "clases": clases,
        "metricas": prediction_metrics(probabilidades),
        "imagen": diagnostico.analisis_imagen or {},
        "historial_finca": historial_finca,
        "resumen_finca": resumen_finca,
        "confianza": float(diagnostico.confianza),
        # El modelo v4 se calibró con sus propios umbrales (alta ≥ 99,9 %, media ≥ 95 %); EfficientNet usa 85 / 65 %.
        "umbrales": {"media": 95.0, "alta": 99.9} if diagnostico.es_v4 else {"media": 65.0, "alta": 85.0},
    }


@login_required
def eliminar(request, pk):
    diagnostico = get_object_or_404(DiagnosticoHoja, pk=pk, usuario=request.user)
    if request.method == "POST":
        seguridad.info("diagnostico eliminado id=%s usuario=%s", pk, request.user.pk)
        _borrar_mapas(pk)
        diagnostico.delete()
    return redirect("historial")


@login_required
def fincas(request):
    lista = (Finca.objects.filter(usuario=request.user)
             .annotate(total_diagnosticos=Count("diagnosticos", distinct=True),
                       enfermos=Count("lista_lotes", filter=Q(lista_lotes__estado=Lote.ENFERMO), distinct=True))
             .prefetch_related("lista_lotes"))
    return render(request, "diagnostico/fincas.html", {"fincas": lista})


def _guardar_finca(request, instancia=None):
    form = FincaForm(request.POST or None, request.FILES or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.usuario = request.user
        if request.POST.get("quitar_foto") and not request.FILES.get("foto"):
            obj.foto = ""
        obj.save()
        obj.sincronizar_lotes()
        _guardar_lotes(request, obj)
        if request.GET.get("next") == "subir":
            return form, redirect(f"{reverse('subir')}?finca={obj.pk}")
        if request.GET.get("next") == "bienvenida":
            return form, redirect("bienvenida")
        return form, redirect("finca_detalle", pk=obj.pk)
    return form, None


def _guardar_lotes(request, finca_obj):
    """Nombre y estado de cada lote editados desde el formulario de la finca (campos lote-<n>-*)."""
    for lote in finca_obj.lista_lotes.all():
        prefijo = f"lote-{lote.numero}-"
        cambios = []
        if prefijo + "nombre" in request.POST:
            lote.nombre = request.POST[prefijo + "nombre"].strip()[:60]
            cambios.append("nombre")
        if request.POST.get(prefijo + "estado") in dict(Lote.ESTADOS):
            lote.estado = request.POST[prefijo + "estado"]
            cambios.append("estado")
        if cambios:
            lote.save(update_fields=cambios + ["actualizado_en"])


@login_required
def finca_nueva(request):
    form, respuesta = _guardar_finca(request)
    return respuesta or render(request, "diagnostico/finca_form.html",
                               {"form": form, "finca": None, "plano_json": json.dumps(Finca(usuario=request.user).plano())})


@login_required
def finca_editar(request, pk):
    instancia = get_object_or_404(Finca, pk=pk, usuario=request.user)
    form, respuesta = _guardar_finca(request, instancia)
    return respuesta or render(request, "diagnostico/finca_form.html",
                               {"form": form, "finca": instancia, "plano_json": instancia.plano_json})


@login_required
def finca_detalle(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    registros = finca_obj.diagnosticos.filter(usuario=request.user).select_related("lote")
    distribucion = list(registros.values("deficiencia").annotate(total=Count("id")).order_by("-total"))
    evolucion = [
        {"fecha": item.creado_en.strftime("%d/%m"), "titulo": item.titulo, "confianza": float(item.confianza),
         "sano": item.analisis_imagen.get("composicion", {}).get("sano"), "deficiencia": item.deficiencia}
        for item in registros.order_by("creado_en")[:30]
    ]
    lotes = finca_obj.lista_lotes.annotate(total=Count("diagnosticos"))
    analisis = finca_obj.analisis_suelo.select_related("lote")
    aplicaciones = finca_obj.aplicaciones.select_related("lote", "diagnostico")
    return render(request, "diagnostico/finca_detalle.html", {
        "finca": finca_obj,
        "analisis_suelo": analisis,
        "suelo": agronomia.interpretar_suelo(analisis.filter(lote__isnull=True).first() or analisis.first(),
                                             finca_obj.etapa, finca_obj.densidad),
        "compras": agronomia.lista_de_compras(finca_obj),
        "aplicaciones_finca": aplicaciones[:12],
        "costo_aplicaciones": sum(a.costo or 0 for a in aplicaciones),
        "lotes": lotes,
        "resumen_lotes": {estado: sum(1 for l in lotes if l.estado == estado) for estado, _ in Lote.ESTADOS},
        "lote_elegido": request.GET.get("lote", ""),
        "diagnosticos": registros[:8],
        "total": registros.count(),
        "saludables": registros.filter(deficiencia__icontains="saludable").count(),
        "activos": registros.filter(estado=DiagnosticoHoja.EN_PROCESO).count(),
        "confianza_media": round(float(registros.aggregate(v=Avg("confianza"))["v"] or 0), 1),
        "graficas": {"distribucion": distribucion, "evolucion": evolucion},
    })


@login_required
def lote_actualizar(request, pk, numero):
    """Cambia estado y/o nombre de un lote. Responde JSON (fetch) o redirige al detalle de la finca."""
    lote = get_object_or_404(Lote, finca__pk=pk, finca__usuario=request.user, numero=numero)
    if request.method == "POST":
        campos = []
        if request.POST.get("estado") in dict(Lote.ESTADOS):
            lote.estado = request.POST["estado"]
            campos.append("estado")
        if "nombre" in request.POST:
            lote.nombre = request.POST["nombre"].strip()[:60]
            campos.append("nombre")
        if campos:
            lote.save(update_fields=campos + ["actualizado_en"])
    if request.headers.get("x-requested-with") == "fetch":
        ultimo = lote.diagnosticos.order_by("-creado_en").first()
        return JsonResponse({
            "numero": lote.numero, "nombre": lote.etiqueta, "nombre_propio": lote.nombre, "estado": lote.estado,
            "estado_nombre": lote.get_estado_display(), "total": lote.diagnosticos.count(),
            "ultimo": {"titulo": ultimo.titulo, "deficiencia": ultimo.deficiencia, "url": reverse("detalle", args=[ultimo.pk]),
                       "fecha": ultimo.creado_en.strftime("%d/%m/%Y")} if ultimo else None,
        })
    return redirect(f"{reverse('finca_detalle', args=[pk])}?lote={numero}")


@login_required
def suelo_editar(request, pk, analisis_pk=None):
    # Dueño de la finca o agrónomo asesor con permiso para registrar análisis
    finca_obj = acceso.finca_editable_suelo(request.user, pk)
    volver = (f"{reverse('finca_detalle', args=[pk])}#suelo" if finca_obj.usuario_id == request.user.pk
              else f"{reverse('agronomo_finca', args=[pk])}#suelo")
    instancia = get_object_or_404(AnalisisSuelo, pk=analisis_pk, finca=finca_obj) if analisis_pk else None
    form = AnalisisSueloForm(request.POST or None, instance=instancia, finca=finca_obj)
    if request.method == "POST":
        if request.POST.get("accion") == "eliminar" and instancia:
            instancia.delete()
            return redirect(volver)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.finca = finca_obj
            obj.save()
            return redirect(volver)
    vista_previa = agronomia.interpretar_suelo(instancia, finca_obj.etapa, finca_obj.densidad) if instancia else None
    return render(request, "diagnostico/suelo_form.html",
                  {"form": form, "finca": finca_obj, "analisis": instancia, "vista_previa": vista_previa,
                   "rangos": agronomia.RANGOS_SUELO, "volver": volver})


@login_required
def finca_eliminar(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    if request.method == "POST":
        seguridad.info("finca eliminada id=%s usuario=%s", pk, request.user.pk)
        finca_obj.delete()
    return redirect("fincas")


@login_required
def geocodificar(request):
    """Busca una dirección en varios proveedores (ver geocoding.py), con caché de un día."""
    consulta = request.GET.get("q", "").strip()[:300]
    if len(consulta) < 3:
        return JsonResponse({"resultados": []})
    if limitar("geocodificar", request.user.pk, maximo=60, ventana=60):
        return JsonResponse({"resultados": [], "error": "Demasiadas búsquedas seguidas. Espera un momento."}, status=429)
    clave = "geo2:" + hashlib.sha1(consulta.lower().encode()).hexdigest()
    datos = cache.get(clave)
    if datos is None:
        resultados, errores = geocoding.buscar(consulta)
        datos = {"resultados": resultados, "aproximado": bool(resultados) and resultados[0].get("relevancia", 1) < 1}
        if not resultados and errores:
            datos["error"] = "No se pudo consultar el servicio de mapas. Revise la conexión a internet."
        if resultados or not errores:
            cache.set(clave, datos, 60 * 60 * 24)
    return JsonResponse(datos)


@login_required
def reporte(request, pk):
    diagnostico = get_object_or_404(DiagnosticoHoja, pk=pk, usuario=request.user)
    try:
        from .reporte import generar
        contenido = generar(diagnostico)
    except ImportError:
        return HttpResponse("Instala reportlab para generar reportes PDF.", status=501)
    response = HttpResponse(contenido, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="diagnostico-{pk}.pdf"'
    return response


# ---------------------------------------------------------------------------
# Plan nutricional anual (ver nutricion.py)
# ---------------------------------------------------------------------------

@login_required
def guia_ciclo(request):
    """Guía de nutrición desde el inicio de la planta (germinador → almácigo → siembra → levante → producción → zoca)."""
    fincas_usuario = list(request.user.fincas.all())
    pedido = request.GET.get("finca")
    elegida = None
    if pedido is None and fincas_usuario:
        elegida = fincas_usuario[0]
    elif pedido and pedido.isdigit():
        elegida = next((f for f in fincas_usuario if f.pk == int(pedido)), None)
    contexto = ciclo.construir(elegida, request.GET)
    contexto.update({"fincas": fincas_usuario, "finca": elegida})
    return render(request, "diagnostico/guia_ciclo.html", contexto)


@login_required
def nutricion_inicio(request):
    fincas_usuario = list(request.user.fincas.all())
    if len(fincas_usuario) == 1:
        return redirect("plan_nutricional", pk=fincas_usuario[0].pk)
    planes = {p.finca_id: p for p in PlanNutricional.objects.filter(finca__usuario=request.user)}
    return render(request, "diagnostico/nutricion_inicio.html",
                  {"fincas": [{"finca": f, "plan": planes.get(f.pk)} for f in fincas_usuario]})


PRECIO_MIN, PRECIO_MAX = 50, 500000


def _entero(valor, minimo, maximo, defecto):
    """Entero acotado; acepta '2.800.000' o '2800000'."""
    try:
        return min(max(int(str(valor).replace(".", "").replace(" ", "").replace("$", "")), minimo), maximo)
    except (TypeError, ValueError):
        return defecto


def _configurar_plan(plan, datos):
    try:
        cargas = float(str(datos.get("cargas_ha", plan.cargas_ha)).replace(",", "."))
        plan.cargas_ha = round(min(max(cargas, 0), 60), 1)
    except ValueError:
        pass
    plan.precio_carga = _entero(datos.get("precio_carga"), 100000, 20000000, plan.precio_carga)
    plan.fracciones = 3 if datos.get("fracciones") == "3" else 2
    plan.incluir_diagnosticos = datos.get("incluir_diagnosticos") == "on"
    catalogo = nutricion.catalogo()
    elegidos = [c for c in datos.getlist("productos") if c in catalogo]
    plan.productos = [] if set(elegidos) == set(catalogo) else elegidos


@login_required
def plan_nutricional(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    plan, _ = PlanNutricional.objects.get_or_create(finca=finca_obj)
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "configurar":
            _configurar_plan(plan, request.POST)
            plan.save()
        elif accion == "precios_referencia":
            plan.precios = {}
            plan.precios_editados = None
            plan.save()
        elif accion == "nuevo_ciclo":
            plan.inicio = timezone.localdate()
            plan.save()
        return redirect(f"{reverse('plan_nutricional', args=[pk])}#{request.POST.get('volver', 'resumen')}")
    clima = nutricion.clima_historico(finca_obj.latitud, finca_obj.longitud)
    precios.intentar_en_segundo_plano()
    datos = nutricion.calcular(plan, clima)
    graficas = {
        "meses": datos["meses"], "umbral": datos["umbral"], "balance": datos["balance"],
        "costos": [{"codigo": i["codigo"], "nombre": i["nombre"], "costo": round(i["costo"])} for i in datos["compras"]],
    }
    return render(request, "diagnostico/plan_nutricional.html", {
        "precios_mensaje": request.session.pop("precios_mensaje", None), "filas_precios": _filas_precios(plan, datos),
        "finca": finca_obj, "plan": plan, "d": datos, "graficas": graficas, "hoy": timezone.localdate(),
        "productos_elegidos": set(datos["productos"]),
    })


def _filas_precios(plan, datos):
    """Una fila por insumo: precio de referencia (DANE o estimado), precio propio y el que usa el plan."""
    info = datos["precios_info"]
    filas = []
    codigos = list(datos["catalogo"]) + ["cal_agricola", "dolomita"]
    for codigo in codigos:
        base = datos["catalogo"].get(codigo) or agronomia.PRODUCTOS[codigo]
        referencia = precios.precio_referencia(codigo, base["precio_kg"])
        propio = plan.precios.get(codigo)
        filas.append({"codigo": codigo, "nombre": base["nombre"], "grado": base["grado"], "referencia": referencia,
                      "origen": info["origen"].get(codigo, "sin_fuente"), "propio": propio,
                      "efectivo": propio or referencia, "es_cal": codigo in ("cal_agricola", "dolomita"),
                      "habilitado": codigo in datos["productos"] or codigo not in datos["catalogo"]})
    return filas


@login_required
def plan_precios(request, pk):
    """«Mis precios»: el usuario fija el precio por kg de cada insumo; vacío = usar el de referencia."""
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    plan = get_object_or_404(PlanNutricional, finca=finca_obj)
    if request.method == "POST":
        accion = request.POST.get("accion", "guardar")
        validos = set(nutricion.catalogo()) | {"cal_agricola", "dolomita"}
        if accion == "restablecer_todo":
            plan.precios = {}
        elif accion.startswith("restablecer:") and accion.split(":", 1)[1] in validos:
            plan.precios = {k: v for k, v in plan.precios.items() if k != accion.split(":", 1)[1]}
        else:
            nuevos, descartados = {}, []
            for codigo in sorted(validos):
                crudo = request.POST.get(f"precio_{codigo}", "").strip()
                if not crudo:
                    continue
                valor = _entero(crudo, 0, 10 ** 12, None)
                if valor is not None and PRECIO_MIN <= valor <= PRECIO_MAX:
                    nuevos[codigo] = valor
                else:
                    descartados.append(codigo)
            plan.precios = nuevos
            if descartados:
                request.session["precios_mensaje"] = {"ok": False, "texto": (
                    f"Se ignoraron {len(descartados)} precio(s) fuera del rango permitido (${PRECIO_MIN:,} a ${PRECIO_MAX:,} por kg): "
                    "revisa los valores.".replace(",", "."))}
        plan.precios_editados = timezone.now() if plan.precios else None
        plan.save()
    return redirect(f"{reverse('plan_nutricional', args=[pk])}#precios")


@login_required
def precios_actualizar(request, pk):
    """Botón «Actualizar precios»: intenta traer los precios oficiales del DANE ahora."""
    get_object_or_404(Finca, pk=pk, usuario=request.user)
    if request.method == "POST":
        if limitar("precios", request.user.pk, maximo=3, ventana=600):
            request.session["precios_mensaje"] = {"ok": False, "texto": "Ya actualizaste hace poco. Espera unos minutos."}
            return redirect(f"{reverse('plan_nutricional', args=[pk])}#precios")
        ok, mensaje = precios.actualizar()
        request.session["precios_mensaje"] = {"ok": ok, "texto": mensaje}
    return redirect(f"{reverse('plan_nutricional', args=[pk])}#precios")


@login_required
def plan_pronostico(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    if not finca_obj.tiene_mapa:
        return JsonResponse({"error": "sin_coordenadas"})
    try:
        ventana = nutricion.ventana_aplicacion(nutricion.pronostico(finca_obj.latitud, finca_obj.longitud))
    except Exception:
        return JsonResponse({"error": "sin_conexion"})
    return JsonResponse(ventana)


@login_required
def plan_registrar(request, pk):
    """Registra en la bitácora una fracción del plan (o el encalado) para los lotes elegidos."""
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    plan = get_object_or_404(PlanNutricional, finca=finca_obj)
    if request.method != "POST":
        return redirect("plan_nutricional", pk=pk)
    n = _entero(request.POST.get("fraccion"), 0, 8, None)
    if n is None:
        return redirect("plan_nutricional", pk=pk)
    anclaje = "encalado" if n == 0 else f"fraccion-{n}"
    ciclo = plan.aplicaciones_plan.filter(fecha__gte=plan.inicio, fraccion=n)
    if request.POST.get("accion") == "deshacer":
        ciclo.delete()
        return redirect(f"{reverse('plan_nutricional', args=[pk])}#{anclaje}")
    try:
        fecha = timezone.datetime.strptime(request.POST.get("fecha", ""), "%Y-%m-%d").date()
    except ValueError:
        fecha = timezone.localdate()
    fecha = max(fecha, plan.inicio)
    datos = nutricion.calcular(plan, nutricion.clima_historico(finca_obj.latitud, finca_obj.longitud))
    hechos = set(ciclo.values_list("lote_id", flat=True))
    pedidos = {int(x) for x in request.POST.getlist("lotes") if x.isdigit()}
    catalogo = nutricion.catalogo()
    responsable = request.POST.get("responsable", "").strip()[:80]
    nuevas = []
    for r in datos["lotes"]:
        lote = r["lote"]
        if lote.pk in hechos or (pedidos and lote.pk not in pedidos):
            continue
        comunes = {"usuario": request.user, "finca": finca_obj, "lote": lote, "fecha": fecha, "plan": plan,
                   "fraccion": n, "area_ha": round(r["area"], 2), "responsable": responsable}
        if n == 0:
            if r["encalado"]:
                e = r["encalado"]
                nuevas.append(Aplicacion(tipo="enmienda", producto=e["nombre"], cantidad=round(e["kg_ha"] * r["area"], 2),
                                         costo=round(e["costo_ha"] * r["area"]), notas="Plan nutricional · encalado",
                                         **comunes))
            continue
        for codigo, kg_ha in r["reparto"].get(n, {}).items():
            kg = kg_ha * r["area"]
            if kg > 0:
                nuevas.append(Aplicacion(tipo="edafica", producto=catalogo[codigo]["nombre"], cantidad=round(kg, 2),
                                         costo=round(kg * datos["precios"][codigo]),
                                         notas=f"Plan nutricional · fracción {n}/{len(datos['fracciones'])}", **comunes))
    Aplicacion.objects.bulk_create(nuevas)
    return redirect(f"{reverse('plan_nutricional', args=[pk])}#{anclaje}")


@login_required
def plan_pdf(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    plan, _ = PlanNutricional.objects.get_or_create(finca=finca_obj)
    datos = nutricion.calcular(plan, nutricion.clima_historico(finca_obj.latitud, finca_obj.longitud))
    try:
        from .reporte import generar_plan
        contenido = generar_plan(datos)
    except ImportError:
        return HttpResponse("Instala reportlab para generar reportes PDF.", status=501)
    response = HttpResponse(contenido, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="plan-nutricional-{finca_obj.pk}.pdf"'
    return response


@login_required
def modelo_ia(request):
    """Modelo de IA: algoritmo, flujo del diagnóstico, dataset, entrenamiento, métricas e integración con la base de datos.

    Las métricas salen de diagnostico/data/evidencia_modelo.json, que genera `python manage.py generar_evidencia_ia` a
    partir de los archivos reales del entrenamiento (C:/cafe_ai/v4)."""
    evidencia = _evidencia()
    base = settings.DATABASES["default"]
    ruta_bd = Path(str(base["NAME"]))
    usuario = request.user
    registros = [
        ("Fincas", Finca.objects.filter(usuario=usuario).count()),
        ("Lotes", Lote.objects.filter(finca__usuario=usuario).count()),
        ("Diagnósticos de hojas", DiagnosticoHoja.objects.filter(usuario=usuario).count()),
        ("Fotos de seguimiento", SeguimientoFoto.objects.filter(diagnostico__usuario=usuario).count()),
        ("Análisis de suelo", AnalisisSuelo.objects.filter(finca__usuario=usuario).count()),
        ("Aplicaciones registradas", Aplicacion.objects.filter(usuario=usuario).count()),
        ("Planes nutricionales", PlanNutricional.objects.filter(finca__usuario=usuario).count()),
    ]
    ultimo = DiagnosticoHoja.objects.filter(usuario=usuario).order_by("-creado_en").first()
    return render(request, "diagnostico/modelo_ia.html", {
        "e": evidencia, "registros": registros, "ultimo": ultimo, "v4": inference.v4_disponible(),
        "bd": {"motor": base["ENGINE"].rsplit(".", 1)[-1], "archivo": ruta_bd.name,
               "tamano_kb": round(ruta_bd.stat().st_size / 1024) if ruta_bd.exists() else None},
        "modelos": {k: trazabilidad.describir(k) for k in ("v4_hoja", "aislada")},
    })


# ---------------------------------------------------------------- mapa de calor (Grad-CAM)
def _carpeta_mapas():
    carpeta = Path(settings.MEDIA_ROOT) / "mapas"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def _borrar_mapas(pk):
    for archivo in _carpeta_mapas().glob(f"{int(pk)}-*.jpg"):
        try:
            archivo.unlink(missing_ok=True)
        except OSError:  # Windows: abierto por otra respuesta; se reemplaza en la próxima generación
            pass


@login_required
def mapa_calor(request, pk):
    """JPEG de la hoja con el mapa Grad-CAM de la clase diagnosticada; se genera la primera vez y se guarda."""
    from django.http import FileResponse
    from . import explicacion
    diagnostico = acceso.diagnostico_visible_o_404(request.user, pk)
    if not diagnostico.foto:
        raise Http404
    huella = hashlib.sha256(f"{diagnostico.foto.name}|{diagnostico.modelo}|{diagnostico.deficiencia}".encode()).hexdigest()[:12]
    mapa = _carpeta_mapas() / f"{diagnostico.pk}-{huella}.jpg"
    base = _carpeta_mapas() / f"{diagnostico.pk}-{huella}-base.jpg"
    if not (mapa.exists() and base.exists()):
        if limitar("mapa_calor", request.user.pk, maximo=30, ventana=60):
            return HttpResponse(status=429)
        try:
            datos_base, datos_mapa = explicacion.generar(diagnostico)
        except Exception:
            logging.getLogger("django.request").exception("No se pudo generar el mapa de calor del diagnóstico %s", pk)
            raise Http404
        _borrar_mapas(diagnostico.pk)
        base.write_bytes(datos_base)
        mapa.write_bytes(datos_mapa)
    # ?capa=base: el mismo encuadre sin el mapa (en IA v4 es el recorte de la hoja), para mezclarlos en la página
    respuesta = FileResponse(open(base if request.GET.get("capa") == "base" else mapa, "rb"), content_type="image/jpeg")
    respuesta["Cache-Control"] = "private, max-age=3600"
    respuesta["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return respuesta


# ---------------------------------------------------------------- evidencia del modelo en PDF
def _evidencia():
    archivo = settings.BASE_DIR / "diagnostico" / "data" / "evidencia_modelo.json"
    if not archivo.exists():
        return None
    evidencia = json.loads(archivo.read_text(encoding="utf-8"))
    evidencia["aciertos_prueba"] = sum(1 for p in evidencia.get("prueba_imagenes_nuevas", []) if p["acierto"])
    return evidencia


@login_required
def modelo_ia_pdf(request):
    from . import reporte_modelo
    evidencia = _evidencia()
    if not evidencia:
        raise Http404
    pdf = reporte_modelo.generar(evidencia, inference.v4_disponible())
    respuesta = HttpResponse(pdf, content_type="application/pdf")
    respuesta["Content-Disposition"] = 'attachment; filename="evidencia_modelo_ia.pdf"'
    return respuesta


# ---------------------------------------------------------------- modo demostración (acceso discreto desde «Modelo de IA»)
DEMO_DIR = settings.BASE_DIR / "diagnostico" / "data" / "demo"


def _demo_fotos():
    archivo = DEMO_DIR / "demo.json"
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else []


def _analizar_demo(usuario, item):
    """Analiza una foto de la partición bloqueada con el mismo flujo de una subida y la guarda marcada como demostración."""
    from django.core.files import File
    modelo = resolver_modelo(DiagnosticoHoja.MODELO_V4_HOJA)
    with open(DEMO_DIR / item["archivo"], "rb") as f:
        archivo = File(f, name=item["archivo"])
        resultado = classify_leaf(archivo, modelo)
        diagnostico = DiagnosticoHoja(usuario=usuario, titulo=f"Demostración · {item['original']}", modelo=modelo,
                                      demostracion=True)
        for campo, valor in resultado.items():
            setattr(diagnostico, campo, valor)
        diagnostico.trazabilidad = trazabilidad.registrar(archivo, modelo, resultado)
        diagnostico.trazabilidad["demo"] = {"archivo": item["archivo"], "original": item["original"],
                                            "clase_real": item["clase_real"], "fold": item["fold"]}
        diagnostico.cronograma = agronomia.plan(diagnostico)["calendario"]
        archivo.seek(0)
        diagnostico.foto.save(item["archivo"], archivo, save=False)
    diagnostico.save()
    return diagnostico


@login_required
def modelo_demo(request):
    fotos = _demo_fotos()
    por_archivo = {i["archivo"]: i for i in fotos}
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "borrar":
            for d in DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=True):
                _borrar_mapas(d.pk)
                d.delete()
            return redirect("modelo_demo")
        if limitar("demo", request.user.pk, maximo=40, ventana=600):
            return redirect("modelo_demo")
        try:
            if accion == "todas":
                for item in fotos:
                    _analizar_demo(request.user, item)
                return redirect(f"{reverse('modelo_demo')}#resultados")
            item = por_archivo.get(request.POST.get("archivo"))
            if item:
                return redirect("detalle", pk=_analizar_demo(request.user, item).pk)
        except SinHojaError as error:
            request.session["demo_mensaje"] = str(error)
        return redirect("modelo_demo")
    ultimos = {}
    for d in DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=True).order_by("creado_en"):
        archivo = (d.trazabilidad or {}).get("demo", {}).get("archivo")
        if archivo:
            ultimos[archivo] = d
    filas = []
    for item in fotos:
        d = ultimos.get(item["archivo"])
        filas.append({**item, "real": DISPLAY_LABELS.get(item["clase_real"]), "diagnostico": d,
                      "acierto": bool(d) and agronomia.clave_de(d.deficiencia) == item["clase_real"]})
    analizadas = [f for f in filas if f["diagnostico"]]
    return render(request, "diagnostico/modelo_demo.html", {
        "filas": filas, "analizadas": len(analizadas), "aciertos": sum(1 for f in analizadas if f["acierto"]),
        "v4": inference.v4_disponible(), "mensaje": request.session.pop("demo_mensaje", None),
        "total_demos": DiagnosticoHoja.objects.filter(usuario=request.user, demostracion=True).count(),
    })


@login_required
def modelo_demo_foto(request, archivo):
    from django.http import FileResponse
    if archivo not in {i["archivo"] for i in _demo_fotos()}:
        raise Http404
    respuesta = FileResponse(open(DEMO_DIR / archivo, "rb"), content_type="image/jpeg")
    respuesta["Cache-Control"] = "private, max-age=86400"
    return respuesta


# ---------------------------------------------------------------- bitácora de costos de la finca
@login_required
def finca_costos(request, pk):
    finca_obj = get_object_or_404(Finca, pk=pk, usuario=request.user)
    plan = PlanNutricional.objects.filter(finca=finca_obj).first()
    if request.method == "POST":
        aplicacion = get_object_or_404(Aplicacion, pk=request.POST.get("aplicacion"), usuario=request.user, finca=finca_obj)
        valor = "".join(ch for ch in request.POST.get("costo_real", "") if ch.isdigit())[:10]
        aplicacion.costo_real = int(valor) if valor else None
        aplicacion.save(update_fields=["costo_real"])
        if request.headers.get("x-requested-with") == "fetch":
            return JsonResponse({"ok": True, "costo_real": aplicacion.costo_real})
        return redirect(f"{reverse('finca_costos', args=[pk])}#aplicaciones")
    aplicaciones = Aplicacion.objects.filter(usuario=request.user, finca=finca_obj).select_related("lote", "diagnostico")
    contexto = {"finca": finca_obj, "plan": plan, "aplicaciones": aplicaciones, "costos": None}
    if plan:
        datos = nutricion.calcular(plan, nutricion.clima_historico(finca_obj.latitud, finca_obj.longitud))
        contexto["costos"] = _comparar_costos(plan, datos, aplicaciones.filter(fecha__gte=plan.inicio))
        contexto["aplicaciones"] = aplicaciones.filter(fecha__gte=plan.inicio)
        contexto["anteriores"] = aplicaciones.filter(fecha__lt=plan.inicio).count()
    return render(request, "diagnostico/finca_costos.html", contexto)


def _pagado(aplicacion):
    """Costo real si se registró; si no, el estimado guardado al registrar la aplicación."""
    return aplicacion.costo_real if aplicacion.costo_real is not None else (aplicacion.costo or 0)


def _comparar_costos(plan, datos, aplicaciones):
    """Costo estimado por el plan frente al registrado y al pagado, por fracción y acumulado por mes."""
    filas = []
    eventos = ([(0, "Encalado", datos["encalado"]["fecha"], datos["encalado"]["costo"])] if datos["encalado"] else []) + \
              [(fr["n"], f"Fracción {fr['n']}", fr["fecha"], fr["costo"]) for fr in datos["fracciones"]]
    for n, nombre, fecha, estimado in sorted(eventos, key=lambda e: e[2]):
        propias = [a for a in aplicaciones if a.plan_id == plan.pk and a.fraccion == n]
        filas.append({"n": n, "nombre": nombre, "fecha": fecha, "estimado": round(estimado),
                      "registrado": sum(a.costo or 0 for a in propias) if propias else None,
                      "pagado": sum(_pagado(a) for a in propias) if propias else None,
                      "con_real": sum(1 for a in propias if a.costo_real is not None), "aplicaciones": len(propias)})
    otras = [a for a in aplicaciones if a.plan_id != plan.pk or a.fraccion is None]
    estimado_total = sum(f["estimado"] for f in filas)
    pagado_total = sum(_pagado(a) for a in aplicaciones)
    ejecutado = [f for f in filas if f["pagado"] is not None]
    estimado_ejecutado = sum(f["estimado"] for f in ejecutado)
    # Acumulado por mes del ciclo (12 meses desde el inicio del plan)
    inicio = plan.inicio.replace(day=1)
    meses = [(inicio.year + (inicio.month - 1 + k) // 12, (inicio.month - 1 + k) % 12 + 1) for k in range(12)]
    plan_mes = {m: 0 for m in meses}
    real_mes = {m: 0 for m in meses}
    for f in filas:
        clave = (f["fecha"].year, f["fecha"].month)
        if clave in plan_mes:
            plan_mes[clave] += f["estimado"]
    for a in aplicaciones:
        clave = (a.fecha.year, a.fecha.month)
        if clave in real_mes:
            real_mes[clave] += _pagado(a)
    hoy = timezone.localdate()
    acum_plan, acum_real, sp, sr = [], [], 0, 0
    for m in meses:
        sp += plan_mes[m]
        sr += real_mes[m]
        acum_plan.append(round(sp))
        acum_real.append(round(sr) if m <= (hoy.year, hoy.month) else None)
    area = float(plan.finca.area_ha) or 1
    return {
        "filas": filas, "otras": otras, "otras_total": sum(_pagado(a) for a in otras),
        "estimado_total": estimado_total, "pagado_total": pagado_total,
        "estimado_ejecutado": estimado_ejecutado, "pagado_plan": sum(f["pagado"] for f in ejecutado),
        "diferencia": sum(f["pagado"] for f in ejecutado) - estimado_ejecutado if ejecutado else None,
        "sin_real": sum(1 for a in aplicaciones if a.costo_real is None),
        "pagado_ha": pagado_total / area, "estimado_ha": estimado_total / area,
        "avance": round(len(ejecutado) * 100 / len(filas)) if filas else 0,
        "serie": {"etiquetas": [f"{MESES_CORTOS[m - 1]} {str(a)[2:]}" for a, m in meses], "plan": acum_plan, "real": acum_real},
    }

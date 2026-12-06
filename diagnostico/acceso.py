"""Quién puede ver qué: el productor es dueño de sus fincas; el agrónomo ve las fincas que le asesora.

El agrónomo tiene acceso de lectura a la finca (diagnósticos, suelo, plan, costos) y puede escribir solo lo que le
corresponde: recomendaciones, visitas, validación de diagnósticos y, si el productor lo autorizó, análisis de suelo.
"""
import secrets
from datetime import timedelta

from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Asesoria, DiagnosticoHoja, Finca, InvitacionAsesoria, Perfil

ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin 0/O, 1/I/L: se dicta por teléfono sin confusiones
DIAS_INVITACION = 7


def perfil(usuario):
    """Perfil del usuario (se crea con rol de productor la primera vez)."""
    if not usuario.is_authenticated:
        return None
    try:
        return usuario.perfil
    except Perfil.DoesNotExist:
        return Perfil.objects.create(usuario=usuario)


def es_agronomo(usuario):
    p = perfil(usuario)
    return bool(p and p.es_agronomo)


def fincas_asesoradas(usuario):
    return Finca.objects.filter(asesorias__agronomo=usuario, asesorias__activa=True)


def fincas_visibles(usuario):
    return Finca.objects.filter(Q(usuario=usuario) | Q(asesorias__agronomo=usuario, asesorias__activa=True)).distinct()


def asesoria(usuario, finca):
    return Asesoria.objects.filter(agronomo=usuario, finca=finca, activa=True).first()


def finca_asesorada_o_404(usuario, pk):
    """Finca que el usuario asesora (el agrónomo no puede usar estas vistas para fincas ajenas)."""
    finca = get_object_or_404(Finca, pk=pk)
    if not asesoria(usuario, finca):
        raise Http404
    return finca


def finca_editable_suelo(usuario, pk):
    """Finca propia, o asesorada con permiso para registrar análisis de suelo."""
    finca = get_object_or_404(Finca, pk=pk)
    if finca.usuario_id == usuario.pk:
        return finca
    a = asesoria(usuario, finca)
    if a and a.puede_registrar_suelo:
        return finca
    raise Http404


def diagnostico_visible_o_404(usuario, pk):
    d = get_object_or_404(DiagnosticoHoja.objects.select_related("finca", "lote", "usuario"), pk=pk)
    if d.usuario_id == usuario.pk or (d.finca_id and asesoria(usuario, d.finca)):
        return d
    raise Http404


def puede_ver_foto(usuario, finca_id):
    return bool(finca_id) and Asesoria.objects.filter(agronomo=usuario, finca_id=finca_id, activa=True).exists()


def nuevo_codigo():
    while True:
        codigo = "".join(secrets.choice(ALFABETO) for _ in range(4)) + "-" + "".join(secrets.choice(ALFABETO) for _ in range(4))
        if not InvitacionAsesoria.objects.filter(codigo=codigo).exists():
            return codigo


def crear_invitacion(productor, fincas, puede_registrar_suelo=True):
    inv = InvitacionAsesoria.objects.create(productor=productor, codigo=nuevo_codigo(), puede_registrar_suelo=puede_registrar_suelo,
                                            expira=timezone.now() + timedelta(days=DIAS_INVITACION))
    inv.fincas.set(fincas)
    return inv


def usar_invitacion(agronomo, codigo):
    """Devuelve (fincas vinculadas, mensaje de error)."""
    codigo = (codigo or "").strip().upper().replace(" ", "")
    if len(codigo) == 8:
        codigo = codigo[:4] + "-" + codigo[4:]
    inv = InvitacionAsesoria.objects.filter(codigo=codigo).first()
    if not inv or not inv.vigente:
        return [], "El código no existe, ya se usó o venció. Pida al productor un código nuevo."
    if inv.productor_id == agronomo.pk:
        return [], "Ese código es de una finca propia: debe usarlo el agrónomo que va a asesorarla."
    vinculadas = []
    for finca in inv.fincas.all():
        a, creada = Asesoria.objects.get_or_create(finca=finca, agronomo=agronomo,
                                                   defaults={"puede_registrar_suelo": inv.puede_registrar_suelo})
        if not creada:
            a.activa, a.revocada_en, a.puede_registrar_suelo = True, None, inv.puede_registrar_suelo
            a.save(update_fields=["activa", "revocada_en", "puede_registrar_suelo"])
        vinculadas.append(finca)
    inv.usada_por, inv.usada_en = agronomo, timezone.now()
    inv.save(update_fields=["usada_por", "usada_en"])
    return vinculadas, None

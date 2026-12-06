"""Pruebas del modo agrónomo, el asistente de primer uso y «¿Qué hago hoy?»."""
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import acceso, agronomo, tareas
from .inference import DISPLAY_LABELS
from .models import AnalisisSuelo, Asesoria, DiagnosticoHoja, Finca, InvitacionAsesoria, Perfil, Recomendacion, VisitaTecnica
from .tests_mejoras import jpeg

CLAVE = "clave-segura-12345"
MEDIA = tempfile.mkdtemp(prefix="media-agronomo-")


def usuario(nombre, rol=Perfil.PRODUCTOR):
    u = User.objects.create_user(nombre, password=CLAVE)
    Perfil.objects.create(usuario=u, rol=rol, nombre=nombre.capitalize(), matricula="25-1234" if rol == Perfil.AGRONOMO else "")
    return u


def diagnostico(u, finca=None, lote=None, clave="potassium-K", **extra):
    return DiagnosticoHoja.objects.create(usuario=u, finca=finca, lote=lote, titulo="Hoja", deficiencia=DISPLAY_LABELS[clave], plan_accion="-",
                                          confianza=88, modelo="aislada",
                                          foto=SimpleUploadedFile("h.jpg", jpeg(), content_type="image/jpeg"), **extra)


@override_settings(MEDIA_ROOT=MEDIA)
class BaseAgronomo(TestCase):
    def setUp(self):
        self.productor = usuario("productor")
        self.agro = usuario("ingeniera", Perfil.AGRONOMO)
        self.finca = Finca.objects.create(usuario=self.productor, nombre="La Esperanza", area_ha=3, lotes=3)
        self.finca.sincronizar_lotes()
        self.lote = self.finca.lista_lotes.first()

    def vincular(self, suelo=True):
        inv = acceso.crear_invitacion(self.productor, [self.finca], suelo)
        fincas, error = acceso.usar_invitacion(self.agro, inv.codigo)
        self.assertIsNone(error)
        return inv


class RegistroYRolTest(TestCase):
    def test_registro_de_agronomo_y_de_productor(self):
        r = self.client.post(reverse("registro"), {"username": "ana", "password1": CLAVE, "password2": CLAVE, "rol": "agronomo", "nombre": "Ana Ruiz"})
        self.assertRedirects(r, reverse("agronomo_cartera"), fetch_redirect_response=False)
        self.assertTrue(User.objects.get(username="ana").perfil.es_agronomo)
        self.client.logout()
        r = self.client.post(reverse("registro"), {"username": "luis", "password1": CLAVE, "password2": CLAVE, "rol": "productor"})
        self.assertRedirects(r, reverse("bienvenida"), fetch_redirect_response=False)

    def test_el_productor_no_entra_al_modo_agronomo(self):
        self.client.force_login(usuario("solo"))
        self.assertEqual(self.client.get(reverse("agronomo_cartera")).status_code, 404)


class InvitacionTest(BaseAgronomo):
    def test_codigo_vincula_una_sola_vez(self):
        self.client.force_login(self.productor)
        self.client.post(reverse("mi_asesoria"), {"accion": "invitar", "fincas": [self.finca.pk], "suelo": "1"})
        codigo = InvitacionAsesoria.objects.get().codigo
        self.client.force_login(self.agro)
        self.client.post(reverse("agronomo_cartera"), {"codigo": codigo.lower().replace("-", "")})
        self.assertTrue(Asesoria.objects.filter(finca=self.finca, agronomo=self.agro, activa=True).exists())
        otro = usuario("otro", Perfil.AGRONOMO)
        self.assertEqual(acceso.usar_invitacion(otro, codigo)[0], [])

    def test_codigo_vencido_o_propio(self):
        inv = acceso.crear_invitacion(self.productor, [self.finca])
        self.assertTrue(acceso.usar_invitacion(self.productor, inv.codigo)[1])
        InvitacionAsesoria.objects.filter(pk=inv.pk).update(expira=timezone.now() - timedelta(minutes=1))
        self.assertTrue(acceso.usar_invitacion(self.agro, inv.codigo)[1])

    def test_revocar_quita_el_acceso(self):
        self.vincular()
        a = Asesoria.objects.get()
        self.client.force_login(self.productor)
        self.client.post(reverse("mi_asesoria"), {"accion": "revocar", "asesoria": a.pk})
        self.client.force_login(self.agro)
        self.assertEqual(self.client.get(reverse("agronomo_finca", args=[self.finca.pk])).status_code, 404)


class PermisosTest(BaseAgronomo):
    def test_sin_asesoria_no_ve_nada(self):
        d = diagnostico(self.productor, self.finca, self.lote)
        self.client.force_login(self.agro)
        self.assertEqual(self.client.get(reverse("agronomo_finca", args=[self.finca.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("agronomo_diagnostico", args=[d.pk])).status_code, 404)
        self.assertEqual(self.client.get(d.foto.url).status_code, 404)
        self.assertEqual(self.client.get(reverse("suelo_nuevo", args=[self.finca.pk])).status_code, 404)

    def test_con_asesoria_lee_pero_no_edita_la_finca(self):
        d = diagnostico(self.productor, self.finca, self.lote)
        self.vincular()
        self.client.force_login(self.agro)
        self.assertEqual(self.client.get(reverse("agronomo_finca", args=[self.finca.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("agronomo_diagnostico", args=[d.pk])).status_code, 200)
        self.assertEqual(self.client.get(d.foto.url).status_code, 200)
        # Las vistas del productor siguen siendo solo del dueño
        self.assertEqual(self.client.get(reverse("finca_detalle", args=[self.finca.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("detalle", args=[d.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("finca_editar", args=[self.finca.pk])).status_code, 404)

    def test_analisis_de_suelo_solo_con_permiso(self):
        self.vincular(suelo=False)
        self.client.force_login(self.agro)
        self.assertEqual(self.client.get(reverse("suelo_nuevo", args=[self.finca.pk])).status_code, 404)
        Asesoria.objects.update(puede_registrar_suelo=True)
        r = self.client.post(reverse("suelo_nuevo", args=[self.finca.pk]), {"fecha": "2026-09-01", "ph": "4.6", "potasio": "0.1"})
        self.assertRedirects(r, reverse("agronomo_finca", args=[self.finca.pk]) + "#suelo", fetch_redirect_response=False)
        self.assertEqual(self.finca.analisis_suelo.count(), 1)


class SeguimientoTecnicoTest(BaseAgronomo):
    def test_concordancia_hoja_suelo_y_semaforo(self):
        AnalisisSuelo.objects.create(finca=self.finca, fecha=timezone.localdate(), ph=4.4, potasio=0.1, aluminio=1.8, calcio=1.0, magnesio=0.3)
        diagnostico(self.productor, self.finca, self.lote, "potassium-K")
        diagnostico(self.productor, self.finca, self.lote, "potassium-K")
        diagnostico(self.productor, self.finca, self.lote, "iron-Fe")
        c = {x["clave"]: x for x in agronomo.concordancia(self.finca)}
        self.assertEqual(c["potassium-K"]["estado"], "concuerda")
        self.assertEqual(c["potassium-K"]["veces"], 2)
        self.assertEqual(c["iron-Fe"]["estado"], "sin_dato")
        self.assertEqual(agronomo.estado_suelo(self.finca)["semaforo"]["color"], "rojo")

    def test_series_de_tendencia(self):
        AnalisisSuelo.objects.create(finca=self.finca, fecha=timezone.localdate() - timedelta(days=400), ph=4.5)
        AnalisisSuelo.objects.create(finca=self.finca, fecha=timezone.localdate(), ph=5.1)
        ph = next(s for s in agronomo.series_suelo(self.finca) if s["campo"] == "ph")
        self.assertEqual(len(ph["puntos"]), 2)
        self.assertEqual(ph["tendencia"]["sentido"], "sube")
        self.assertEqual((ph["bajo"], ph["alto"]), (5.0, 5.5))

    def test_ficha_recomendacion_visita_validacion_e_informe(self):
        AnalisisSuelo.objects.create(finca=self.finca, fecha=timezone.localdate(), ph=4.7, potasio=0.15)
        d = diagnostico(self.productor, self.finca, self.lote)
        self.vincular()
        self.client.force_login(self.agro)
        url = reverse("agronomo_finca", args=[self.finca.pk])
        r = self.client.get(url)
        self.assertContains(r, "series-suelo")
        self.assertContains(r, "semaforo-")
        self.client.post(url, {"accion": "recomendacion", "rec-titulo": "Encalar el lote 1", "rec-tipo": "suelo", "rec-prioridad": "alta",
                               "rec-lote": self.lote.pk, "rec-fecha_limite": (timezone.localdate() - timedelta(days=1)).isoformat()})
        self.client.post(url, {"accion": "visita", "vis-fecha": timezone.localdate().isoformat(), "vis-objetivo": "Seguimiento",
                               "vis-lotes": [self.lote.pk], "vis-observaciones": "Clorosis en hojas bajeras."})
        self.assertEqual(Recomendacion.objects.get().autor, self.agro)
        self.assertEqual(VisitaTecnica.objects.get().lotes.count(), 1)
        self.client.post(reverse("agronomo_diagnostico", args=[d.pk]), {"estado": "corregido", "clase": "magnesium-Mg", "nota": "Clorosis intervenal"})
        d.refresh_from_db()
        self.assertEqual(d.validacion["clase_nombre"], DISPLAY_LABELS["magnesium-Mg"])
        pdf = self.client.get(reverse("agronomo_informe", args=[self.finca.pk]))
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        cartera = self.client.get(reverse("agronomo_cartera"))
        self.assertEqual(cartera.context["kpis"]["vencidas"], 1)
        # El productor ve la validación y la recomendación vencida como lo más urgente de hoy
        self.client.force_login(self.productor)
        self.assertContains(self.client.get(reverse("detalle", args=[d.pk])), "Corregido")
        hoy = self.client.get(reverse("hoy"))
        self.assertEqual(hoy.context["principal"]["titulo"], "Encalar el lote 1")
        rec = Recomendacion.objects.get()
        self.client.post(reverse("recomendacion", args=[rec.pk]), {"estado": "hecha", "respuesta": "Aplicada el sábado", "volver": reverse("hoy")})
        rec.refresh_from_db()
        self.assertEqual((rec.estado, rec.respuesta), ("hecha", "Aplicada el sábado"))
        self.client.force_login(usuario("intruso"))
        self.assertEqual(self.client.get(reverse("recomendacion", args=[rec.pk])).status_code, 404)


class HoyYAsistenteTest(BaseAgronomo):
    def test_usuario_nuevo_ve_los_primeros_pasos(self):
        nuevo = usuario("nuevo")
        claves = [t["clave"] for t in tareas.tareas(nuevo)]
        self.assertEqual(claves[:2], ["primer-finca", "primer-foto"])
        self.client.force_login(nuevo)
        r = self.client.get(reverse("bienvenida"))
        self.assertEqual(r.context["actual"], 1)
        self.assertContains(self.client.get(reverse("panel")), "PRIMEROS PASOS")
        self.client.post(reverse("bienvenida"))
        self.assertEqual(Perfil.objects.get(usuario=nuevo).asistente, "omitido")
        self.assertNotContains(self.client.get(reverse("panel")), "PRIMEROS PASOS")

    def test_revision_vencida_antes_que_el_analisis_de_suelo(self):
        diagnostico(self.productor, self.finca, self.lote, proxima_revision=timezone.localdate() - timedelta(days=2))
        lista = tareas.tareas(self.productor)
        self.assertTrue(lista[0]["clave"].startswith("rev-"))
        self.assertTrue(any(t["clave"].startswith("suelo-") for t in lista))
        self.client.force_login(self.productor)
        r = self.client.get(reverse("hoy"))
        self.assertContains(r, "LO MÁS URGENTE")
        self.assertContains(self.client.get(reverse("panel")), 'class="panel-hoy')

    def test_asistente_se_completa_con_finca_y_foto(self):
        diagnostico(self.productor, self.finca, self.lote)
        self.client.force_login(self.productor)
        self.assertEqual(self.client.get(reverse("bienvenida")).context["actual"], 3)
        self.client.get(reverse("hoy"))
        self.assertEqual(Perfil.objects.get(usuario=self.productor).asistente, "completo")

    def test_agronomo_sin_fincas_propias_va_a_su_cartera(self):
        self.client.force_login(self.agro)
        self.assertRedirects(self.client.get(reverse("panel")), reverse("agronomo_cartera"))


class ExportarValidacionesTest(BaseAgronomo):
    def test_exporta_solo_lo_validado_y_sin_datos_personales(self):
        import csv
        import os
        from django.core.management import call_command
        self.finca.variedad, self.finca.altitud = "Castillo", 1650
        self.finca.save()
        validado = diagnostico(self.productor, self.finca, self.lote, validacion={"estado": "corregido", "clase": "magnesium-Mg", "nota": "Clorosis intervenal", "matricula": "25-1234"})
        diagnostico(self.productor, self.finca, self.lote)  # sin validar: no se exporta
        diagnostico(self.productor, self.finca, self.lote, validacion={"estado": "confirmado", "clase": "potassium-K"}, demostracion=True)  # demostración: no se exporta
        ruta = os.path.join(MEDIA, "validaciones.csv")
        call_command("exportar_validaciones", salida=ruta, stdout=open(os.devnull, "w"))
        with open(ruta, encoding="utf-8-sig") as f:
            filas = list(csv.DictReader(f))
        self.assertEqual(len(filas), 1)
        fila = filas[0]
        self.assertEqual((fila["clase_ia"], fila["clase_validada"], fila["variedad"], fila["altitud_m"]), ("potassium-K", "magnesium-Mg", "Castillo", "1650"))
        texto = open(ruta, encoding="utf-8-sig").read()
        for privado in ("La Esperanza", "productor", validado.foto.name):
            self.assertNotIn(privado, texto)

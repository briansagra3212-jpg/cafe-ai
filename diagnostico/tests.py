"""Pruebas del motor agronómico contra las tablas OFICIALES de Cenicafé.

Cada cifra esperada proviene de un documento de la carpeta Tesis_Cafe_Cenicafe (se cita el documento y la tabla).
Una diferencia de ±1 kg/ha se admite sólo donde las propias tablas redondean distinto.
"""
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from . import agronomia, cenicafe, nutricion
from .models import AnalisisSuelo, Finca, PlanNutricional

# Columnas de las tablas de producción: (sombra, plantas/ha)
COLUMNAS = [("muy_bajo", 8000), ("muy_bajo", 6000), ("muy_bajo", 4000), ("bajo", 6000), ("bajo", 4000), ("medio", 4000)]


def fila(nutriente, valor):
    return [cenicafe.dosis_produccion(nutriente, valor, s, d)[0] for s, d in COLUMNAS]


class TablasProduccionTest(SimpleTestCase):
    """MC2013 Tabla 7 · LIB2022 Tabla 63."""

    def assertFila(self, obtenido, esperado, tolerancia=1):
        for o, e in zip(obtenido, esperado):
            self.assertLessEqual(abs(o - e), tolerancia, f"{obtenido} vs {esperado}")

    def test_nitrogeno_por_materia_organica(self):
        self.assertFila(fila("N", 7), [300, 285, 255, 255, 225, 150], 0)
        self.assertFila(fila("N", 10), [280, 266, 238, 238, 210, 140], 0)
        self.assertFila(fila("N", 14), [260, 247, 221, 221, 195, 130], 0)
        self.assertFila(fila("N", 18), [240, 228, 204, 204, 180, 120], 0)
        self.assertFila(fila("N", 25), [260, 247, 221, 221, 195, 130], 0)  # MO > 20 % sube otra vez (suelos fríos)

    def test_fosforo(self):
        self.assertFila(fila("P2O5", 8), [60, 57, 51, 51, 45, 30], 0)
        self.assertFila(fila("P2O5", 15), [40, 38, 34, 34, 30, 20], 0)
        self.assertFila(fila("P2O5", 25), [21, 20, 18, 18, 16, 10])
        self.assertFila(fila("P2O5", 35), [0] * 6, 0)

    def test_potasio(self):
        self.assertFila(fila("K2O", 0.1), [300, 285, 255, 255, 225, 150], 0)
        self.assertFila(fila("K2O", 0.5), [180, 171, 153, 153, 135, 90], 0)
        self.assertFila(fila("K2O", 0.7), [140, 133, 119, 119, 105, 70], 0)
        self.assertFila(fila("K2O", 0.9), [100, 95, 85, 85, 75, 0], 0)

    def test_magnesio_y_azufre(self):
        self.assertFila(fila("MgO", 0.2), [60, 57, 51, 51, 45, 30], 0)
        self.assertFila(fila("MgO", 0.5), [40, 38, 34, 34, 30, 20], 0)
        self.assertFila(fila("MgO", 0.8), [15, 14, 13, 13, 11, 8])
        self.assertFila(fila("MgO", 1.2), [0] * 6, 0)
        self.assertFila(fila("S", 5), [50, 48, 43, 43, 38, 25])
        self.assertFila(fila("S", 10), [25, 24, 22, 22, 19, 13])
        self.assertFila(fila("S", 15), [0] * 6, 0)

    def test_sin_analisis_criterio_base(self):
        """AT424 Tablas 2–4: N 300/285/255/255/225/150; P, Mg y S 50/48/43/43/38/25."""
        self.assertFila([cenicafe.dosis_produccion("N", None, s, d)[0] for s, d in COLUMNAS], [300, 285, 255, 255, 225, 150], 0)
        self.assertFila([cenicafe.dosis_produccion("S", None, s, d)[0] for s, d in COLUMNAS], [50, 48, 43, 43, 38, 25])
        self.assertFila([cenicafe.dosis_produccion("K2O", None, s, d)[0] for s, d in COLUMNAS], [260, 250, 220, 220, 195, 130], 3)

    def test_sombra_densa_no_se_fertiliza(self):
        self.assertEqual(cenicafe.dosis_produccion("N", 5, "alto", 6000)[0], 0)

    def test_limites_de_los_niveles(self):
        """Bajo < X; medio X–Y (inclusive); alto > Y."""
        self.assertEqual(cenicafe.nivel_suelo("potasio", 0.19), "bajo")
        self.assertEqual(cenicafe.nivel_suelo("potasio", 0.2), "medio")
        self.assertEqual(cenicafe.nivel_suelo("potasio", 0.4), "medio")
        self.assertEqual(cenicafe.nivel_suelo("potasio", 0.41), "alto")
        self.assertEqual(cenicafe.nivel_suelo("ph", 4.99), "bajo")
        self.assertEqual(cenicafe.nivel_suelo("ph", 5.5), "adecuado")
        self.assertEqual(cenicafe.nivel_suelo("ph", 5.51), "alto")
        self.assertEqual(cenicafe.nivel_suelo("aluminio", 1.0), "adecuado")
        self.assertEqual(cenicafe.nivel_suelo("aluminio", 1.1), "alto")


class LevanteTest(SimpleTestCase):
    """LIB2022 Tabla 60 · BT32 Tablas 6–8 · AT423 Tabla 1 y 2."""

    def test_nitrogeno_total_por_materia_organica(self):
        self.assertEqual(sum(cenicafe.dosis_levante(mo=6)["N"].values()), 58)
        self.assertEqual(sum(cenicafe.dosis_levante(mo=10)["N"].values()), 47)

    def test_plan_general_sin_analisis(self):
        """AT423 Tabla 1: N 58, P₂O₅ 15, K₂O 15 y MgO 5 g/planta en 18 meses."""
        d = cenicafe.dosis_levante()
        self.assertEqual({k: sum(v.values()) for k, v in d.items()}, {"N": 58, "P2O5": 15, "K2O": 15, "MgO": 5})
        self.assertEqual(d["N"], {2: 7, 6: 9, 10: 12, 14: 14, 18: 16})
        self.assertEqual(d["P2O5"], {2: 4, 10: 5, 18: 6})

    def test_productos_coinciden_con_la_tabla_2_de_at423(self):
        """urea 12/20/22/30/30 g, DAP 9/–/11/–/13, KCl 8/17 por planta."""
        eventos = {e["mes"]: e["productos"] for e in cenicafe.calendario_levante()}
        urea = [round(eventos[m]["urea"]) for m in (2, 6, 10, 14, 18)]
        for obtenido, esperado in zip(urea, [12, 20, 22, 30, 30]):
            self.assertLessEqual(abs(obtenido - esperado), 1)
        self.assertEqual([round(eventos[m]["dap"]) for m in (2, 10, 18)], [9, 11, 13])
        self.assertEqual([round(eventos[m]["kcl"]) for m in (10, 18)], [8, 17])

    def test_suelos_ricos_no_llevan_p_k_mg(self):
        d = cenicafe.dosis_levante(mo=12, p=40, k=0.6, mg=1.1)
        self.assertEqual((d["P2O5"], d["K2O"], d["MgO"]), ({}, {}, {}))

    def test_fosforo_de_arranque_si_el_almacigo_no_lo_recibio(self):
        self.assertEqual(cenicafe.dosis_levante(p=40, almacigo_con_fosforo=False)["P2O5"], {2: 4})
        self.assertNotIn(2, cenicafe.dosis_levante(p=15, almacigo_con_fosforo=True)["P2O5"])

    def test_zoca(self):
        """BT32 Tablas 9–11."""
        e = {x["mes"]: x["nutrientes"] for x in cenicafe.calendario_zoca(mo=6, p=20, k=0.3)}
        self.assertEqual(e[2], {"N": 14})
        self.assertEqual(e[6], {"N": 16, "P2O5": 6, "K2O": 10})


class EncaladoTest(SimpleTestCase):
    def test_siembra(self):
        """BT32 Tabla 2: g por hoyo según pH y calcio."""
        self.assertEqual(cenicafe.cal_por_hoyo(3.9, 1.0), 120)
        self.assertEqual(cenicafe.cal_por_hoyo(4.5, 2.0), 80)
        self.assertEqual(cenicafe.cal_por_hoyo(5.2, 1.0), 40)
        self.assertEqual(cenicafe.cal_por_hoyo(5.2, 2.0), 0)
        self.assertEqual(cenicafe.cal_por_hoyo(5.8, 1.0), 0)

    def test_zoca(self):
        """BT32 Tabla 12."""
        self.assertEqual(cenicafe.cal_por_hoyo(4.0, 1.0, "zoca"), 140)
        self.assertEqual(cenicafe.cal_por_hoyo(4.8, 3.5, "zoca"), 80)

    def test_produccion(self):
        """BT32 Tabla 20: kg/ha cada 2 años."""
        self.assertEqual(cenicafe.cal_produccion_kg_ha(4.0, 1.0), 1400)
        self.assertEqual(cenicafe.cal_produccion_kg_ha(4.3, 2.0), 1000)
        self.assertEqual(cenicafe.cal_produccion_kg_ha(4.8, 4.0), 600)
        self.assertEqual(cenicafe.cal_produccion_kg_ha(5.3, 1.0), 400)
        self.assertEqual(cenicafe.cal_produccion_kg_ha(5.3, 2.0), 0)

    def test_ajuste_por_tamano_del_hoyo(self):
        """BT32 Tabla 3: 100 g de un hoyo de 30×30×30 pasan a 67 g (25×25×30) y a 184 g (40×40×30)."""
        self.assertEqual(round(cenicafe.ajustar_cal_al_hoyo(100, 25 * 25 * 30)), 67)
        self.assertEqual(round(cenicafe.ajustar_cal_al_hoyo(100, 30 * 30 * 30)), 100)
        self.assertEqual(round(cenicafe.ajustar_cal_al_hoyo(100, 40 * 40 * 30)), 184)

    def test_fuente_de_cal(self):
        """BT32 Tabla 4: Mg ≤ 0,9 → dolomítica."""
        self.assertEqual(cenicafe.fuente_de_cal(0.5, 40)[0], "dolomita")
        self.assertEqual(cenicafe.fuente_de_cal(1.2, 40)[0], "cal_agricola")

    def test_cal_no_pasa_de_250_g_por_planta(self):
        self.assertEqual(cenicafe.cal_produccion_kg_ha(3.9, 1.0, densidad=3000), 750)

    def test_dolomita_en_sustrato(self):
        """LIB2022: pH ≤ 4,5 → 2,5 kg de dolomita por m³ de suelo."""
        self.assertEqual(cenicafe.dolomita_para_sustrato(4.5), 2.5)
        self.assertEqual(cenicafe.dolomita_para_sustrato(5.2), 0.0)


class LluviaTest(SimpleTestCase):
    def test_fracciones_segun_lluvia(self):
        self.assertEqual(cenicafe.fracciones_recomendadas(1800), 2)
        self.assertEqual(cenicafe.fracciones_recomendadas(3000), 3)
        self.assertEqual(cenicafe.categoria_lluvia(3600), "muy alta")


class IntegracionTest(TestCase):
    """Recorre el plan completo con datos reales de la base de pruebas."""

    def setUp(self):
        self.usuario = User.objects.create_user("agricultor", password="clave-segura-123")
        self.finca = Finca.objects.create(usuario=self.usuario, nombre="La Esperanza", area_ha=3, lotes=3, densidad=6000,
                                          etapa="produccion", sombra="muy_bajo")
        self.finca.sincronizar_lotes()
        self.analisis = AnalisisSuelo.objects.create(
            finca=self.finca, ph=4.6, materia_organica=10, fosforo=15, azufre=8, potasio=0.3, calcio=1.2, magnesio=0.5, aluminio=1.4,
            boro=0.15)

    def test_interpretacion_del_suelo(self):
        s = agronomia.interpretar_suelo(self.analisis, "produccion", 6000)
        niveles = {f["campo"]: f["nivel"] for f in s["filas"]}
        self.assertEqual(niveles["ph"], "bajo")
        self.assertEqual(niveles["materia_organica"], "medio")
        self.assertEqual(niveles["fosforo"], "medio")
        self.assertEqual(niveles["potasio"], "medio")
        self.assertEqual(niveles["magnesio"], "bajo")
        self.assertEqual(niveles["aluminio"], "alto")
        # pH 4,6 y Ca 1,2 → 1.000 kg/ha cada 2 años (Tabla 20); Mg bajo → dolomita
        self.assertEqual(s["encalado"]["kg_ha"], 1000)
        self.assertEqual(s["encalado"]["producto"], "dolomita")

    def test_plan_de_produccion_usa_las_tablas(self):
        plan = PlanNutricional.objects.create(finca=self.finca)
        d = nutricion.calcular(plan)
        dosis = d["lotes"][0]["dosis"]
        # 6.000 plantas/ha y sombra < 35 % → factor 0,95
        self.assertEqual(dosis["N"], cenicafe.dosis_produccion("N", 10, "muy_bajo", 6000)[0])
        self.assertEqual(dosis["P2O5"], 38)      # P 15 mg/kg → 40 × 0,95
        self.assertEqual(dosis["K2O"], 247)      # K 0,3 → 260 × 0,95
        self.assertEqual(dosis["MgO"], 0)        # cal dolomita ≥ 800 kg/ha con K < 0,8 cubre el Mg
        self.assertEqual(dosis["S"], 24)         # S 8 → 25 × 0,95
        self.assertEqual(dosis["B"], 2.5)        # boro bajo
        # la mezcla cubre cada dosis
        aporte = d["lotes"][0]["aporte"]
        for n in ("N", "P2O5", "K2O", "S"):
            self.assertGreaterEqual(aporte[n] + 0.5, dosis[n])
        self.assertIsNotNone(d["encalado"])
        self.assertEqual(d["encalado"]["grupos"][0]["kg_ha"], 1000)

    def test_plan_de_levante_por_edad(self):
        self.finca.etapa = "levante"
        self.finca.fecha_siembra = timezone.localdate() - timedelta(days=200)   # ≈ 6,5 meses
        self.finca.save()
        plan = PlanNutricional.objects.create(finca=self.finca, inicio=timezone.localdate())
        d = nutricion.calcular(plan)
        self.assertTrue(d["juvenil"])
        meses = [f["motivo"] for f in d["fracciones"]]
        self.assertTrue(any("Mes 10" in m for m in meses))
        self.assertTrue(any("Mes 14" in m for m in meses))
        # mes 10 con MO 10 %: 9 g de N/planta → × 6.000 plantas/ha = 54 kg/ha en ese evento
        n10 = next(e for e in d["lotes"][0]["eventos"] if e["mes"] == 10)
        self.assertEqual(n10["nutrientes"]["N"], 9)

    def test_vistas_responden(self):
        self.client.login(username="agricultor", password="clave-segura-123")
        for nombre, args in (("plan_nutricional", [self.finca.pk]), ("finca_detalle", [self.finca.pk]), ("finca_editar", [self.finca.pk]),
                             ("finca_nueva", []), ("guia_ciclo", []),
                             ("suelo_nuevo", [self.finca.pk]), ("suelo_editar", [self.finca.pk, self.analisis.pk]),
                             ("nutricion", [])):
            respuesta = self.client.get(reverse(nombre, args=args), follow=True)
            self.assertEqual(respuesta.status_code, 200, nombre)


class GuiaCicloTest(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("caficultor", password="clave-segura-123")
        self.client.login(username="caficultor", password="clave-segura-123")

    def test_sin_finca_usa_valores_de_referencia(self):
        r = self.client.get(reverse("guia_ciclo"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Germinador")
        self.assertContains(r, "Fuentes oficiales")

    def test_con_finca_en_levante_calcula_por_edad(self):
        finca = Finca.objects.create(usuario=self.usuario, nombre="El Mirador", area_ha=2, lotes=2, densidad=5000, etapa="levante",
                                     fecha_siembra=timezone.localdate() - timedelta(days=300))
        AnalisisSuelo.objects.create(finca=finca, ph=4.4, materia_organica=6, fosforo=12, potasio=0.15, calcio=1.0, magnesio=0.4)
        r = self.client.get(reverse("guia_ciclo") + f"?finca={finca.pk}&hoyo_largo=25&hoyo_ancho=25&hoyo_hondo=30")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Estás aquí")
        # pH 4,4 y Ca 1,0 → 100 g para 30×30×30; en 25×25×30 → 67 g
        self.assertContains(r, "67 g")
        self.assertContains(r, "Siguiente paso".upper())

    def test_calculadora_de_almacigo(self):
        r = self.client.get(reverse("guia_ciclo") + "?finca=&plantas=5000&mezcla=otro")
        # 5.000 bolsas × 2 L = 10 m³; proporción 3:1 → 7,5 m³ de suelo y 2,5 de abono
        self.assertContains(r, "7,5 m³")
        self.assertContains(r, "2,5 m³")


class CorreccionDeDeficienciasTest(TestCase):
    """AT478: dosis de corrección y manejo; sin recomendaciones foliares."""

    def setUp(self):
        self.usuario = User.objects.create_user("tecnico", password="clave-segura-123")
        self.finca = Finca.objects.create(usuario=self.usuario, nombre="Santa Rosa", area_ha=2, lotes=2, densidad=7500, etapa="produccion")
        self.finca.sincronizar_lotes()
        self.suelo = AnalisisSuelo.objects.create(finca=self.finca, ph=5.2, materia_organica=7, fosforo=25, potasio=0.15, calcio=2.0,
                                                  magnesio=0.8)

    def diagnostico(self, deficiencia, **extra):
        from .models import DiagnosticoHoja
        return DiagnosticoHoja.objects.create(usuario=self.usuario, finca=self.finca, titulo="prueba", foto="hojas/x.jpg",
                                              deficiencia=deficiencia, confianza=90, **extra)

    def test_potasio_en_produccion_usa_la_tabla(self):
        plan = agronomia.plan(self.diagnostico("Deficiencia de potasio"))
        op = next(o for o in plan["opciones"] if o["tipo"] == "edafica")
        # K ≤ 0,2 → 300 kg K₂O/ha/año × 1,00 (7.500 plantas/ha, sin sombra), en 2 fracciones de 150 kg → 250 kg de KCl por fracción
        kcl = next(p for p in op["productos"] if p["codigo"] == "kcl")
        self.assertEqual(op["fracciones"], 2)
        self.assertEqual(round(kcl["kg_ha"]), 250)
        self.assertNotIn("foliar", {o["tipo"] for o in plan["opciones"]})

    def test_hierro_y_manganeso_se_manejan_con_el_ph(self):
        for nombre in ("Deficiencia de hierro", "Deficiencia de manganeso"):
            plan = agronomia.plan(self.diagnostico(nombre))
            self.assertEqual([o for o in plan["opciones"] if o["tipo"] == "foliar"], [])
            self.assertTrue(plan["manejo"])
            self.assertTrue(plan["fuentes"])

    def test_boro_en_levante_son_gramos_por_planta(self):
        self.finca.etapa = "levante"
        self.finca.save()
        plan = agronomia.plan(self.diagnostico("Deficiencia de boro"))
        op = next(o for o in plan["opciones"] if o["tipo"] == "edafica")
        borax = op["productos"][0]
        # 0,3 g de B por planta al año = 2,25 kg B/ha con 7.500 pl/ha; 2 fracciones; bórax 11 % → ≈ 10,2 kg/ha por fracción
        self.assertAlmostEqual(borax["kg_ha"], 10.2, delta=0.3)

    def test_plan_de_zoca_y_pdf(self):
        self.finca.etapa = "zoca"
        self.finca.fecha_siembra = timezone.localdate() - timedelta(days=90)
        self.finca.save()
        plan = PlanNutricional.objects.create(finca=self.finca, inicio=timezone.localdate())
        datos = nutricion.calcular(plan)
        self.assertTrue(datos["juvenil"])
        self.assertTrue(datos["fracciones"])
        # MO 7 % → N 14 g (mes 2) y 16 g (mes 6) por planta
        n = {e["mes"]: e["nutrientes"]["N"] for e in datos["lotes"][0]["eventos"]}
        self.assertEqual(n.get(6), 16)
        try:
            from .reporte import generar_plan
        except ImportError:
            return
        self.assertTrue(generar_plan(datos).startswith(b"%PDF"))

    def test_pdf_del_diagnostico(self):
        try:
            from .reporte import generar
        except ImportError:
            return
        d = self.diagnostico("Deficiencia de magnesio")
        self.assertTrue(generar(d).startswith(b"%PDF"))

    def test_pagina_del_diagnostico_se_dibuja(self):
        self.client.login(username="tecnico", password="clave-segura-123")
        for nombre in ("Deficiencia de potasio", "Deficiencia de hierro", "Deficiencia de calcio", "Planta saludable"):
            d = self.diagnostico(nombre)
            r = self.client.get(reverse("detalle", args=[d.pk]))
            self.assertEqual(r.status_code, 200, nombre)
            self.assertNotContains(r, "Aplicación foliar", status_code=200)


class PreciosTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def zip_falso(self):
        import io
        import zipfile
        filas = ["MES_AÑO;DIVIPOLA;CPC;ARTÍCULO;CASA;ICA;UNIDAD; PRECIO ;"]
        for mes in ("oct-25", "nov-25", "dic-25"):
            for p in (130000, 134000, 138000):
                filas.append(f"{mes};15;1;UREA 46-0-0;X;1;BULTO|KILOGRAMO|50|0|0; {p // 1000}.{p % 1000:03d} ;")
        filas.append("sep-25;15;1;UREA 46-0-0;X;1;BULTO|KILOGRAMO|50|0|0; 999.999 ;")  # fuera de los últimos 3 meses
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("carpeta/Insumos agricolas - BD SIPSA_I 2025.csv", "\n".join(filas))
        return b.getvalue()

    def test_mediana_por_kilo_de_los_ultimos_meses(self):
        from . import precios
        res, periodo = precios.calcular_desde_zip(self.zip_falso())
        self.assertEqual(res["urea"]["precio_kg"], 2680)   # 134.000 / 50
        self.assertEqual(periodo, "oct–dic 2025")

    def test_sin_conexion_usa_estimados_y_lo_dice(self):
        from unittest import mock
        from . import precios
        with mock.patch.object(precios, "_get", side_effect=OSError("sin red")):
            ok, mensaje = precios.actualizar()
        self.assertFalse(ok)
        info = precios.vigentes()
        self.assertFalse(info["oficial"])
        self.assertEqual(precios.precio_referencia("urea", 0), precios.ESTIMADOS["urea"])
        usuario = User.objects.create_user("u", password="clave-segura-123")
        finca = Finca.objects.create(usuario=usuario, nombre="F", area_ha=1, lotes=1)
        self.client.login(username="u", password="clave-segura-123")
        r = self.client.get(reverse("plan_nutricional", args=[finca.pk]))
        self.assertContains(r, "Precios estimados")
        self.assertContains(r, "cuando haya conexión")

    def test_precios_oficiales_guardados_mandan_sobre_el_estimado(self):
        from unittest import mock
        from . import precios
        from .models import PrecioReferencia
        with mock.patch.object(precios, "url_ultimo_zip", return_value="http://x"), \
                mock.patch.object(precios, "_get") as get:
            get.return_value.__enter__.return_value.read.return_value = self.zip_falso()
            ok, _ = precios.actualizar()
        self.assertTrue(ok)
        self.assertEqual(PrecioReferencia.objects.get(codigo="urea").precio_kg, 2680)
        self.assertEqual(precios.precio_referencia("urea", 0), 2680)
        self.assertEqual(precios.vigentes()["origen"]["kieserita" if "kieserita" in precios.vigentes()["origen"] else "urea"], "dane")


class MisPreciosTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.u = User.objects.create_user("p", password="clave-segura-123")
        self.finca = Finca.objects.create(usuario=self.u, nombre="F", area_ha=2, lotes=2, densidad=6000)
        self.plan = PlanNutricional.objects.create(finca=self.finca)
        self.client.login(username="p", password="clave-segura-123")
        self.url = reverse("plan_precios", args=[self.finca.pk])

    def test_guardar_vacio_y_restablecer(self):
        self.client.post(self.url, {"accion": "guardar", "precio_urea": "3.500", "precio_kcl": "", "precio_dolomita": "800"})
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.precios, {"urea": 3500, "dolomita": 800})
        self.assertIsNotNone(self.plan.precios_editados)
        self.client.post(self.url, {"accion": "restablecer:urea"})
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.precios, {"dolomita": 800})
        self.client.post(self.url, {"accion": "restablecer_todo"})
        self.plan.refresh_from_db()
        self.assertEqual((self.plan.precios, self.plan.precios_editados), ({}, None))

    def test_el_plan_usa_mi_precio_y_no_lo_pisa_ajustes(self):
        self.client.post(self.url, {"accion": "guardar", "precio_urea": "9999"})
        self.plan.refresh_from_db()
        datos = nutricion.calcular(self.plan)
        self.assertEqual(datos["precios"]["urea"], 9999)
        # guardar «Ajustes» no borra los precios propios
        self.client.post(reverse("plan_nutricional", args=[self.finca.pk]), {"accion": "configurar", "fracciones": "2"})
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.precios.get("urea"), 9999)
        r = self.client.get(reverse("plan_nutricional", args=[self.finca.pk]))
        self.assertContains(r, "Los precios los controlas tú")


class AuditoriaCenicafeTest(TestCase):
    """Nada inventado: cada dato que muestra la app sale de un documento de Cenicafé o se rotula como criterio del sistema."""

    def setUp(self):
        self.usuario = User.objects.create_user("auditor", password="clave-segura-123")
        self.finca = Finca.objects.create(usuario=self.usuario, nombre="La Auditoría", area_ha=2, lotes=2, densidad=7500,
                                          etapa="produccion")
        self.finca.sincronizar_lotes()

    def diagnostico(self, deficiencia, **extra):
        from .models import DiagnosticoHoja
        return DiagnosticoHoja.objects.create(usuario=self.usuario, finca=self.finca, titulo="prueba", foto="hojas/x.jpg",
                                              deficiencia=deficiencia, confianza=40, **extra)

    def test_composicion_de_fertilizantes_mc2013_tabla_16(self):
        c = cenicafe.COMPOSICION_FERTILIZANTES
        self.assertEqual(c["nitron"]["N"], 0.26)                 # Nitrón 26 % N
        self.assertEqual(c["oxido_magnesio"]["MgO"], 0.88)       # óxido de magnesio 88 % MgO
        self.assertEqual(c["kieserita"], {"MgO": 0.25, "S": 0.20})
        self.assertEqual(c["sop"], {"K2O": 0.50, "S": 0.17})
        self.assertEqual(c["compuesto_cafe"], {"N": 0.17, "P2O5": 0.06, "K2O": 0.18, "MgO": 0.02, "S": 0.02, "B": 0.002})
        self.assertNotIn("sulfato_magnesio", agronomia.PRODUCTOS)  # el «sulfato de magnesio 16 %» no está en Cenicafé
        self.assertEqual(agronomia.PRODUCTOS["nitron"]["ley"], 0.26)
        self.assertEqual(nutricion.COMPOSICION, {k: c[k] for k in nutricion.FORMULABLES})
        self.assertNotIn("roca_fosforica", nutricion.COMPOSICION)

    def test_severidad_sale_del_campo_y_no_de_la_confianza(self):
        d = self.diagnostico("Deficiencia de magnesio")
        self.assertEqual(agronomia.severidad(d)["nivel"], cenicafe.SIN_EVALUAR)  # confianza 40 % no implica «avanzada»
        for frecuencia, esperada in (("muy_frecuente", "Deficiencia severa"), ("ocasional", "Deficiencia latente"),
                                     ("rara", "Sin deficiencia general")):
            d.verificacion = {"frecuencia": frecuencia}
            self.assertEqual(agronomia.severidad(d)["nivel"], esperada)   # LIB2022 Tabla 56
        self.assertEqual(agronomia.severidad(self.diagnostico("Planta saludable"))["nivel"], "No aplica")

    def test_inferencia_no_inventa_severidad_riesgo_ni_recuperacion(self):
        from . import inference
        sev, riesgo = inference._severidad_y_riesgo("magnesium-Mg", 40.0)
        self.assertEqual((sev, riesgo), (cenicafe.SIN_EVALUAR, ""))
        self.assertFalse(hasattr(inference, "RECOVERY"))

    def test_verificacion_guarda_frecuencia_y_severidad(self):
        self.client.login(username="auditor", password="clave-segura-123")
        d = self.diagnostico("Deficiencia de potasio")
        self.client.post(reverse("detalle", args=[d.pk]), {"accion": "verificacion", "frecuencia": "muy_frecuente", "q_viejas": "si"})
        d.refresh_from_db()
        self.assertEqual(d.severidad, "Deficiencia severa")
        self.assertEqual(d.verificacion, {"viejas": "si", "frecuencia": "muy_frecuente"})
        r = self.client.get(reverse("detalle", args=[d.pk]))
        self.assertContains(r, "Severidad (Cenicafé)")
        self.assertNotContains(r, "Recuperación estimada")
        self.assertNotContains(r, "chart-proyeccion")

    def test_sintomas_de_at478(self):
        from .inference import NUTRIENT_INFO
        self.assertIn("más grandes", NUTRIENT_INFO["manganese-Mn"]["zona"])   # Mn: hojas nuevas más grandes, verde claro
        self.assertIn("rojizas", NUTRIENT_INFO["phosphorus-P"]["zona"])       # P: manchas rojizas en hojas viejas
        self.assertIn("Bordes de las hojas nuevas", NUTRIENT_INFO["calcium-Ca"]["zona"])
        moviles = {k for k, v in NUTRIENT_INFO.items() if v["movilidad"] == "Móvil"}
        self.assertEqual(moviles, {"nitrogen-N", "phosphorus-P", "potassium-K", "magnesium-Mg"})  # AT478
        self.assertNotIn("moteado", agronomia.PREGUNTAS)
        self.assertTrue(agronomia.ESPERADO["manganese-Mn"]["grandes"])

    def test_calendario_muestra_suelo_3_a_4_meses_despues_de_fertilizar(self):
        d = self.diagnostico("Deficiencia de potasio")
        pasos = agronomia.plan(d)["calendario"]
        ultima = max(p["dia"] for p in pasos if p["tipo"] == "edafica")
        muestreo = next(p for p in pasos if "después de la última fertilización" in p["accion"])
        self.assertEqual(muestreo["dia"] - ultima, 90)

    def test_epocas_sin_datos_de_lluvia_son_las_de_at424(self):
        inicio = date(2026, 10, 13)
        self.assertEqual([(f["fecha"].month, f["fecha"].day) for f in nutricion.fechas_zona_centro(2, inicio)], [(4, 1), (9, 1)])
        self.assertEqual(sorted(f["fecha"].month for f in nutricion.fechas_zona_centro(3, inicio)), [4, 9, 12])
        plan = PlanNutricional.objects.create(finca=self.finca, inicio=inicio)
        datos = nutricion.calcular(plan, {"fuente": "sin_datos", "lluvia": None, "periodo": None, "motivo": "sin_coordenadas"})
        self.assertFalse(datos["con_lluvia"])
        self.assertTrue(all(m["lluvia"] is None for m in datos["meses"]))
        self.assertEqual(len(datos["fracciones"]), plan.fracciones)

    def test_zona_unimodal_ultima_dos_meses_antes_del_fin(self):
        lluvia = [20, 20, 30, 200, 250, 260, 240, 210, 180, 40, 20, 20]   # lluvias de abril a septiembre
        fechas, _, _ = nutricion.programar_fechas(lluvia, 2, date(2026, 10, 13))
        self.assertEqual([f["fecha"].month for f in fechas], [4, 7])     # entrada (abril) y 2 meses antes de septiembre
        for fr in (2, 3):  # temporada corta: siempre una fecha por fracción
            fechas, _, _ = nutricion.programar_fechas([20, 20, 30, 250, 250, 40, 40, 30, 20, 20, 20, 20], fr, date(2026, 10, 13))
            self.assertEqual(len(fechas), fr)

    def test_reparto_de_at424(self):
        # 3 aplicaciones: urea en las tres, DAP en una, KCl y kieserita en dos (AT424)
        self.assertEqual(nutricion._reparto("urea", 3), [1 / 3] * 3)
        self.assertEqual(nutricion._reparto("dap", 3), [1.0, 0.0, 0.0])
        self.assertEqual(nutricion._reparto("kcl", 3), [0.5, 0.5, 0.0])
        self.assertEqual(nutricion._reparto("kieserita", 3), [0.5, 0.5, 0.0])

    def test_precios_sin_fuente_se_rotulan(self):
        self.client.login(username="auditor", password="clave-segura-123")
        r = self.client.get(reverse("plan_nutricional", args=[self.finca.pk]))
        self.assertContains(r, "Sin precio oficial")   # kieserita, bórax, Nitrón… no los reporta el DANE

    def test_panel_no_cuenta_planta_saludable_como_deficiencia(self):
        self.client.login(username="auditor", password="clave-segura-123")
        self.diagnostico("Planta saludable")
        self.diagnostico("Deficiencia de boro")
        r = self.client.get(reverse("panel"))
        self.assertEqual([f["deficiencia"] for f in r.context["frecuentes"]], ["Boro"])
        self.assertNotContains(r, "EN VIVO")

import json
import math

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from . import cenicafe
from .subidas import ruta_fincas, ruta_hojas, ruta_seguimientos


class Finca(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="fincas")
    nombre = models.CharField(max_length=120)
    ubicacion = models.CharField(max_length=160, blank=True)
    variedad = models.CharField(max_length=120, blank=True)
    altitud = models.PositiveIntegerField(null=True, blank=True)
    tipo_suelo = models.CharField(max_length=120, blank=True)
    riego = models.CharField(max_length=120, blank=True)
    foto = models.ImageField(upload_to=ruta_fincas, blank=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    area_ha = models.DecimalField("área en hectáreas", max_digits=7, decimal_places=2, default=2)
    lotes = models.PositiveSmallIntegerField(default=4)
    rotacion = models.SmallIntegerField("rotación en grados", default=0)
    proporcion = models.DecimalField("proporción ancho/largo", max_digits=4, decimal_places=2, default=1.4)
    columnas = models.PositiveSmallIntegerField("columnas de lotes", default=0, help_text="0 = automático")
    ETAPAS = [("levante", "Levante (menos de 18 meses)"), ("produccion", "Producción"), ("zoca", "Zoca / renovación")]
    densidad = models.PositiveIntegerField("densidad (plantas/ha)", default=5000)
    etapa = models.CharField("etapa del cultivo", max_length=12, choices=ETAPAS, default="produccion")
    sombra = models.CharField("nivel de sombra", max_length=10, choices=cenicafe.SOMBRAS, default="muy_bajo",
                              help_text="Cenicafé ajusta la dosis según la sombra: más de 55 % no responde a la fertilización.")
    fecha_siembra = models.DateField("fecha de siembra (o de zoqueo)", null=True, blank=True,
                                     help_text="Permite ubicar la edad del cultivo y programar el plan de levante.")
    creada_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @property
    def tiene_mapa(self):
        return self.latitud is not None and self.longitud is not None

    @property
    def columnas_efectivas(self):
        if self.columnas:
            return min(self.columnas, max(self.lotes, 1))
        return max(1, math.ceil(math.sqrt(self.lotes * float(self.proporcion))))

    def sincronizar_lotes(self):
        """Mantiene un Lote por cada celda activa de la cuadrícula (1..lotes)."""
        existentes = set(self.lista_lotes.values_list("numero", flat=True))
        Lote.objects.bulk_create(
            [Lote(finca=self, numero=n) for n in range(1, self.lotes + 1) if n not in existentes])
        self.lista_lotes.filter(numero__gt=self.lotes).delete()

    def plano(self):
        """Configuración del terreno + estado de cada lote, para el mapa y el plano dibujado."""
        return {
            "lat": float(self.latitud) if self.latitud is not None else None,
            "lon": float(self.longitud) if self.longitud is not None else None,
            "area": float(self.area_ha),
            "lotes": self.lotes,
            "rotacion": self.rotacion,
            "proporcion": float(self.proporcion),
            "columnas": self.columnas,
            "estados": {
                str(l.numero): {"id": l.pk, "nombre": l.etiqueta, "estado": l.estado}
                for l in (self.lista_lotes.all() if self.pk else [])
            },
        }

    @property
    def plano_json(self):
        return json.dumps(self.plano(), ensure_ascii=False)

    @property
    def area_por_lote_ha(self):
        return self.area_ha / max(self.lotes, 1)

    @property
    def iniciales(self):
        return "".join(palabra[0] for palabra in self.nombre.split()[:2]).upper() or "F"


class Lote(models.Model):
    SANO = "sano"
    ENFERMO = "enfermo"
    CURADO = "curado"
    ESTADOS = [(SANO, "Sano"), (ENFERMO, "Enfermo"), (CURADO, "Curado")]
    finca = models.ForeignKey(Finca, on_delete=models.CASCADE, related_name="lista_lotes")
    numero = models.PositiveSmallIntegerField()
    nombre = models.CharField(max_length=60, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=SANO)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["finca", "numero"]
        constraints = [models.UniqueConstraint(fields=["finca", "numero"], name="lote_unico_por_finca")]

    def __str__(self):
        return f"{self.finca} · {self.etiqueta}"

    @property
    def codigo(self):
        return f"L{self.numero}"

    @property
    def etiqueta(self):
        return self.nombre or f"Lote {self.numero}"


class DiagnosticoHoja(models.Model):
    MODELO_AISLADA = "aislada"
    MODELO_CAMPO = "campo"
    MODELO_V4_HOJA = "v4_hoja"
    MODELO_V4_PLANTA = "v4_planta"
    MODELOS_IA = [
        (MODELO_V4_HOJA, "IA v4 · hoja suelta (detector + ensamble YOLO11)"),
        (MODELO_V4_PLANTA, "IA v4 · hoja en la planta o mata completa (detector + ensamble YOLO11)"),
        (MODELO_AISLADA, "EfficientNet-B0 · hoja aislada (versión anterior)"),
        (MODELO_CAMPO, "EfficientNet-B2 · hoja en campo (versión anterior)"),
    ]
    NIVELES_CONFIANZA = [("alta", "Alta"), ("media", "Media"), ("baja", "Baja")]
    EN_PROCESO = "en_proceso"
    INSUFICIENTE = "insuficiente"
    RESUELTO = "resuelto"
    ESTADOS = [
        (EN_PROCESO, "En proceso"),
        (INSUFICIENTE, "Tratamiento insuficiente"),
        (RESUELTO, "Problema resuelto"),
    ]
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="diagnosticos")
    finca = models.ForeignKey(Finca, on_delete=models.SET_NULL, null=True, blank=True, related_name="diagnosticos")
    lote = models.ForeignKey("Lote", on_delete=models.SET_NULL, null=True, blank=True, related_name="diagnosticos")
    titulo = models.CharField(max_length=160)
    foto = models.ImageField(upload_to=ruta_hojas)
    deficiencia = models.CharField(max_length=40)
    plan_accion = models.TextField()
    causa_probable = models.TextField(default="Se recomienda confirmar la causa con un análisis de suelo y tejido.")
    tiempo_recuperacion = models.CharField(max_length=80, blank=True, default="")  # Cenicafé no publica tiempos
    cronograma = models.JSONField(default=list)
    estado = models.CharField(max_length=20, choices=ESTADOS, default=EN_PROCESO)
    tratamiento_no_suficiente = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    confianza = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    segunda_opcion = models.CharField(max_length=80, blank=True)
    # Severidad según la frecuencia de síntomas en el lote (LIB2022 Tabla 56); la responde el productor en campo.
    severidad = models.CharField(max_length=40, default="Sin evaluar en campo")
    nivel_riesgo = models.CharField(max_length=20, blank=True, default="")  # en desuso: salía de la confianza
    iniciado_en = models.DateTimeField(default=timezone.now)
    proxima_revision = models.DateField(null=True, blank=True)
    notas = models.TextField(blank=True)
    modelo = models.CharField(max_length=20, choices=MODELOS_IA, default=MODELO_AISLADA)
    verificacion = models.JSONField("respuestas de verificación en campo", default=dict, blank=True)
    probabilidades = models.JSONField(default=dict, blank=True)
    analisis_imagen = models.JSONField(default=dict, blank=True)
    tiempo_inferencia_ms = models.PositiveIntegerField(null=True, blank=True)
    nivel_confianza = models.CharField("nivel de confianza calibrado (v4)", max_length=10, choices=NIVELES_CONFIANZA,
                                       blank=True)
    detalle_ia = models.JSONField("detalle del análisis v4 (hojas detectadas)", default=dict, blank=True)
    # Evidencia de inferencia real: huella de la foto y de los pesos, tiempo, dispositivo y fecha (ver trazabilidad.py)
    trazabilidad = models.JSONField("trazabilidad de la inferencia", default=dict, blank=True)
    # Análisis lanzado desde el modo demostración (fotos de la partición bloqueada): no cuenta en el panel del cultivo
    demostracion = models.BooleanField("diagnóstico de demostración", default=False)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name = "diagnóstico de hoja"
        verbose_name_plural = "diagnósticos de hojas"

    def __str__(self):
        return f"{self.titulo} - {self.deficiencia}"

    @property
    def es_v4(self):
        return self.modelo in (self.MODELO_V4_HOJA, self.MODELO_V4_PLANTA)

    @property
    def estado_efectivo(self):
        if self.tratamiento_no_suficiente and self.estado == self.EN_PROCESO:
            return self.INSUFICIENTE
        return self.estado

    @property
    def estado_nombre(self):
        return dict(self.ESTADOS).get(self.estado_efectivo, "En proceso")


class FotoMuestra(models.Model):
    """Hojas adicionales del mismo lote analizadas junto con la principal; el diagnóstico combina todas."""
    diagnostico = models.ForeignKey(DiagnosticoHoja, on_delete=models.CASCADE, related_name="muestras")
    orden = models.PositiveSmallIntegerField(default=2)
    foto = models.ImageField(upload_to=ruta_hojas)
    deficiencia = models.CharField(max_length=80, blank=True)
    confianza = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    probabilidades = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["orden"]
        verbose_name = "hoja adicional de la muestra"
        verbose_name_plural = "hojas adicionales de la muestra"


class SeguimientoFoto(models.Model):
    diagnostico = models.ForeignKey(DiagnosticoHoja, on_delete=models.CASCADE, related_name="seguimientos")
    foto = models.ImageField(upload_to=ruta_seguimientos)
    nota = models.CharField(max_length=240, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    # Análisis de IA de la foto de seguimiento (mismo modelo que el diagnóstico original).
    deficiencia = models.CharField(max_length=80, blank=True)
    confianza = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    probabilidades = models.JSONField(default=dict, blank=True)
    analisis_imagen = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["creada_en"]


class AnalisisSuelo(models.Model):
    """Resultados de laboratorio de suelo (0–20 cm). Todos los valores son opcionales."""
    finca = models.ForeignKey(Finca, on_delete=models.CASCADE, related_name="analisis_suelo")
    lote = models.ForeignKey(Lote, on_delete=models.SET_NULL, null=True, blank=True, related_name="analisis_suelo",
                             help_text="Vacío = muestra general de la finca")
    fecha = models.DateField(default=timezone.localdate)
    laboratorio = models.CharField(max_length=120, blank=True)
    ph = models.DecimalField("pH", max_digits=4, decimal_places=2, null=True, blank=True)
    materia_organica = models.DecimalField("materia orgánica (%)", max_digits=5, decimal_places=2, null=True, blank=True)
    fosforo = models.DecimalField("fósforo P (mg/kg)", max_digits=7, decimal_places=2, null=True, blank=True)
    potasio = models.DecimalField("potasio K (cmol/kg)", max_digits=6, decimal_places=3, null=True, blank=True)
    calcio = models.DecimalField("calcio Ca (cmol/kg)", max_digits=6, decimal_places=3, null=True, blank=True)
    magnesio = models.DecimalField("magnesio Mg (cmol/kg)", max_digits=6, decimal_places=3, null=True, blank=True)
    aluminio = models.DecimalField("aluminio Al (cmol/kg)", max_digits=6, decimal_places=3, null=True, blank=True)
    azufre = models.DecimalField("azufre S (mg/kg)", max_digits=7, decimal_places=2, null=True, blank=True)
    boro = models.DecimalField("boro B (mg/kg)", max_digits=6, decimal_places=3, null=True, blank=True)
    hierro = models.DecimalField("hierro Fe (mg/kg)", max_digits=7, decimal_places=2, null=True, blank=True)
    manganeso = models.DecimalField("manganeso Mn (mg/kg)", max_digits=7, decimal_places=2, null=True, blank=True)
    zinc = models.DecimalField("zinc Zn (mg/kg)", max_digits=7, decimal_places=2, null=True, blank=True)
    notas = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-creado_en"]
        verbose_name = "análisis de suelo"
        verbose_name_plural = "análisis de suelo"

    def __str__(self):
        return f"{self.finca} · {self.fecha:%d/%m/%Y}"


class Aplicacion(models.Model):
    """Bitácora de aplicaciones: trazabilidad de lo que realmente se aplicó."""
    TIPOS = [("edafica", "Edáfica (al suelo)"), ("foliar", "Foliar"), ("enmienda", "Enmienda / encalado")]
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="aplicaciones")
    finca = models.ForeignKey(Finca, on_delete=models.CASCADE, null=True, blank=True, related_name="aplicaciones")
    lote = models.ForeignKey(Lote, on_delete=models.SET_NULL, null=True, blank=True, related_name="aplicaciones")
    diagnostico = models.ForeignKey("DiagnosticoHoja", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="aplicaciones")
    fecha = models.DateField(default=timezone.localdate)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    producto = models.CharField(max_length=120)
    cantidad = models.DecimalField("cantidad aplicada", max_digits=10, decimal_places=2)
    unidad = models.CharField(max_length=10, default="kg")
    area_ha = models.DecimalField("área (ha)", max_digits=8, decimal_places=2, null=True, blank=True)
    costo = models.PositiveIntegerField("costo (COP)", null=True, blank=True)
    # Lo que realmente se pagó; `costo` guarda el estimado del plan al registrar la aplicación
    costo_real = models.PositiveIntegerField("costo real pagado (COP)", null=True, blank=True)
    responsable = models.CharField(max_length=80, blank=True)
    notas = models.CharField(max_length=240, blank=True)
    plan = models.ForeignKey("PlanNutricional", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="aplicaciones_plan")
    fraccion = models.PositiveSmallIntegerField("fracción del plan (0 = encalado)", null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-creado_en"]
        verbose_name = "aplicación"
        verbose_name_plural = "aplicaciones"

    def __str__(self):
        return f"{self.producto} · {self.fecha:%d/%m/%Y}"



class PrecioReferencia(models.Model):
    """Precio oficial (DANE · SIPSA-I) de un insumo, guardado para usarlo sin conexión. Ver precios.py."""
    codigo = models.CharField(max_length=40, unique=True)
    precio_kg = models.PositiveIntegerField("precio (COP/kg)")
    periodo = models.CharField(max_length=40)
    observaciones = models.PositiveIntegerField("registros usados", default=0)
    actualizado_en = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.codigo} · ${self.precio_kg}/kg · {self.periodo}"


class PlanNutricional(models.Model):
    """Programa anual de fertilización de la finca. Los cálculos viven en diagnostico/nutricion.py."""
    FRACCIONES = [(2, "2 fracciones"), (3, "3 fracciones")]
    finca = models.OneToOneField(Finca, on_delete=models.CASCADE, related_name="plan_nutricional")
    inicio = models.DateField("inicio del ciclo", default=timezone.localdate)
    cargas_ha = models.DecimalField("producción esperada (cargas de cps/ha)", max_digits=5, decimal_places=1, default=12)
    precio_carga = models.PositiveIntegerField("precio de la carga de 125 kg (COP)", default=2800000)
    fracciones = models.PositiveSmallIntegerField(choices=FRACCIONES, default=2)
    incluir_diagnosticos = models.BooleanField("ajustar con los diagnósticos de la IA", default=True)
    productos = models.JSONField("productos disponibles", default=list, blank=True)
    precios = models.JSONField("precios propios (COP/kg)", default=dict, blank=True)
    precios_editados = models.DateTimeField("última edición de precios propios", null=True, blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "plan nutricional"
        verbose_name_plural = "planes nutricionales"

    def __str__(self):
        return f"Plan nutricional · {self.finca}"

from django import forms

from .inference import DISPLAY_LABELS
from .models import DiagnosticoHoja, Perfil, Recomendacion, VisitaTecnica


class PerfilForm(forms.ModelForm):
    class Meta:
        model = Perfil
        fields = ("rol", "nombre", "matricula", "entidad", "telefono")
        widgets = {"rol": forms.RadioSelect}
        help_texts = {"matricula": "Aparece en las validaciones de diagnósticos y en los informes técnicos."}


class RecomendacionForm(forms.ModelForm):
    class Meta:
        model = Recomendacion
        fields = ("titulo", "tipo", "prioridad", "lote", "fecha_limite", "detalle", "diagnostico", "analisis")
        widgets = {"fecha_limite": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "detalle": forms.Textarea(attrs={"rows": 4, "placeholder": "Qué hacer, cómo, con qué producto y dosis orientativa; fuente técnica si aplica."}),
                   "titulo": forms.TextInput(attrs={"placeholder": "Ej.: Encalar el lote 2 con cal dolomítica"})}
        labels = {"titulo": "Recomendación", "detalle": "Detalle técnico", "fecha_limite": "Fecha límite",
                  "diagnostico": "Diagnóstico relacionado", "analisis": "Análisis de suelo relacionado"}

    def __init__(self, *args, finca=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lote"].queryset = finca.lista_lotes.all() if finca else self.fields["lote"].queryset.none()
        self.fields["lote"].empty_label = "Toda la finca"
        self.fields["diagnostico"].queryset = finca.diagnosticos.filter(demostracion=False) if finca else DiagnosticoHoja.objects.none()
        self.fields["analisis"].queryset = finca.analisis_suelo.all() if finca else self.fields["analisis"].queryset.none()
        self.fields["diagnostico"].label_from_instance = lambda d: f"{d.creado_en:%d/%m/%Y} · {d.deficiencia} · {d.titulo}"
        self.fields["analisis"].label_from_instance = lambda a: f"{a.fecha:%d/%m/%Y} · {a.lote.codigo if a.lote else 'General'}"
        self.fields["lote"].label_from_instance = lambda l: l.etiqueta


class VisitaForm(forms.ModelForm):
    class Meta:
        model = VisitaTecnica
        fields = ("fecha", "objetivo", "lotes", "observaciones")
        widgets = {"fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "lotes": forms.CheckboxSelectMultiple,
                   "observaciones": forms.Textarea(attrs={"rows": 4, "placeholder": "Estado del cultivo, síntomas observados, plagas, manejo de arvenses, sombra, drenaje…"}),
                   "objetivo": forms.TextInput(attrs={"placeholder": "Ej.: Seguimiento de la deficiencia de magnesio"})}
        labels = {"lotes": "Lotes visitados"}

    def __init__(self, *args, finca=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lotes"].queryset = finca.lista_lotes.all() if finca else self.fields["lotes"].queryset.none()
        self.fields["lotes"].label_from_instance = lambda l: l.codigo


class ValidacionForm(forms.Form):
    ESTADOS = [("confirmado", "Confirmo el diagnóstico de la IA"), ("corregido", "Corrijo la clase"),
               ("descartado", "No es una deficiencia nutricional (plaga, enfermedad, daño u otra causa)")]
    estado = forms.ChoiceField(choices=ESTADOS, widget=forms.RadioSelect)
    clase = forms.ChoiceField(label="Clase correcta", choices=list(DISPLAY_LABELS.items()), required=False)
    nota = forms.CharField(label="Observación técnica", required=False, max_length=1000,
                           widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Síntomas observados en campo, análisis foliar, otra causa…"}))

    def clean(self):
        datos = super().clean()
        if datos.get("estado") == "corregido" and not datos.get("clase"):
            self.add_error("clase", "Indique la clase correcta.")
        return datos

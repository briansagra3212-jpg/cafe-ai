from decimal import Decimal

from django import forms

from .subidas import validar_imagen
from .models import AnalisisSuelo, Aplicacion, DiagnosticoHoja, Finca, Lote, SeguimientoFoto

# "image/mpo" es el JPEG multiimagen que generan muchas cámaras (Pillow lo reporta así).
FORMATOS_IMAGEN = ("image/jpeg", "image/mpo", "image/png", "image/webp")


class DiagnosticoHojaForm(forms.ModelForm):
    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["finca"].queryset = Finca.objects.filter(usuario=usuario) if usuario else Finca.objects.none()
        self.fields["finca"].required = False
        self.fields["lote"].queryset = Lote.objects.filter(finca__usuario=usuario) if usuario else Lote.objects.none()
        self.fields["lote"].required = False
        from .inference import v4_disponible
        if not self.is_bound and not self.initial.get("modelo"):
            self.initial["modelo"] = DiagnosticoHoja.MODELO_V4_HOJA if v4_disponible() else DiagnosticoHoja.MODELO_AISLADA

    class Meta:
        model = DiagnosticoHoja
        fields = ["titulo", "foto", "finca", "lote", "modelo"]
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Ej. Lote norte - hoja 01"}),
            "foto": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        }
        error_messages = {"foto": {"invalid_image": "El archivo no es una imagen válida. Use una foto JPG, PNG o WebP.",
                                   "required": "Tome o seleccione la foto de la hoja."}}

    def clean_foto(self):
        return validar_imagen(self.cleaned_data["foto"])


    def clean(self):
        datos = super().clean()
        finca, lote = datos.get("finca"), datos.get("lote")
        if lote and (not finca or lote.finca_id != finca.pk):
            self.add_error("lote", "El lote elegido no pertenece a esa finca.")
        return datos


class SeguimientoFotoForm(forms.ModelForm):
    class Meta:
        model = SeguimientoFoto
        fields = ["foto", "nota"]
        widgets = {"foto": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}
        error_messages = {"foto": {"invalid_image": "El archivo no es una imagen válida. Use una foto JPG, PNG o WebP.",
                                   "required": "Tome o seleccione la foto de seguimiento."}}

    def clean_foto(self):
        return validar_imagen(self.cleaned_data["foto"])


class FincaForm(forms.ModelForm):
    class Meta:
        model = Finca
        fields = ["nombre", "foto", "ubicacion", "latitud", "longitud", "area_ha", "lotes",
                  "rotacion", "proporcion", "columnas", "densidad", "etapa", "fecha_siembra", "sombra", "variedad", "altitud",
                  "tipo_suelo", "riego"]
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Ej. La Esperanza"}),
            "foto": forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
            "ubicacion": forms.TextInput(attrs={"placeholder": "Dirección, vereda, coordenadas o enlace de Google Maps", "autocomplete": "off"}),
            "latitud": forms.HiddenInput(),
            "longitud": forms.HiddenInput(),
            "area_ha": forms.NumberInput(attrs={"min": "0.05", "max": "5000", "step": "0.01"}),
            "lotes": forms.NumberInput(attrs={"min": "1", "max": "36"}),
            "rotacion": forms.HiddenInput(),
            "proporcion": forms.HiddenInput(),
            "columnas": forms.NumberInput(attrs={"min": "0", "max": "36"}),
            "variedad": forms.TextInput(attrs={"placeholder": "Ej. Castillo, Caturra"}),
            "densidad": forms.NumberInput(attrs={"min": "500", "max": "12000", "step": "100"}),
            "fecha_siembra": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "altitud": forms.NumberInput(attrs={"placeholder": "Ej. 1650"}),
            "tipo_suelo": forms.TextInput(attrs={"placeholder": "Ej. Franco arcilloso"}),
            "riego": forms.TextInput(attrs={"placeholder": "Ej. Goteo, lluvia"}),
        }

    def clean_foto(self):
        foto = self.cleaned_data.get("foto")
        return validar_imagen(foto) if foto else foto

    def clean_lotes(self):
        return min(max(self.cleaned_data["lotes"] or 1, 1), 36)

    def clean_rotacion(self):
        return ((self.cleaned_data["rotacion"] or 0) + 180) % 360 - 180

    def clean_proporcion(self):
        return min(max(self.cleaned_data["proporcion"] or Decimal("1"), Decimal("0.3")), Decimal("3"))

    def clean_columnas(self):
        return min(self.cleaned_data["columnas"] or 0, 36)


class AnalisisSueloForm(forms.ModelForm):
    def __init__(self, *args, finca=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lote"].queryset = finca.lista_lotes.all() if finca else Lote.objects.none()
        self.fields["lote"].empty_label = "Muestra general de la finca"
        for nombre, campo in self.fields.items():
            if isinstance(campo, forms.DecimalField):
                campo.widget.attrs.update({"step": "any", "inputmode": "decimal"})

    class Meta:
        model = AnalisisSuelo
        fields = ["fecha", "lote", "laboratorio", "ph", "materia_organica", "fosforo", "azufre", "potasio", "calcio", "magnesio",
                  "aluminio", "boro", "hierro", "manganeso", "zinc", "notas"]
        widgets = {
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "laboratorio": forms.TextInput(attrs={"placeholder": "Ej. Laboratorio de suelos Cenicafé"}),
            "notas": forms.Textarea(attrs={"rows": 2}),
        }


class AplicacionForm(forms.ModelForm):
    class Meta:
        model = Aplicacion
        fields = ["fecha", "tipo", "producto", "cantidad", "unidad", "area_ha", "costo", "responsable", "notas"]
        widgets = {
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "producto": forms.TextInput(attrs={"list": "productos-catalogo", "placeholder": "Ej. Urea"}),
            "cantidad": forms.NumberInput(attrs={"step": "any", "min": "0"}),
            "area_ha": forms.NumberInput(attrs={"step": "any", "min": "0"}),
            "costo": forms.NumberInput(attrs={"min": "0", "step": "100"}),
            "responsable": forms.TextInput(attrs={"placeholder": "Quién aplicó"}),
            "notas": forms.TextInput(attrs={"placeholder": "Clima, observaciones…"}),
        }

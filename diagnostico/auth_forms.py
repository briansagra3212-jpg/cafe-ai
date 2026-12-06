from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Perfil


class RegistroForm(UserCreationForm):
    rol = forms.ChoiceField(label="Uso de la aplicación", choices=Perfil.ROLES, initial=Perfil.PRODUCTOR, widget=forms.RadioSelect,
                            required=False)
    nombre = forms.CharField(label="Nombre completo", max_length=120, required=False)

    class Meta(UserCreationForm.Meta):
        fields = ("username", "password1", "password2")

    def save(self, commit=True):
        usuario = super().save(commit)
        if commit:
            Perfil.objects.update_or_create(usuario=usuario, defaults={"rol": self.cleaned_data.get("rol") or Perfil.PRODUCTOR,
                                                                       "nombre": self.cleaned_data.get("nombre", "")})
        return usuario

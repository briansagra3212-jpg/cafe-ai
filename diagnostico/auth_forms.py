from django.contrib.auth.forms import UserCreationForm


class RegistroForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        fields = ("username", "password1", "password2")

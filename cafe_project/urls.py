from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from diagnostico.seguridad import servir_media

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("media/<path:ruta>", servir_media, name="media"),   # fotos privadas: sólo su dueño
    path("", include("diagnostico.urls")),
]

from django.contrib import admin

from .models import AnalisisSuelo, Aplicacion, DiagnosticoHoja, Finca, Lote, SeguimientoFoto

admin.site.register(DiagnosticoHoja)
admin.site.register(Finca)
admin.site.register(SeguimientoFoto)
admin.site.register(Lote)
admin.site.register(AnalisisSuelo)
admin.site.register(Aplicacion)

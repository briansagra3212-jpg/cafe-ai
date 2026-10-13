from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .seguridad import LoginSeguro

urlpatterns = [
    path("login/", LoginSeguro.as_view(), name="login"),
    path("registro/", views.registro, name="registro"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("favicon.ico", views.favicon, name="favicon"),
    path("offline/", views.sin_conexion, name="sin_conexion"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("subir/", views.subir_hoja, name="subir"),
    path("panel/", views.panel, name="panel"),
    path("fincas/", views.fincas, name="fincas"),
    path("fincas/nueva/", views.finca_nueva, name="finca_nueva"),
    path("fincas/geocodificar/", views.geocodificar, name="geocodificar"),
    path("fincas/<int:pk>/", views.finca_detalle, name="finca_detalle"),
    path("fincas/<int:pk>/editar/", views.finca_editar, name="finca_editar"),
    path("fincas/<int:pk>/eliminar/", views.finca_eliminar, name="finca_eliminar"),
    path("fincas/<int:pk>/lotes/<int:numero>/", views.lote_actualizar, name="lote_actualizar"),
    path("fincas/<int:pk>/suelo/nuevo/", views.suelo_editar, name="suelo_nuevo"),
    path("fincas/<int:pk>/suelo/<int:analisis_pk>/", views.suelo_editar, name="suelo_editar"),
    path("fincas/<int:pk>/nutricion/", views.plan_nutricional, name="plan_nutricional"),
    path("fincas/<int:pk>/nutricion/pronostico/", views.plan_pronostico, name="plan_pronostico"),
    path("fincas/<int:pk>/nutricion/registrar/", views.plan_registrar, name="plan_registrar"),
    path("fincas/<int:pk>/nutricion/precios/", views.precios_actualizar, name="precios_actualizar"),
    path("fincas/<int:pk>/nutricion/mis-precios/", views.plan_precios, name="plan_precios"),
    path("fincas/<int:pk>/nutricion/orden.pdf", views.plan_pdf, name="plan_pdf"),
    path("nutricion/", views.nutricion_inicio, name="nutricion"),
    path("modelo-ia/", views.modelo_ia, name="modelo_ia"),
    path("guia/", views.guia_ciclo, name="guia_ciclo"),
    path("finca/", views.fincas, name="finca"),
    path("historial/", views.historial, name="historial"),
    path("diagnostico/<int:pk>/", views.detalle, name="detalle"),
    path("diagnostico/<int:pk>/eliminar/", views.eliminar, name="eliminar"),
    path("diagnostico/<int:pk>/reporte/", views.reporte, name="reporte"),
    path("", views.panel, name="inicio"),
]

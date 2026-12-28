from django.urls import path
from . import portal_views
from .pwa import manifest

urlpatterns = [
    path("manifest.webmanifest", manifest, name="portal-manifest"),
    path("", portal_views.inicio, name="portal-inicio"),
    path("login/", portal_views.iniciar_sesion, name="portal-login"),
    path("logout/", portal_views.cerrar_sesion, name="portal-logout"),
    path("guardia/ingresos/", portal_views.ingresos, name="portal-ingresos"),
    path("guardia/escaner/", portal_views.escaner, name="portal-escaner"),
    path("guardia/personas/ingreso/", portal_views.ingreso_persona, name="portal-ingreso-persona"),
    path("guardia/vehiculos/ingreso/", portal_views.ingreso_vehiculo, name="portal-ingreso-vehiculo"),
    path("guardia/salidas/", portal_views.salidas, name="portal-salidas"),
    path("guardia/movimientos/", portal_views.movimientos, name="portal-movimientos"),
    path("guardia/", portal_views.dashboard, name="portal-dashboard"),
]

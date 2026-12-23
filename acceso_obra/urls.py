
from django.urls import path, include
from rest_framework import routers

from .views import (
    PersonaAccesoViewSet,
    RegistroAccesoViewSet,
    RegistroVehiculoViewSet,
    ValidarQRAPIView,
    ConfirmarQRAPIView,
    BuscarPersonaAPIView,
    IngresoPersonaAPIView,
    SalidaPersonaAPIView,
    IngresoVehiculoAPIView,
    SalidaVehiculoAPIView,
    MovimientosActivosAPIView,
    MovimientosHoyAPIView,

)


router = routers.DefaultRouter()

router.register(
    r"PersonaAcceso",
    PersonaAccesoViewSet,
)

router.register(
    r"RegistroAcceso",
    RegistroAccesoViewSet,
)

router.register(
    r"RegistroVehiculo",
    RegistroVehiculoViewSet,
)


urlpatterns = [

    path(
        "qr/validar/",
        ValidarQRAPIView.as_view(),
        name="qr-validar",
    ),

    path(
        "qr/confirmar/",
        ConfirmarQRAPIView.as_view(),
        name="qr-confirmar",
    ),

    path("personas/buscar/", BuscarPersonaAPIView.as_view(), name="persona-buscar"),
    path("personas/ingreso/", IngresoPersonaAPIView.as_view(), name="persona-ingreso"),
    path("personas/salida/", SalidaPersonaAPIView.as_view(), name="persona-salida"),
    path("vehiculos/ingreso/", IngresoVehiculoAPIView.as_view(), name="vehiculo-ingreso"),
    path("vehiculos/salida/", SalidaVehiculoAPIView.as_view(), name="vehiculo-salida"),
    path("movimientos/activos/", MovimientosActivosAPIView.as_view(), name="movimientos-activos"),
    path("movimientos/hoy/", MovimientosHoyAPIView.as_view(), name="movimientos-hoy"),
    path("", include(router.urls)),
]

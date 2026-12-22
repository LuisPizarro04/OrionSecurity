
from django.urls import path, include
from rest_framework import routers

from .views import (
    PersonaAccesoViewSet,
    RegistroAccesoViewSet,
    RegistroVehiculoViewSet,
    ValidarQRAPIView,
    ConfirmarQRAPIView,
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

    path("", include(router.urls)),
]

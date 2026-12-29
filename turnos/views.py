from django.shortcuts import render
from rest_framework import routers, serializers, viewsets
from .serializers import *
from acceso_obra.permissions import SoloAdministrador


# Create your views here.


class TurnoViewSet(viewsets.ModelViewSet):
    queryset = Turno.objects.all()
    serializer_class = TurnoSerializer
    permission_classes = [SoloAdministrador]


class CambioTurnoViewSet(viewsets.ModelViewSet):
    queryset = CambioTurno.objects.all()
    serializer_class = CambioTurnoSerializer
    permission_classes = [SoloAdministrador]


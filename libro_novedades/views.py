from django.shortcuts import render
from rest_framework import routers, serializers, viewsets
from .serializers import *
from acceso_obra.permissions import SoloAdministrador


# Create your views here.


class NovedadDiariaViewSet(viewsets.ModelViewSet):
    queryset = NovedadDiaria.objects.all()
    serializer_class = NovedadDiariaSerializer
    permission_classes = [SoloAdministrador]


class ReporteIncidenteViewSet(viewsets.ModelViewSet):
    queryset = ReporteIncidente.objects.all()
    serializer_class = ReporteIncidenteSerializer
    permission_classes = [SoloAdministrador]


class ReporteGeneralViewSet(viewsets.ModelViewSet):
    queryset = ReporteGeneral.objects.all()
    serializer_class = ReporteGeneralSerializer
    permission_classes = [SoloAdministrador]


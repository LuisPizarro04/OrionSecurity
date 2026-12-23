
from rest_framework import status, viewsets

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied

from .models import (
    PersonaAcceso,
    RegistroAcceso,
    RegistroVehiculo,
)

from .serializers import (
    PersonaAccesoSerializer,
    RegistroAccesoSerializer,
    RegistroVehiculoSerializer,
    ValidarQRSerializer,
    ConfirmarQRSerializer,
)

from .permissions import (
    PermisosCRUD,
    EsGuardiaHabilitado,
)

from .services.autorizaciones import (
    validar_qr,
    confirmar_ingreso,
)


# CRUD EXISTENTES

class PersonaAccesoViewSet(viewsets.ModelViewSet):

    queryset = PersonaAcceso.objects.all()
    serializer_class = PersonaAccesoSerializer
    permission_classes = [PermisosCRUD]


class RegistroAccesoViewSet(viewsets.ModelViewSet):

    queryset = RegistroAcceso.objects.select_related(
        "persona",
        "guardia",
        "recinto",
        "autorizacion",
    )

    serializer_class = RegistroAccesoSerializer
    permission_classes = [PermisosCRUD]

    def perform_update(self, serializer):

        if serializer.instance.autorizacion_id:
            raise PermissionDenied(
                "Los registros generados mediante QR "
                "no pueden modificarse desde este endpoint."
            )

        serializer.save()

    def perform_destroy(self, instance):

        if instance.autorizacion_id:
            raise PermissionDenied(
                "Los registros generados mediante QR "
                "no pueden eliminarse."
            )

        instance.delete()


class RegistroVehiculoViewSet(viewsets.ModelViewSet):

    queryset = RegistroVehiculo.objects.all()
    serializer_class = RegistroVehiculoSerializer
    permission_classes = [PermisosCRUD]


# ENDPOINTS DE CONTROL QR

class QRBaseAPIView(APIView):

    authentication_classes = [
        SessionAuthentication,
    ]

    permission_classes = [
        IsAuthenticated,
        EsGuardiaHabilitado,
    ]

    def finalize_response(
        self,
        request,
        response,
        *args,
        **kwargs,
    ):

        response = super().finalize_response(
            request,
            response,
            *args,
            **kwargs,
        )

        response["Cache-Control"] = "no-store, private"

        return response


class ValidarQRAPIView(QRBaseAPIView):

    def post(self, request):

        serializer = ValidarQRSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        resultado = validar_qr(
            payload=serializer.validated_data["payload"],
            usuario=request.user,
        )

        if resultado["codigo"] == "no_autorizado":
            return Response(
                resultado,
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(
            resultado,
            status=status.HTTP_200_OK,
        )


class ConfirmarQRAPIView(QRBaseAPIView):

    def post(self, request):

        serializer = ConfirmarQRSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        resultado = confirmar_ingreso(
            payload=serializer.validated_data["payload"],
            usuario=request.user,
            identidad_confirmada=(
                serializer.validated_data[
                    "identidad_confirmada"
                ]
            ),
        )

        if resultado["exitoso"]:
            codigo_http = status.HTTP_201_CREATED

        elif resultado["codigo"] == "reintentar":
            codigo_http = (
                status.HTTP_503_SERVICE_UNAVAILABLE
            )

        elif resultado["codigo"] == "no_autorizado":
            codigo_http = status.HTTP_403_FORBIDDEN


        elif resultado["codigo"] in (

                "utilizado",

                "revocado",

                "expirado",

                "no_vigente",

                "inactivo",

                "recinto_incorrecto",

                "ingreso_duplicado",

        ):

            codigo_http = status.HTTP_409_CONFLICT

        elif resultado["codigo"] == "error":
            codigo_http = (
                status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        else:
            codigo_http = status.HTTP_400_BAD_REQUEST

        return Response(
            resultado,
            status=codigo_http,
        )

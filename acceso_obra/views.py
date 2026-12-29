from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from rest_framework.exceptions import ValidationError as APIValidationError
from .serializers import (
    BuscarPersonaSerializer, IngresoPersonaSerializer,
    IngresoVehiculoSerializer, SalidaMovimientoSerializer,
)
from .services.movimientos import (
    buscar_persona, registrar_ingreso_persona, registrar_ingreso_vehiculo,
    registrar_salida_persona, registrar_salida_vehiculo,
    obtener_movimientos_activos, obtener_movimientos_hoy,
)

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

from .alcance import limitar, personas_permitidas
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
    def get_queryset(self):
        return personas_permitidas(self.request.user)

    queryset = PersonaAcceso.objects.all()
    serializer_class = PersonaAccesoSerializer
    permission_classes = [PermisosCRUD]


class RegistroAccesoViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        return limitar(super().get_queryset(), self.request.user)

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
    def get_queryset(self):
        return limitar(super().get_queryset(), self.request.user)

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


# Endpoints operativos del portal



class MovimientoBaseAPIView(QRBaseAPIView):
    def ejecutar(self, servicio, usuario, datos=None):
        try:
            resultado = servicio(usuario=usuario, **(datos or {}))
        except DjangoValidationError as exc:
            raise APIValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from exc
        except DjangoPermissionDenied as exc:
            raise PermissionDenied(str(exc)) from exc

        codigo = resultado["codigo"]
        if resultado["exitoso"]:
            http = 201 if codigo == "ingreso_registrado" else 200
        else:
            http = {
                "persona_no_encontrada": 404,
                "registro_no_encontrado": 404,
                "ingreso_duplicado": 409,
                "salida_ya_registrada": 409,
                "fecha_entrada_invalida": 409,
                "persona_inactiva": 409,
                "requiere_qr": 409,
                "no_requiere_registro": 200,
                "reintentar": 503,
                "no_autorizado": 403,
            }.get(codigo, 400)
        return Response(resultado, status=http)


class MovimientoPostAPIView(MovimientoBaseAPIView):
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.ejecutar(self.servicio, request.user, serializer.validated_data)


class BuscarPersonaAPIView(MovimientoPostAPIView):
    serializer_class = BuscarPersonaSerializer
    servicio = staticmethod(buscar_persona)


class IngresoPersonaAPIView(MovimientoPostAPIView):
    serializer_class = IngresoPersonaSerializer
    servicio = staticmethod(registrar_ingreso_persona)


class IngresoVehiculoAPIView(MovimientoPostAPIView):
    serializer_class = IngresoVehiculoSerializer
    servicio = staticmethod(registrar_ingreso_vehiculo)


class SalidaPersonaAPIView(MovimientoPostAPIView):
    serializer_class = SalidaMovimientoSerializer
    servicio = staticmethod(registrar_salida_persona)


class SalidaVehiculoAPIView(MovimientoPostAPIView):
    serializer_class = SalidaMovimientoSerializer
    servicio = staticmethod(registrar_salida_vehiculo)


class MovimientosActivosAPIView(MovimientoBaseAPIView):
    def get(self, request):
        return self.ejecutar(obtener_movimientos_activos, request.user)


class MovimientosHoyAPIView(MovimientoBaseAPIView):
    def get(self, request):
        return self.ejecutar(obtener_movimientos_hoy, request.user)


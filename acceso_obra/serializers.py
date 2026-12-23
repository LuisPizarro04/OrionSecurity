
from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from .services.identificaciones import normalizar_identificacion
from .services.integridad import conflicto_unicidad

from .models import (
    PersonaAcceso,
    RegistroAcceso,
    RegistroVehiculo,
)


class PersonaAccesoSerializer(serializers.ModelSerializer):

    class Meta:
        model = PersonaAcceso
        fields = "__all__"
        read_only_fields = ("identificacion_normalizada",)

    def validate_identificacion(self, value):
        try:
            normalizada = normalizar_identificacion(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        qs = PersonaAcceso.objects.filter(identificacion_normalizada=normalizada)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Ya existe una persona con esta identificación.")
        return value

    def _guardar(self, metodo, *args):
        try:
            with transaction.atomic():
                return metodo(*args)
        except IntegrityError as exc:
            for campo in ("identificacion", "identificacion_normalizada"):
                if conflicto_unicidad(exc, f"acceso_obra_personaacceso_{campo}_key",
                                      f"acceso_obra_personaacceso.{campo}"):
                    raise serializers.ValidationError({"identificacion": "Ya existe una persona con esta identificación."}) from exc
            raise

    def create(self, validated_data):
        return self._guardar(super().create, validated_data)

    def update(self, instance, validated_data):
        return self._guardar(super().update, instance, validated_data)


class RegistroAccesoSerializer(serializers.ModelSerializer):

    persona = PersonaAccesoSerializer(read_only=True)

    persona_id = serializers.PrimaryKeyRelatedField(
        source="persona",
        queryset=PersonaAcceso.objects.all(),
        write_only=True,
    )

    class Meta:
        model = RegistroAcceso
        fields = "__all__"

        read_only_fields = (
            "autorizacion",
            "guardia",
            "guardia_salida",
            "recinto",
            "fecha_hora_entrada",
            "fecha_hora_salida",
        )

    def validate_metodo_verificacion(self, value):
        if value == "qr":
            raise serializers.ValidationError(
                "Los ingresos mediante QR deben registrarse "
                "utilizando el endpoint de confirmación."
            )

        return value


class RegistroVehiculoSerializer(serializers.ModelSerializer):

    class Meta:
        model = RegistroVehiculo
        fields = "__all__"

        read_only_fields = (
            "recinto",
            "guardia",
            "guardia_salida",
            "fecha_hora_entrada",
            "fecha_hora_salida",
        )


# SERIALIZADORES PARA CONTROL DE ACCESO QR

class ValidarQRSerializer(serializers.Serializer):

    payload = serializers.CharField(
        max_length=256,
        trim_whitespace=False,
    )


class ConfirmarQRSerializer(ValidarQRSerializer):

    identidad_confirmada = serializers.JSONField(
        required=True,
    )

    def validate_identidad_confirmada(self, value):

        if type(value) is not bool:
            raise serializers.ValidationError(
                "Debe proporcionar un valor booleano."
            )

        return value


# Solicitudes del portal del guardia
class BuscarPersonaSerializer(serializers.Serializer):
    identificacion = serializers.CharField(max_length=50)


class IngresoBaseSerializer(serializers.Serializer):
    motivo_visita = serializers.ChoiceField(choices=(
        "entrevista", "contratacion", "entrega_material", "visita_general",
    ))
    autorizado_por = serializers.CharField(max_length=100)
    comentario = serializers.CharField(required=False, allow_blank=True, default="")


class IngresoPersonaSerializer(IngresoBaseSerializer):
    identificacion = serializers.CharField(max_length=50)
    nombre = serializers.CharField(max_length=100, required=False)
    tipo_persona = serializers.ChoiceField(
        choices=("visitante", "proveedor", "empleado"), required=False,
    )
    empresa = serializers.CharField(max_length=100, required=False, allow_blank=True, allow_null=True)


class IngresoVehiculoSerializer(IngresoBaseSerializer):
    patente = serializers.CharField(max_length=30)
    persona = serializers.CharField(max_length=200)
    tipo_vehiculo = serializers.ChoiceField(choices=RegistroVehiculo.TIPO_VEHICULO_CHOICES)
    empresa = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)


class SalidaMovimientoSerializer(serializers.Serializer):
    registro_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)

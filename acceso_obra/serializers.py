
from rest_framework import serializers

from .models import (
    PersonaAcceso,
    RegistroAcceso,
    RegistroVehiculo,
)


class PersonaAccesoSerializer(serializers.ModelSerializer):

    class Meta:
        model = PersonaAcceso
        fields = "__all__"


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

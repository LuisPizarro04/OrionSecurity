
from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.decorators import display

from .models import (
    Recinto,
    PersonaAcceso,
    AutorizacionAcceso,
    RegistroAcceso,
    RegistroVehiculo,
    EventoAccesoQR,
)


@admin.register(Recinto)
class RecintoAdmin(ModelAdmin):
    list_display = (
        "nombre",
        "codigo",
        "direccion",
        "activo",
    )
    list_filter = ("activo",)
    search_fields = ("nombre", "codigo", "direccion")
    ordering = ("nombre",)
    readonly_fields = ("created_at",)


@admin.register(PersonaAcceso)
class PersonaAccesoAdmin(ModelAdmin):
    list_display = (
        "nombre",
        "identificacion",
        "tipo_persona",
        "empresa",
        "telefono",
        "activo",
    )
    list_filter = ("tipo_persona", "activo", "empresa")
    search_fields = (
        "nombre",
        "identificacion",
        "empresa",
        "telefono",
    )
    ordering = ("nombre",)


@admin.register(AutorizacionAcceso)
class AutorizacionAccesoAdmin(ModelAdmin):
    list_display = (
        "persona",
        "recinto",
        "vigencia_desde",
        "vigencia_hasta",
        "mostrar_estado",
        "mostrar_estado_envio",
        "creada_por",
    )

    list_filter = ("recinto", "estado_envio", "vigencia_desde")

    search_fields = (
        "persona__nombre",
        "persona__identificacion",
        "recinto__nombre",
        "motivo",
    )

    autocomplete_fields = ("persona", "recinto")

    list_select_related = (
        "persona",
        "recinto",
        "creada_por",
    )

    ordering = ("-created_at",)

    date_hierarchy = "vigencia_desde"

    readonly_fields = (
        "id",
        "creada_por",
        "created_at",
        "mostrar_estado",
        "consumida_at",
        "revocada_at",
        "revocada_por",
        "estado_envio",
        "whatsapp_message_id",
        "enviada_at",
    )

    fieldsets = (
        (
            "Datos de autorización",
            {
                "fields": (
                    "persona",
                    "recinto",
                    "motivo",
                ),
            },
        ),
        (
            "Período autorizado",
            {
                "fields": (
                    "vigencia_desde",
                    "vigencia_hasta",
                ),
            },
        ),
        (
            "Estado de autorización",
            {
                "fields": (
                    "mostrar_estado",
                    "consumida_at",
                    "revocada_at",
                    "revocada_por",
                ),
            },
        ),
        (
            "Envío por WhatsApp",
            {
                "fields": (
                    "estado_envio",
                    "whatsapp_message_id",
                    "enviada_at",
                ),
                "classes": ("collapse",),
            },
        ),
        (
            "Información de auditoría",
            {
                "fields": (
                    "id",
                    "creada_por",
                    "created_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    @display(
        description="Estado",
        label={
            "Programada": "info",
            "Vigente": "success",
            "Utilizada": "info",
            "Expirada": "warning",
            "Revocada": "danger",
        },
    )
    def mostrar_estado(self, obj):
        if obj is None or not obj.vigencia_desde or not obj.vigencia_hasta:
            return "Sin definir"

        return obj.estado.capitalize()

    @display(
        description="WhatsApp",
        label={
            "Pendiente": "warning",
            "Enviado": "success",
            "Error de envío": "danger",
        },
    )
    def mostrar_estado_envio(self, obj):
        return obj.get_estado_envio_display()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creada_por = request.user

        super().save_model(request, obj, form, change)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)

        if obj and (
            obj.token_hash
            or obj.consumida_at
            or obj.revocada_at
        ):
            return fields + (
                "persona",
                "recinto",
                "vigencia_desde",
                "vigencia_hasta",
                "motivo",
            )

        return fields

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(ModelAdmin):
    list_display = (
        "persona",
        "recinto",
        "guardia",
        "motivo_visita",
        "fecha_hora_entrada",
        "fecha_hora_salida",
        "metodo_verificacion",
        "autorizado_por",
    )

    list_filter = (
        "recinto",
        "metodo_verificacion",
        "motivo_visita",
        "fecha_hora_entrada",
    )

    search_fields = (
        "persona__nombre",
        "persona__identificacion",
        "autorizado_por",
    )

    list_select_related = (
        "persona",
        "recinto",
        "guardia",
    )

    ordering = ("-fecha_hora_entrada",)

    readonly_fields = ("autorizacion",)

    def has_change_permission(self, request, obj=None):
        if obj and obj.autorizacion_id:
            return False

        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is None or obj.autorizacion_id:
            return False

        return super().has_delete_permission(request, obj)


@admin.register(RegistroVehiculo)
class RegistroVehiculoAdmin(ModelAdmin):
    list_display = (
        "persona",
        "motivo_visita",
        "patente",
        "tipo_vehiculo",
        "fecha_hora_entrada",
        "fecha_hora_salida",
        "autorizado_por",
    )

    list_filter = ("tipo_vehiculo",)

    search_fields = ("persona", "patente")

    ordering = ("-fecha_hora_entrada",)


@admin.register(EventoAccesoQR)
class EventoAccesoQRAdmin(ModelAdmin):
    list_display = (
        "fecha_hora",
        "accion",
        "resultado",
        "usuario",
        "guardia",
        "recinto",
        "autorizacion",
    )

    list_filter = (
        "accion",
        "resultado",
        "recinto",
        "fecha_hora",
    )

    search_fields = (
        "usuario__username",
        "autorizacion__persona__nombre",
        "autorizacion__persona__identificacion",
    )

    list_select_related = (
        "usuario",
        "guardia",
        "recinto",
        "autorizacion__persona",
        "autorizacion__recinto",
    )

    ordering = ("-fecha_hora",)

    readonly_fields = (
        "autorizacion",
        "usuario",
        "guardia",
        "recinto",
        "accion",
        "resultado",
        "detalle",
        "fecha_hora",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

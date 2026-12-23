
from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.decorators import display
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse
from django.urls import path
from .importacion_admin import vista_importacion, descargar_plantilla

from .services.autorizaciones import (
    emitir_qr,
    revocar_autorizacion,
)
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
        "hora_apertura",
        "hora_cierre",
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
        "es_interno",
        "empresa",
        "telefono",
        "activo",
    )

    list_filter = (
        "tipo_persona",
        "es_interno",
        "activo",
    )
    search_fields = (
        "nombre",
        "identificacion",
        "empresa",
        "telefono",
    )
    ordering = ("nombre",)
    readonly_fields = ("identificacion_normalizada",)


@admin.register(AutorizacionAcceso)
class AutorizacionAccesoAdmin(ModelAdmin):
    change_list_template = "admin/acceso_obra/autorizacionacceso/change_list.html"

    def get_urls(self):
        return [
            path("importar/", self.admin_site.admin_view(self.importar_excel),
                 name="acceso_obra_autorizacionacceso_importar"),
            path("plantilla/", self.admin_site.admin_view(descargar_plantilla),
                 name="acceso_obra_autorizacionacceso_plantilla"),
        ] + super().get_urls()

    def importar_excel(self, request):
        return vista_importacion(self, request)

    list_display = (
        "persona",
        "recinto",
        "vigencia_desde",
        "vigencia_hasta",
        "mostrar_estado",
        "mostrar_estado_envio",
        "creada_por",
    )
    actions = (
        "generar_qr",
        "regenerar_qr",
        "revocar_qr",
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

    @admin.action(
        description="Revocar autorización de acceso",
        permissions=["change"],
    )
    def revocar_qr(self, request, queryset):

        if queryset.count() != 1:
            self.message_user(
                request,
                "Debes seleccionar exactamente una autorización.",
                level=messages.WARNING,
            )
            return

        autorizacion = queryset.first()

        if not self.has_change_permission(
                request,
                autorizacion,
        ):
            raise PermissionDenied

        try:
            revocar_autorizacion(
                autorizacion_id=autorizacion.pk,
                usuario=request.user,
            )

        except ValidationError as exc:
            self.message_user(
                request,
                " ".join(exc.messages),
                level=messages.ERROR,
            )
            return

        self.message_user(
            request,
            "Autorización revocada correctamente.",
            level=messages.SUCCESS,
        )

    @admin.action(
        description="Generar y descargar QR",
        permissions=["change"],
    )
    def generar_qr(self, request, queryset):
        return self._procesar_emision_qr(
            request,
            queryset,
            reemitir=False,
        )

    @admin.action(
        description="Regenerar QR (invalida el anterior)",
        permissions=["change"],
    )
    def regenerar_qr(self, request, queryset):
        return self._procesar_emision_qr(
            request,
            queryset,
            reemitir=True,
        )

    def _procesar_emision_qr(
            self,
            request,
            queryset,
            *,
            reemitir=False,
    ):
        if queryset.count() != 1:
            self.message_user(
                request,
                "Debes seleccionar exactamente una autorización.",
                level=messages.WARNING,
            )
            return None

        autorizacion = queryset.first()

        if not self.has_change_permission(request, autorizacion):
            raise PermissionDenied

        try:
            imagen = emitir_qr(
                autorizacion_id=autorizacion.pk,
                usuario=request.user,
                reemitir=reemitir,
            )

        except ValidationError as exc:
            self.message_user(
                request,
                " ".join(exc.messages),
                level=messages.ERROR,
            )
            return None

        imagen.seek(0)

        response = FileResponse(
            imagen,
            as_attachment=True,
            filename=f"orion_qr_{autorizacion.pk}.png",
            content_type="image/png",
        )

        response["Cache-Control"] = "no-store, private"

        return response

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
        "guardia_salida",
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
        "patente",
        "tipo_vehiculo",
        "es_interno",
        "recinto",
        "guardia",
        "motivo_visita",
        "fecha_hora_entrada",
        "fecha_hora_salida",
        "guardia_salida",
        "autorizado_por",
    )

    list_filter = (
        "recinto",
        "es_interno",
        "tipo_vehiculo",
        "motivo_visita",
        "fecha_hora_entrada",
    )

    search_fields = (
        "persona",
        "patente",
        "empresa",
    )

    autocomplete_fields = (
        "recinto",
        "guardia",
        "guardia_salida",
    )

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


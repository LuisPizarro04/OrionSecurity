
from django.contrib import admin
from django.conf import settings
from django.db import IntegrityError, OperationalError
from django.template.response import TemplateResponse
from .services.whatsapp import enviar_autorizacion
from unfold.admin import ModelAdmin
from unfold.decorators import display
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse
from django.urls import path
from .importacion_admin import vista_importacion, descargar_plantilla
from .admin_alcance import AlcanceAdminMixin
from .alcance import es_admin, es_supervisor
from .models import SupervisorRecinto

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
    IntentoEnvioWhatsApp,
)


@admin.register(Recinto)
class RecintoAdmin(AlcanceAdminMixin, ModelAdmin):
    campo_recinto = "pk"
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
class PersonaAccesoAdmin(AlcanceAdminMixin, ModelAdmin):
    campo_recinto = "persona"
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
class AutorizacionAccesoAdmin(AlcanceAdminMixin, ModelAdmin):
    modo = "autorizacion"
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
        "simular_whatsapp",
        "enviar_whatsapp",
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

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not settings.ORION_WHATSAPP_REAL_ENABLED:
            actions.pop("enviar_whatsapp", None)
        return actions

    @admin.action(description="Simular envío WhatsApp (sin enviar)", permissions=["change"])
    def simular_whatsapp(self, request, queryset):
        return self._procesar_whatsapp(request, queryset, simular=True)

    @admin.action(description="Enviar QR por WhatsApp", permissions=["change"])
    def enviar_whatsapp(self, request, queryset):
        if not settings.ORION_WHATSAPP_REAL_ENABLED:
            raise PermissionDenied("Los envíos reales están deshabilitados.")
        if queryset.count() > 10:
            self.message_user(request, "Selecciona hasta 10 autorizaciones por lote.", messages.WARNING)
            return
        if request.POST.get("confirmar_envio") != "si":
            autorizaciones = list(queryset.select_related("persona", "recinto"))
            return TemplateResponse(request,
                "admin/acceso_obra/autorizacionacceso/confirmar_whatsapp.html",
                {**self.admin_site.each_context(request), "opts": self.model._meta,
                 "title": "Confirmar envío de QR por WhatsApp", "autorizaciones": autorizaciones})
        return self._procesar_whatsapp(request, queryset, simular=False)

    def _procesar_whatsapp(self, request, queryset, *, simular):
        if queryset.count() > 10:
            self.message_user(request, "Selecciona hasta 10 autorizaciones por lote.", messages.WARNING)
            return
        autorizaciones = list(queryset.order_by("pk"))
        if any(not self.has_change_permission(request, obj) for obj in autorizaciones):
            raise PermissionDenied
        exitos = 0
        omitidas = 0
        fallos = 0
        sin_procesar = 0
        for i, obj in enumerate(autorizaciones):
            try:
                intento = enviar_autorizacion(obj.pk, request.user, simular=simular)
            except ValidationError as exc:
                omitidas += 1
                self.message_user(request, f"{obj.pk}: " + " ".join(exc.messages), messages.WARNING)
                continue
            except (IntegrityError, OperationalError):
                fallos += 1
                sin_procesar = len(autorizaciones) - i - 1
                self.message_user(request, "Conflicto de base de datos. Comprueba el historial antes de reintentar.",
                                  messages.ERROR)
                break
            if intento.estado in (IntentoEnvioWhatsApp.Estado.SIMULADO,
                                   IntentoEnvioWhatsApp.Estado.ACEPTADO):
                exitos += 1
            else:
                fallos += 1
                sin_procesar = len(autorizaciones) - i - 1
                self.message_user(request, f"Intento {intento.pk}: {intento.get_estado_display()} ({intento.codigo}). "
                                  "Se detuvo el lote; revisa el historial antes de continuar.", messages.ERROR)
                break
        self.message_user(request,
            f"{'Simulados' if simular else 'Aceptados por Meta'}: {exitos}. Omitidos: {omitidas}. "
            f"Fallos: {fallos}. No procesados: {sin_procesar}.",
            messages.SUCCESS if not (fallos or omitidas) else messages.WARNING)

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
            "Aceptado por Meta": "success",
            "Procesando": "info",
            "Resultado incierto": "danger",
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

        if obj and es_supervisor(request.user):
            fields = fields + ("persona", "recinto")

        if obj and (
            obj.token_hash
            or obj.consumida_at
            or obj.revocada_at
        ):
            return tuple(dict.fromkeys(fields + (
                "persona",
                "recinto",
                "vigencia_desde",
                "vigencia_hasta",
                "motivo",
            )))

        return fields

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(AlcanceAdminMixin, ModelAdmin):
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
class RegistroVehiculoAdmin(AlcanceAdminMixin, ModelAdmin):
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
class EventoAccesoQRAdmin(AlcanceAdminMixin, ModelAdmin):
    campo_recinto = "evento"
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



@admin.register(IntentoEnvioWhatsApp)
class IntentoEnvioWhatsAppAdmin(AlcanceAdminMixin, ModelAdmin):
    campo_recinto = "autorizacion__recinto"
    list_display = ("id", "autorizacion", "usuario", "simulacion", "estado", "codigo",
                    "telefono_final", "creado_at", "finalizado_at")
    list_select_related = ("autorizacion__persona", "autorizacion__recinto", "usuario")
    list_filter = ("estado", "simulacion", "creado_at")
    search_fields = ("id", "autorizacion__persona__nombre", "whatsapp_message_id", "codigo")
    readonly_fields = tuple(f.name for f in IntentoEnvioWhatsApp._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupervisorRecinto)
class SupervisorRecintoAdmin(ModelAdmin):
    list_display = ("usuario", "mostrar_recintos", "activo")
    list_filter = ("activo", "recintos")
    search_fields = ("usuario__username", "usuario__email")
    filter_horizontal = ("recintos",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("usuario").prefetch_related("recintos")

    @admin.display(description="Recintos asignados")
    def mostrar_recintos(self, obj):
        return ", ".join(r.nombre for r in obj.recintos.all()) or "Sin asignar"

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "usuario":
            kwargs["queryset"] = db_field.remote_field.model.objects.filter(is_staff=True, is_superuser=False).order_by("username")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_module_permission(self, request):
        return es_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return es_admin(request.user)

    has_change_permission = has_view_permission
    has_delete_permission = has_view_permission

    def has_add_permission(self, request):
        return es_admin(request.user)

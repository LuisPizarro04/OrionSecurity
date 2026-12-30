"""Unfold con una lista cerrada de rutas para perfiles no administrativos."""
from functools import wraps
from django.contrib import admin
from django.contrib.admin import sites
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from unfold.apps import DefaultAppConfig
from unfold.sites import UnfoldAdminSite

SUPERVISOR_MODELOS = {
    "acceso_obra.recinto", "acceso_obra.personaacceso", "acceso_obra.autorizacionacceso",
    "acceso_obra.registroacceso", "acceso_obra.registrovehiculo", "acceso_obra.eventoaccesoqr",
    "acceso_obra.intentoenviowhatsapp",
}
LECTURA = {"changelist", "change"}
BASICOS = {"index", "login", "logout", "password_change", "password_change_done", "app_list", "jsi18n"}


class OrionAdminSite(UnfoldAdminSite):
    def admin_view(self, view, cacheable=False):
        original = super().admin_view(view, cacheable)
        @wraps(original)
        def acceso(request, *args, **kwargs):
            from acceso_obra.alcance import es_admin, es_supervisor
            if self.has_permission(request) and not es_admin(request.user):
                nombre = request.resolver_match.url_name if request.resolver_match else ""
                if nombre not in BASICOS:
                    permitidas = {"autocomplete", "orion_reportes", "orion_alertas",
                                  "acceso_obra_autorizacionacceso_importar",
                                  "acceso_obra_autorizacionacceso_plantilla",
                                  "acceso_obra_autorizacionacceso_add"}
                    permitidas.update(f"{m.replace('.', '_')}_{s}" for m in SUPERVISOR_MODELOS for s in LECTURA)
                    if not es_supervisor(request.user) or nombre not in permitidas:
                        raise PermissionDenied
                    if nombre == "autocomplete" and (request.GET.get("app_label"), request.GET.get("model_name"), request.GET.get("field_name")) not in {("acceso_obra", "autorizacionacceso", "persona"), ("acceso_obra", "autorizacionacceso", "recinto")}:
                        raise PermissionDenied
            return original(request, *args, **kwargs)
        return acceso

    def get_app_list(self, request, app_label=None):
        from acceso_obra.alcance import es_admin, es_supervisor
        apps = super().get_app_list(request, app_label)
        if es_admin(request.user):
            return apps
        if not es_supervisor(request.user):
            return []
        for app in apps:
            app["models"] = [m for m in app["models"]
                             if f'{app["app_label"]}.{m["object_name"].lower()}' in SUPERVISOR_MODELOS]
        return [a for a in apps if a["models"]]

    def each_context(self, request):
        from acceso_obra.alcance import es_admin
        context = super().each_context(request)
        if not es_admin(request.user):
            # Unfold cachea búsquedas por usuario; no usar esa caché con asignaciones revocables.
            context["sidebar_show_search"] = False
            context["sidebar_command_search"] = False
            context["show_history"] = False
        return context


class OrionUnfoldConfig(DefaultAppConfig):
    name = "unfold"
    default = False

    def ready(self):
        site = OrionAdminSite()
        admin.site = site
        sites.site = site

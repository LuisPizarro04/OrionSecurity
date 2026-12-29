"""Aplicar permisos de supervisor también a formularios, consultas y acciones."""
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from .alcance import (
    es_admin, es_supervisor, recintos_permitidos, personas_permitidas,
    limitar, eventos_permitidos,
)


class AlcanceAdminMixin:
    modo = "lectura"
    campo_recinto = "recinto"

    def _permitidos(self, qs, usuario):
        if self.campo_recinto == "persona":
            return qs.filter(pk__in=personas_permitidas(usuario).values("pk"))
        if self.campo_recinto == "evento":
            return eventos_permitidos(qs, usuario)
        return limitar(qs, usuario, self.campo_recinto)

    def get_queryset(self, request):
        return self._permitidos(super().get_queryset(request), request.user)

    def has_module_permission(self, request):
        return es_admin(request.user) or es_supervisor(request.user)

    def _obj_permitido(self, request, obj):
        return es_supervisor(request.user) and (
            obj is None or self._permitidos(self.model.objects.filter(pk=obj.pk), request.user).exists()
        )

    def has_view_permission(self, request, obj=None):
        if es_admin(request.user):
            return super().has_view_permission(request, obj)
        return self._obj_permitido(request, obj)

    def has_change_permission(self, request, obj=None):
        if es_admin(request.user):
            return super().has_change_permission(request, obj)
        return self.modo == "autorizacion" and self._obj_permitido(request, obj)

    def has_add_permission(self, request):
        if es_admin(request.user):
            return super().has_add_permission(request)
        return self.modo == "autorizacion" and es_supervisor(request.user)

    def has_delete_permission(self, request, obj=None):
        return es_admin(request.user) and super().has_delete_permission(request, obj)

    def get_list_filter(self, request):
        filtros = super().get_list_filter(request)
        if es_admin(request.user):
            return filtros
        return tuple((f, admin.RelatedOnlyFieldListFilter) if f == "recinto" else f for f in filtros)

    def lookup_allowed(self, lookup, value, request=None):
        if request is None or es_admin(request.user):
            return super().lookup_allowed(lookup, value, request)
        # Solo filtros publicados. Evita sondas sobre relaciones inversas o campos
        # ocultos, incluso para personas que también están en otras obras.
        campos = set(self.list_filter)
        if self.date_hierarchy:
            campos.add(self.date_hierarchy)
        sufijos = ("", "__exact", "__id__exact", "__isnull", "__gte", "__lt",
                  "__lte", "__gt", "__year", "__month", "__day")
        if lookup not in {campo + sufijo for campo in campos for sufijo in sufijos}:
            return False
        return super().lookup_allowed(lookup, value, request)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not es_admin(request.user):
            if db_field.name == "recinto":
                kwargs["queryset"] = recintos_permitidos(request.user).filter(activo=True)
            elif db_field.name == "persona" and self.modo == "autorizacion":
                kwargs["queryset"] = personas_permitidas(request.user).filter(activo=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not es_admin(request.user):
            if (self.modo != "autorizacion" or not es_supervisor(request.user)
                    or not recintos_permitidos(request.user).filter(pk=obj.recinto_id).exists()
                    or not personas_permitidas(request.user).filter(pk=obj.persona_id).exists()):
                raise PermissionDenied
            if change and not self._permitidos(self.model.objects.filter(pk=obj.pk), request.user).exists():
                raise PermissionDenied
        return super().save_model(request, obj, form, change)

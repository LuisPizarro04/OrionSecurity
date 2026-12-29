
from rest_framework.permissions import (
    BasePermission,
    DjangoModelPermissions,
)

from .services.autorizaciones import obtener_guardia
from .alcance import es_admin, es_supervisor


class PermisosCRUD(DjangoModelPermissions):
    def has_permission(self, request, view):
        if es_admin(request.user):
            return super().has_permission(request, view)
        return es_supervisor(request.user) and request.method in ("GET", "HEAD", "OPTIONS")


    perms_map = {
        "GET": [
            "%(app_label)s.view_%(model_name)s"
        ],
        "OPTIONS": [
            "%(app_label)s.view_%(model_name)s"
        ],
        "HEAD": [
            "%(app_label)s.view_%(model_name)s"
        ],
        "POST": [
            "%(app_label)s.add_%(model_name)s"
        ],
        "PUT": [
            "%(app_label)s.change_%(model_name)s"
        ],
        "PATCH": [
            "%(app_label)s.change_%(model_name)s"
        ],
        "DELETE": [
            "%(app_label)s.delete_%(model_name)s"
        ],
    }


class EsGuardiaHabilitado(BasePermission):

    message = (
        "Debes ser un guardia activo "
        "con un recinto habilitado."
    )

    def has_permission(self, request, view):

        return obtener_guardia(
            request.user
        ) is not None



class SoloAdministrador(BasePermission):
    def has_permission(self, request, view):
        return es_admin(request.user)

"""Política de acceso por recinto; ninguna asignación implica acceso global."""
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from .models import SupervisorRecinto, Recinto, PersonaAcceso, RegistroAcceso, AutorizacionAcceso


def es_admin(user):
    return bool(user.is_authenticated and user.is_active and user.is_superuser)


def es_supervisor(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff and not user.is_superuser
                and SupervisorRecinto.objects.filter(usuario=user, activo=True).exists())


def puede_administrar(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff
                and (es_admin(user) or es_supervisor(user)))


def recintos_permitidos(user):
    if es_admin(user):
        return Recinto.objects.all()
    if not es_supervisor(user):
        return Recinto.objects.none()
    return Recinto.objects.filter(supervisores__usuario=user, supervisores__activo=True)


def exigir_recinto(user, recinto_id):
    if not recintos_permitidos(user).filter(pk=recinto_id).exists():
        raise PermissionDenied("No tienes acceso al recinto seleccionado.")


def limitar(qs, user, campo="recinto"):
    if es_admin(user):
        return qs
    return qs.filter(**{campo + "__in": recintos_permitidos(user)})


def personas_permitidas(user):
    qs = PersonaAcceso.objects.all()
    if es_admin(user):
        return qs
    recintos = recintos_permitidos(user)
    # Personas son globales, pero el supervisor solo consulta las vinculadas a sus obras.
    return qs.filter(Q(pk__in=RegistroAcceso.objects.filter(recinto__in=recintos).values("persona_id"))
                     | Q(pk__in=AutorizacionAcceso.objects.filter(recinto__in=recintos).values("persona_id")))


def eventos_permitidos(qs, user):
    if es_admin(user):
        return qs
    ids = recintos_permitidos(user)
    # Un intento con QR de otra obra puede contener una autorización ajena.
    return qs.filter(recinto__in=ids).filter(Q(autorizacion__isnull=True) | Q(autorizacion__recinto__in=ids))


def exigir_autorizaciones(user):
    if not puede_administrar(user):
        raise PermissionDenied("No tienes permisos para administrar autorizaciones.")

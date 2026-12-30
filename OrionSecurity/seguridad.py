"""Controles de exposición y respuestas del piloto V1."""
from django.conf import settings
from django.http import HttpResponseNotFound, JsonResponse
from django.db import connection, DatabaseError
from django.utils.cache import add_never_cache_headers
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

# Solo las operaciones que usa la interfaz de guardia. La autorización de cada
# operación sigue en DRF y en los servicios; una ruta permitida no concede acceso.
API_PORTAL = frozenset({
    "qr-validar", "qr-confirmar", "persona-buscar", "persona-ingreso",
    "persona-salida", "vehiculo-ingreso", "vehiculo-salida",
    "movimientos-activos", "movimientos-hoy",
})


class SeguridadPilotoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # No conservar datos personales o credenciales en proxies/navegadores.
        if not request.path_info.startswith(settings.STATIC_URL):
            add_never_cache_headers(response)
        response.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if settings.PRODUCTION and request.path_info.startswith("/api/"):
            match = request.resolver_match
            if (not request.path_info.startswith("/api/v1/acceso_obra/")
                    or not match or match.url_name not in API_PORTAL):
                return HttpResponseNotFound("No disponible.")


def respuesta_bloqueo(request, credentials=None, *args, **kwargs):
    from django.shortcuts import render
    response = render(request, "orion/login_bloqueado.html", status=429)
    add_never_cache_headers(response)
    return response


@never_cache
@require_safe
def salud(request):
    """Readiness mínima para Azure: no revela versiones, nombres ni excepciones."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"estado": "no_disponible"}, status=503)
    return JsonResponse({"estado": "ok"})

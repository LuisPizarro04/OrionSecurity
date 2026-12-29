"""Cierre de sesión administrativo, independiente del destino del portal."""
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST


@never_cache
@csrf_protect
@require_POST
def cerrar_sesion_admin(request):
    autenticado = request.user.is_authenticated
    logout(request)
    if autenticado:
        messages.success(request, "Sesión cerrada correctamente.")
    # Ignorar cualquier parámetro next: el destino siempre es el admin.
    return redirect("admin:login")

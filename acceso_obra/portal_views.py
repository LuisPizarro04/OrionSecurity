from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from .services.autorizaciones import obtener_guardia
from .services.movimientos import obtener_movimientos_activos
from .services.jornada import evaluar_jornada


@never_cache
@require_safe
def inicio(request):
    return redirect("portal-dashboard" if request.user.is_authenticated else "portal-login")


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def iniciar_sesion(request):
    if request.user.is_authenticated and obtener_guardia(request.user):
        return redirect("portal-dashboard")
    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        usuario = form.get_user()
        if obtener_guardia(usuario) is None:
            form.add_error(None, "No tienes un perfil de guardia con recinto habilitado.")
        else:
            login(request, usuario)
            return redirect("portal-dashboard")
    return render(request, "acceso_obra/login.html", {"form": form})


@never_cache
@csrf_protect
@require_POST
def cerrar_sesion(request):
    autenticado = request.user.is_authenticated
    logout(request)
    if autenticado:
        messages.success(request, "Sesión cerrada correctamente.")
    return redirect("portal-login")


@never_cache
@require_safe
def dashboard(request):
    if not request.user.is_authenticated:
        return redirect("portal-login")
    guardia = obtener_guardia(request.user)
    if guardia is None:
        return render(request, "acceso_obra/acceso_denegado.html", status=403)
    return render(request, "acceso_obra/dashboard.html", {
        "guardia": guardia,
        "recinto": guardia.recinto_asignado,
        "jornada": evaluar_jornada(guardia.recinto_asignado),
        "resumen": obtener_movimientos_activos(request.user)["resumen"],
    })


@never_cache
@require_safe
def escaner(request):
    if not request.user.is_authenticated:
        return redirect("portal-login")
    guardia = obtener_guardia(request.user)
    if guardia is None:
        return render(request, "acceso_obra/acceso_denegado.html", status=403)
    return render(request, "acceso_obra/escaner.html", {"guardia": guardia, "recinto": guardia.recinto_asignado})


from .models import RegistroVehiculo


def _pagina_ingreso(request, plantilla):
    if not request.user.is_authenticated:
        return redirect("portal-login")
    guardia = obtener_guardia(request.user)
    if guardia is None:
        return render(request, "acceso_obra/acceso_denegado.html", status=403)
    return render(request, plantilla, {
        "guardia": guardia, "recinto": guardia.recinto_asignado,
        "tipos_vehiculo": RegistroVehiculo.TIPO_VEHICULO_CHOICES,
    })


@never_cache
@require_safe
def ingreso_persona(request):
    return _pagina_ingreso(request, "acceso_obra/ingreso_persona.html")


@never_cache
@require_safe
def ingreso_vehiculo(request):
    return _pagina_ingreso(request, "acceso_obra/ingreso_vehiculo.html")


@never_cache
@require_safe
def salidas(request):
    return _pagina_ingreso(request, "acceso_obra/salidas.html")


@never_cache
@require_safe
def movimientos(request):
    return _pagina_ingreso(request, "acceso_obra/movimientos.html")


@never_cache
@require_safe
def ingresos(request):
    return _pagina_ingreso(request, "acceso_obra/ingresos.html")

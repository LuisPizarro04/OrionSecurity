"""Menú Unfold basado en los modelos que el usuario puede consultar."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import escape
from acceso_obra.alcance import puede_administrar

GRUPOS = (
    ("Control de acceso", (
        ("acceso_obra.recinto", "Recintos", "location_on"),
        ("acceso_obra.personaacceso", "Personas autorizadas", "groups"),
        ("acceso_obra.autorizacionacceso", "Autorizaciones", "qr_code_2"),
        ("acceso_obra.registroacceso", "Registros de personas", "badge"),
        ("acceso_obra.registrovehiculo", "Registros de vehículos", "directions_car"),
    )),
    ("Auditoría y comunicaciones", (
        ("acceso_obra.eventoaccesoqr", "Eventos QR", "qr_code_scanner"),
        ("acceso_obra.intentoenviowhatsapp", "Envíos WhatsApp", "chat"),
        ("notificaciones.notificacion", "Notificaciones", "notifications"),
    )),
    ("Guardias y turnos", (
        ("guardias.guardia", "Guardias", "security"),
        ("turnos.turno", "Turnos", "calendar_month"),
        ("turnos.cambioturno", "Cambios de turno", "swap_horiz"),
    )),
    ("Libro de novedades", (
        ("libro_novedades.novedaddiaria", "Novedades diarias", "book"),
        ("libro_novedades.reporteincidente", "Incidentes", "warning"),
        ("libro_novedades.reportegeneral", "Reportes generales", "description"),
    )),
    ("Administración", (
        ("acceso_obra.supervisorrecinto", "Supervisores de recintos", "manage_accounts"),
        ("auth.user", "Usuarios", "person"),
        ("users.user", "Usuarios (legado)", "person"),
        ("auth.group", "Grupos", "group"),
        ("authtoken.tokenproxy", "Tokens", "key"),
        ("authtoken.token", "Tokens", "key"),
    )),
)


def acceso_reportes(user):
    return puede_administrar(user)


def menu_admin(request):
    if not admin.site.has_permission(request):
        return []
    inicio = [{"title": "Inicio", "icon": "dashboard", "link": reverse("admin:index")}]
    if acceso_reportes(request.user):
        inicio[0]["title"] = "Resumen operativo"
        inicio.append({"title": "Reportes", "icon": "assessment", "link": reverse("orion_reportes")})
        inicio.append({"title": "Alertas operativas", "icon": "notifications_active", "link": reverse("orion_alertas")})
    grupos = [{"items": inicio, "collapsible": False}]
    permitidos = {}
    for app in admin.site.get_app_list(request):
        for modelo in app["models"]:
            if modelo.get("admin_url") or modelo.get("add_url"):
                permitidos[f'{app["app_label"]}.{modelo["object_name"].lower()}'] = modelo
    for titulo, elementos in GRUPOS:
        items = []
        for clave, nombre, icono in elementos:
            modelo = permitidos.pop(clave, None)
            if modelo:
                items.append({"title": nombre, "icon": icono,
                              "link": modelo.get("admin_url") or modelo["add_url"]})
        if items:
            grupos.append({"title": titulo, "collapsible": True, "separator": True, "items": items})
    # Si se registra otro modelo en el futuro, no se pierde del menú.
    if permitidos:
        grupos.append({"title": "Otras funciones", "collapsible": True, "separator": True,
                       "items": [{"title": escape(m["name"]), "icon": "folder",
                                  "link": m.get("admin_url") or m["add_url"]}
                                 for m in permitidos.values()]})
    return grupos

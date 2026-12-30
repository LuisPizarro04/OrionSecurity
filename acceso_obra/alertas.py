"""Alertas derivadas, de solo lectura y limitadas por recinto."""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Exists, F, OuterRef, Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .alcance import puede_administrar, recintos_permitidos, eventos_permitidos
from .models import (AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp,
                     Recinto, RegistroAcceso, RegistroVehiculo)

MARGEN = timedelta(minutes=30)
PERMANENCIA = timedelta(hours=8)
QR_VENTANA = timedelta(hours=24)
PREAVISO = timedelta(hours=2)
ESPERA_ENVIO = timedelta(minutes=10)
CATEGORIAS = {
    "personas": ("Personas sin salida", "groups", "Pasado el cierre o con ingreso de un día anterior."),
    "vehiculos": ("Vehículos prolongados", "directions_car", "Ocho horas o más sin salida registrada."),
    "qr": ("QR rechazados", "qr_code_scanner", "Validaciones y confirmaciones rechazadas en las últimas 24 horas."),
    "whatsapp": ("WhatsApp por revisar", "chat", "Errores, envíos inciertos, pendientes próximos o bloqueados."),
}
QR_RECHAZOS = (
    "ingreso_duplicado", "invalido", "no_encontrado", "expirado", "no_vigente",
    "revocado", "utilizado", "recinto_incorrecto", "no_autorizado", "inactivo",
    "identidad_no_confirmada", "error",
)


class FiltrosAlertas(forms.Form):
    recinto = forms.ModelChoiceField(queryset=Recinto.objects.none(), required=False,
                                      empty_label="Todos los recintos disponibles", label="Recinto")
    categoria = forms.ChoiceField(required=False, label="Categoría",
                                  choices=[("", "Todas"), *((k, v[0]) for k, v in CATEGORIAS.items())])


def _consultas(user, recintos, ahora):
    zona = timezone.get_default_timezone()
    hoy = timezone.localdate(ahora, zona)
    inicio = timezone.make_aware(datetime.combine(hoy, time.min), zona)
    # Un ingreso de ayer se revisa incluso si el recinto ya volvió a abrir.
    vencidos = Q(fecha_hora_entrada__lt=inicio)
    for recinto in recintos:
        cierre = timezone.make_aware(datetime.combine(hoy, recinto.hora_cierre), zona)
        if ahora >= cierre + MARGEN:
            vencidos |= Q(recinto_id=recinto.pk, fecha_hora_entrada__lte=ahora-MARGEN)
    personas = RegistroAcceso.objects.filter(
        recinto__in=recintos, fecha_hora_salida__isnull=True,
        fecha_hora_entrada__lte=ahora,
    ).filter(vencidos).exclude(
        autorizacion__recinto_id=F("recinto_id"),
        autorizacion__vigencia_hasta__gt=ahora-MARGEN,
        autorizacion__revocada_at__isnull=True,
    ).select_related("persona", "recinto").order_by("fecha_hora_entrada", "pk")
    vehiculos = RegistroVehiculo.objects.filter(
        recinto__in=recintos, fecha_hora_salida__isnull=True,
        fecha_hora_entrada__lte=ahora-PERMANENCIA,
    ).select_related("recinto").order_by("fecha_hora_entrada", "pk")
    eventos = eventos_permitidos(EventoAccesoQR.objects.filter(
        recinto__in=recintos, fecha_hora__gte=ahora-QR_VENTANA, fecha_hora__lte=ahora,
        accion__in=("validacion", "confirmacion"), resultado__in=QR_RECHAZOS,
    ), user).select_related("recinto").order_by("-fecha_hora", "-pk")
    estados = AutorizacionAcceso.EstadoEnvio
    atascado = IntentoEnvioWhatsApp.objects.filter(
        autorizacion_id=OuterRef("pk"), simulacion=False,
        estado=IntentoEnvioWhatsApp.Estado.PROCESANDO, creado_at__lte=ahora-ESPERA_ENVIO,
    )
    whatsapp = AutorizacionAcceso.objects.filter(
        recinto__in=recintos, recinto__activo=True, persona__activo=True,
        revocada_at__isnull=True, consumida_at__isnull=True, vigencia_hasta__gt=ahora,
    ).annotate(atascado=Exists(atascado)).filter(
        Q(estado_envio__in=(estados.ERROR, estados.INCIERTO))
        | Q(estado_envio=estados.PROCESANDO, atascado=True)
        | Q(estado_envio=estados.PENDIENTE, token_hash__isnull=True,
            vigencia_desde__lte=ahora+PREAVISO)
    ).select_related("persona", "recinto").order_by("vigencia_desde", "pk")
    return {"personas": personas, "vehiculos": vehiculos, "qr": eventos, "whatsapp": whatsapp}


def _fila(categoria, obj):
    modelo = obj._meta.model_name
    fila = {"recinto": obj.recinto.nombre,
            "url": reverse(f"admin:acceso_obra_{modelo}_change", args=[obj.pk]),
            "nivel": "Revisar", "clase": "aviso"}
    if categoria == "personas":
        fila.update(titulo=obj.persona.nombre, mensaje="Sin salida registrada",
                    fecha=obj.fecha_hora_entrada, etiqueta_fecha="Ingreso")
    elif categoria == "vehiculos":
        fila.update(titulo=obj.patente, mensaje="Permanencia de 8 horas o más",
                    fecha=obj.fecha_hora_entrada, etiqueta_fecha="Ingreso")
    elif categoria == "qr":
        fila.update(titulo=obj.get_resultado_display(), mensaje=obj.get_accion_display(),
                    fecha=obj.fecha_hora, etiqueta_fecha="Evento")
        # No mostrar nombre, token, detalle interno ni autorización relacionada.
        if obj.resultado in ("utilizado", "revocado", "no_autorizado"):
            fila.update(nivel="Prioritaria", clase="alta")
    else:
        fila.update(titulo=obj.persona.nombre, mensaje=obj.get_estado_envio_display(),
                    fecha=obj.vigencia_desde, etiqueta_fecha="Inicio autorización")
        if obj.estado_envio in ("error", "incierto", "procesando"):
            fila.update(nivel="Prioritaria", clase="alta")
        elif not obj.persona.telefono:
            fila["mensaje"] = "Pendiente · sin teléfono"
    return fila


def _url(recinto, categoria="", page=None):
    params = {"recinto": recinto.pk if recinto else "", "categoria": categoria}
    if page is not None:
        params["page"] = page
    return "?" + urlencode(params)


@require_GET
def alertas(request):
    if not puede_administrar(request.user):
        raise PermissionDenied
    ahora = timezone.now()
    recintos = recintos_permitidos(request.user)
    filtros = FiltrosAlertas(request.GET)
    filtros.fields["recinto"].queryset = recintos
    ctx = {**admin.site.each_context(request), "title": "Alertas operativas",
           "filtros": filtros, "ahora": ahora}
    if not filtros.is_valid():
        return render(request, "admin/orion_alertas.html", ctx, status=400)
    elegido = filtros.cleaned_data["recinto"]
    categoria = filtros.cleaned_data["categoria"]
    if elegido:
        recintos = recintos.filter(pk=elegido.pk)
    consultas = _consultas(request.user, recintos, ahora)
    tarjetas, secciones = [], []
    for k, (titulo, icono, descripcion) in CATEGORIAS.items():
        qs = consultas[k]
        cantidad = qs.count()
        tarjetas.append(dict(id=k, titulo=titulo, icono=icono, cantidad=cantidad,
                             url=_url(elegido, k), activo=categoria == k))
        if categoria and categoria != k:
            continue
        sec = dict(id=k, titulo=titulo, descripcion=descripcion, cantidad=cantidad,
                   url=_url(elegido, k))
        if categoria:
            pagina = Paginator(qs, 25).get_page(request.GET.get("page"))
            sec["filas"] = [_fila(k, obj) for obj in pagina.object_list]
            sec["pagina"] = pagina
            if pagina.has_previous():
                sec["anterior"] = _url(elegido, k, pagina.previous_page_number())
            if pagina.has_next():
                sec["siguiente"] = _url(elegido, k, pagina.next_page_number())
        else:
            sec["filas"] = [_fila(k, obj) for obj in qs[:5]]
        secciones.append(sec)
    ctx.update(tarjetas=tarjetas, secciones=secciones, categoria=categoria,
               total=sum(t["cantidad"] for t in tarjetas), todas_url=_url(elegido))
    return render(request, "admin/orion_alertas.html", ctx)

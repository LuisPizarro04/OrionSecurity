"""Reportes administrativos de solo lectura y exportación XLSX (zona Chile)."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode
from io import BytesIO

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from OrionSecurity.navegacion import acceso_reportes
from .alcance import recintos_permitidos, eventos_permitidos
from .models import (
    AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp,
    PersonaAcceso, Recinto, RegistroAcceso, RegistroVehiculo,
)

TABS = (
    ("personas", "Movimientos de personas"),
    ("vehiculos", "Vehículos"),
    ("ocupacion", "Ocupación actual"),
    ("autorizaciones", "Autorizaciones"),
    ("qr", "Auditoría QR"),
    ("whatsapp", "WhatsApp"),
)
TITULOS = dict(TABS)
ESTADOS_AUTO = (
    ("vigente", "Vigente"), ("utilizada", "Utilizada"), ("revocada", "Revocada"),
    ("expirada", "Vencida"), ("programada", "Programada"), ("inactiva", "Persona o recinto inactivo"),
)
MAX_EXPORT = 50000
PAGE_SIZE = 25


class RecintoField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre if obj.activo else f"{obj.nombre} (inactivo)"


class FiltrosReportes(forms.Form):
    recinto = RecintoField(queryset=Recinto.objects.all(), required=False,
                           empty_label="Todos los recintos")
    desde = forms.DateField(label="Desde", input_formats=["%Y-%m-%d"],
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    hasta = forms.DateField(label="Hasta", input_formats=["%Y-%m-%d"],
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    tipo = forms.ChoiceField(label="Tipo", required=False)
    empresa = forms.CharField(required=False, max_length=200,
                              widget=forms.TextInput(attrs={"placeholder": "Todas las empresas"}))
    estado = forms.ChoiceField(required=False)
    elemento = forms.ChoiceField(label="Mostrar", choices=(("personas", "Personas"), ("vehiculos", "Vehículos")))

    def __init__(self, *args, reporte, hoy, **kwargs):
        super().__init__(*args, **kwargs)
        self.hoy = hoy
        self.max_fecha = hoy + timedelta(days=365) if reporte == "autorizaciones" else hoy
        self.fields["recinto"].label = "Recinto"
        self.fields["recinto"].queryset = Recinto.objects.order_by("nombre", "pk")
        if reporte == "ocupacion":
            for f in ("desde", "hasta", "tipo", "empresa", "estado"):
                self.fields.pop(f)
            return
        self.fields.pop("elemento")
        for f in ("desde", "hasta"):
            self.fields[f].widget.attrs.update({"min": "1900-01-01", "max": self.max_fecha.isoformat()})
        if reporte in ("personas", "vehiculos", "autorizaciones"):
            campo = self.fields["tipo"]
            if reporte == "vehiculos":
                campo.label = "Tipo de vehículo"
                campo.choices = [("", "Todos"), *RegistroVehiculo.TIPO_VEHICULO_CHOICES]
            else:
                campo.label = "Tipo de persona"
                campo.choices = [("", "Todos"), *PersonaAcceso.TIPO_PERSONA_CHOICES]
        else:
            self.fields.pop("tipo")
            self.fields.pop("empresa")
        if reporte == "autorizaciones":
            self.fields["estado"].choices = [("", "Todos"), *ESTADOS_AUTO]
        elif reporte == "qr":
            self.fields["estado"].label = "Resultado"
            self.fields["estado"].choices = [("", "Todos"), *EventoAccesoQR.Resultado.choices]
        elif reporte == "whatsapp":
            self.fields["estado"].choices = [("", "Todos"), *IntentoEnvioWhatsApp.Estado.choices]
        else:
            self.fields.pop("estado")

    def clean(self):
        data = super().clean()
        desde, hasta = data.get("desde"), data.get("hasta")
        if desde and hasta:
            if desde < date(1900, 1, 1) or hasta > self.max_fecha or desde > hasta:
                raise forms.ValidationError("Selecciona un rango válido dentro de las fechas permitidas.")
            if (hasta - desde).days > 365:
                raise forms.ValidationError("Consulta un máximo de 366 días por reporte.")
        return data


@dataclass
class Resultado:
    qs: object
    columnas: tuple
    fila: object
    indicadores: list
    nota: str


def zona():
    return timezone.get_default_timezone()


def _rango(data, ahora, *, incluir_futuro=False):
    inicio = timezone.make_aware(datetime.combine(data["desde"], time.min), zona())
    fin = timezone.make_aware(datetime.combine(data["hasta"] + timedelta(days=1), time.min), zona())
    return inicio, fin if incluir_futuro else min(fin, ahora)


def _en_fecha(campo, inicio, fin):
    return Q(**{f"{campo}__gte": inicio, f"{campo}__lt": fin})


def _recinto(qs, data, prefijo=""):
    if data.get("_alcance") is not None:
        qs = qs.filter(**{prefijo + "recinto__in": data["_alcance"]})
    if data.get("recinto"):
        qs = qs.filter(**{prefijo + "recinto": data["recinto"]})
    return qs


def _persona(qs, data, prefijo="persona__"):
    if data.get("tipo"):
        qs = qs.filter(**{prefijo + "tipo_persona": data["tipo"]})
    if data.get("empresa"):
        qs = qs.filter(**{prefijo + "empresa__icontains": data["empresa"]})
    return qs


def _duracion(valor):
    if valor is None:
        return "—"
    minutos = max(0, int(valor.total_seconds() // 60))
    return f"{minutos // 60} h {minutos % 60:02d} min"


def _nombre_recinto(obj):
    return obj.nombre if obj else "Sin recinto"


def _mov_fila(obj, vehiculo, ahora):
    entrada = obj.fecha_hora_entrada
    salida = obj.fecha_hora_salida
    abierta = salida is None or salida > ahora
    duracion = max(timedelta(0), (ahora if abierta else salida) - entrada)
    comunes = (_nombre_recinto(obj.recinto), entrada, salida if not abierta else None,
               duracion, "Dentro" if abierta else "Finalizado")
    if vehiculo:
        return (obj.patente, obj.persona, obj.get_tipo_vehiculo_display(), obj.empresa or "", *comunes)
    return (obj.persona.nombre, obj.persona.identificacion, obj.persona.get_tipo_persona_display(),
            obj.persona.empresa or "", *comunes)


def _movimientos(reporte, data, ahora):
    vehiculo = reporte == "vehiculos"
    modelo = RegistroVehiculo if vehiculo else RegistroAcceso
    qs = _recinto(modelo.objects.all(), data)
    if vehiculo:
        if data.get("tipo"):
            qs = qs.filter(tipo_vehiculo=data["tipo"])
        if data.get("empresa"):
            qs = qs.filter(empresa__icontains=data["empresa"])
    else:
        qs = _persona(qs, data)
    inicio, fin = _rango(data, ahora)
    ing = _en_fecha("fecha_hora_entrada", inicio, fin)
    sal = _en_fecha("fecha_hora_salida", inicio, fin)
    qs = qs.filter(fecha_hora_entrada__lte=ahora).filter(ing | sal)
    diferencia = ExpressionWrapper(F("fecha_hora_salida") - F("fecha_hora_entrada"),
                                   output_field=DurationField())
    metricas = qs.aggregate(ingresos=Count("pk", filter=ing), salidas=Count("pk", filter=sal),
                            unicos=Count("patente" if vehiculo else "persona", distinct=True),
                            promedio=Avg(diferencia, filter=sal))
    indicadores = [("Ingresos", metricas["ingresos"]), ("Salidas", metricas["salidas"]),
                   ("Patentes únicas" if vehiculo else "Personas únicas", metricas["unicos"]),
                   ("Permanencia promedio", _duracion(metricas["promedio"]))]
    cols = ("Patente", "Conductor", "Tipo", "Empresa") if vehiculo else ("Persona", "Identificación", "Tipo", "Empresa")
    qs = qs.select_related("recinto", *([] if vehiculo else ["persona"])).order_by("-fecha_hora_entrada", "-pk")
    return Resultado(qs, (*cols, "Recinto", "Entrada", "Salida", "Permanencia", "Estado"),
                     lambda obj: _mov_fila(obj, vehiculo, ahora), indicadores,
                     "Registros con entrada o salida en el período. Estado al momento de la consulta; promedio de estadías finalizadas en el período.")


def _ocupacion(data, ahora):
    filtro = Q(fecha_hora_entrada__lte=ahora, fecha_hora_salida__isnull=True)
    personas = _recinto(RegistroAcceso.objects.filter(filtro), data)
    vehiculos = _recinto(RegistroVehiculo.objects.filter(filtro), data)
    vehiculo = data["elemento"] == "vehiculos"
    qs = vehiculos if vehiculo else personas
    cols = ("Patente", "Conductor", "Tipo", "Empresa") if vehiculo else ("Persona", "Identificación", "Tipo", "Empresa")
    return Resultado(qs.select_related("recinto", *([] if vehiculo else ["persona"])).order_by("-fecha_hora_entrada", "-pk"),
                     (*cols, "Recinto", "Entrada", "Salida", "Permanencia", "Estado"),
                     lambda obj: _mov_fila(obj, vehiculo, ahora),
                     [("Personas dentro", personas.count()), ("Vehículos dentro", vehiculos.count())],
                     "Ocupación actual, incluso si la entrada fue en días anteriores. Selecciona Personas o Vehículos para consultar y exportar su listado.")


def _autorizaciones(data, ahora):
    inicio, fin = _rango(data, ahora, incluir_futuro=True)
    qs = _persona(_recinto(AutorizacionAcceso.objects.all(), data), data).filter(
        vigencia_desde__lt=fin, vigencia_hasta__gt=inicio)
    pendiente = Q(consumida_at__isnull=True, revocada_at__isnull=True)
    ventana = Q(vigencia_desde__lte=ahora, vigencia_hasta__gt=ahora)
    activos = Q(persona__activo=True, recinto__activo=True)
    estados = {
        "utilizada": Q(consumida_at__isnull=False),
        "revocada": Q(consumida_at__isnull=True, revocada_at__isnull=False),
        "expirada": pendiente & Q(vigencia_hasta__lte=ahora),
        "programada": pendiente & Q(vigencia_desde__gt=ahora),
        "vigente": pendiente & ventana & activos,
        "inactiva": pendiente & ventana & ~activos,
    }
    # Totales y estado de cada fila usan exactamente las mismas reglas.
    if data.get("estado"):
        qs = qs.filter(estados[data["estado"]])
    counts = qs.aggregate(**{k: Count("pk", filter=v) for k, v in estados.items()})

    def fila(a):
        if a.consumida_at:
            estado = "utilizada"
        elif a.revocada_at:
            estado = "revocada"
        elif a.vigencia_hasta <= ahora:
            estado = "expirada"
        elif a.vigencia_desde > ahora:
            estado = "programada"
        elif not (a.persona.activo and a.recinto.activo):
            estado = "inactiva"
        else:
            estado = "vigente"
        return (a.persona.nombre, a.persona.identificacion, a.persona.empresa or "", a.recinto.nombre,
                a.vigencia_desde, a.vigencia_hasta, dict(ESTADOS_AUTO)[estado],
                a.motivo, a.creada_por.get_username())

    return Resultado(qs.select_related("persona", "recinto", "creada_por").order_by("-vigencia_desde", "-pk"),
                     ("Persona", "Identificación", "Empresa", "Recinto", "Desde", "Hasta", "Estado", "Motivo", "Creada por"),
                     fila, [(label, counts[key]) for key, label in ESTADOS_AUTO],
                     "Autorizaciones cuya vigencia se cruza con el rango seleccionado. Estado al momento de la consulta; no equivale a un QR emitido.")


def _eventos(reporte, data, ahora):
    inicio, fin = _rango(data, ahora)
    if reporte == "qr":
        qs = _recinto(EventoAccesoQR.objects.all(), data).filter(_en_fecha("fecha_hora", inicio, fin))
        if data.get("_usuario") is not None:
            qs = eventos_permitidos(qs, data["_usuario"])
        if data.get("estado"):
            qs = qs.filter(resultado=data["estado"])
        correcto = Q(resultado__in=("valido", "ingreso_registrado", "exitoso"))
        counts = qs.aggregate(total=Count("pk"), correctos=Count("pk", filter=correcto))
        def fila(e):
            return (e.fecha_hora, _nombre_recinto(e.recinto),
                    e.autorizacion.persona.nombre if e.autorizacion else "",
                    e.usuario.get_username(), e.get_accion_display(), e.get_resultado_display())
        return Resultado(qs.select_related("recinto", "autorizacion__persona", "usuario").order_by("-fecha_hora", "-pk"),
                         ("Fecha", "Recinto", "Persona", "Usuario", "Acción", "Resultado"), fila,
                         [("Eventos", counts["total"]), ("Exitosos", counts["correctos"]),
                          ("No exitosos", counts["total"] - counts["correctos"])],
                         "Eventos por fecha de registro. Por seguridad no se exportan tokens ni detalles técnicos del QR.")
    qs = _recinto(IntentoEnvioWhatsApp.objects.all(), data, "autorizacion__").filter(_en_fecha("creado_at", inicio, fin))
    if data.get("estado"):
        qs = qs.filter(estado=data["estado"])
    counts = qs.aggregate(**{key: Count("pk", filter=Q(estado=key)) for key, _ in IntentoEnvioWhatsApp.Estado.choices})
    def fila(e):
        return (e.creado_at, e.autorizacion.recinto.nombre, e.autorizacion.persona.nombre,
                e.usuario.get_username(), "Simulación" if e.simulacion else "Real",
                e.get_estado_display(), e.codigo, e.finalizado_at)
    return Resultado(qs.select_related("autorizacion__persona", "autorizacion__recinto", "usuario").order_by("-creado_at", "-pk"),
                     ("Fecha", "Recinto", "Persona", "Usuario", "Modo", "Estado", "Código", "Finalizado"),
                     fila, [(label, counts[key]) for key, label in IntentoEnvioWhatsApp.Estado.choices],
                     "Intentos por fecha de creación. Aceptado por Meta no confirma entrega ni lectura. No se exportan teléfonos ni identificadores de mensaje.")


def construir_reporte(reporte, data, ahora):
    if reporte in ("personas", "vehiculos"):
        return _movimientos(reporte, data, ahora)
    if reporte == "ocupacion":
        return _ocupacion(data, ahora)
    if reporte == "autorizaciones":
        return _autorizaciones(data, ahora)
    return _eventos(reporte, data, ahora)


def _visual(valor):
    if isinstance(valor, datetime):
        return timezone.localtime(valor, zona()).strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, timedelta):
        return _duracion(valor)
    return valor if valor not in (None, "") else "—"


def _excel_cell(ws, valor, encabezado=False):
    if isinstance(valor, datetime):
        valor = timezone.localtime(valor, zona()).replace(tzinfo=None)
    if isinstance(valor, str):
        valor = ILLEGAL_CHARACTERS_RE.sub("", valor)
    cell = WriteOnlyCell(ws, value=valor)
    if isinstance(valor, str):
        # Incluso los valores que empiezan con =, +, - o @ son texto literal.
        cell.data_type = "s"
    if isinstance(valor, datetime):
        cell.number_format = "dd/mm/yyyy hh:mm:ss"
    elif isinstance(valor, timedelta):
        cell.number_format = "[h]:mm:ss"
    if encabezado:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2856C6")
    return cell


def exportar(resultado, reporte, filtros, ahora):
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Registros")
    ws.freeze_panes = "A2"
    for i, columna in enumerate(resultado.columnas, 1):
        ws.column_dimensions[get_column_letter(i)].width = 24 if columna != "Motivo" else 42
    ws.append([_excel_cell(ws, c, True) for c in resultado.columnas])
    # Comprobar el límite también durante la iteración si se crean registros concurrentemente.
    n = 0
    for obj in resultado.qs.iterator(chunk_size=1000):
        n += 1
        if n > MAX_EXPORT:
            # Guardamos y descartamos para cerrar los temporales del modo write-only.
            wb.save(BytesIO())
            wb.close()
            return None
        ws.append([_excel_cell(ws, v) for v in resultado.fila(obj)])
    ws.auto_filter.ref = f"A1:{get_column_letter(len(resultado.columnas))}{n + 1}"
    resumen = wb.create_sheet("Consulta")
    resumen.column_dimensions["A"].width = 34
    resumen.column_dimensions["B"].width = 100
    datos = [("Reporte", TITULOS[reporte]), ("Generado (Chile)", ahora), ("Registros", n),
             ("Criterios", resultado.nota)]
    for nombre, valor in filtros.cleaned_data.items():
        if valor not in (None, ""):
            campo = filtros.fields[nombre]
            if nombre == "recinto":
                valor = str(valor.nombre)
            elif isinstance(campo, forms.ChoiceField):
                valor = dict(campo.choices).get(valor, valor)
            datos.append((campo.label, valor))
    datos.extend(resultado.indicadores)
    for fila in datos:
        resumen.append([_excel_cell(resumen, v) for v in fila])
    buffer = BytesIO()
    wb.save(buffer)
    wb.close()
    response = HttpResponse(buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="orion_{reporte}_{timezone.localtime(ahora, zona()):%Y%m%d_%H%M}.xlsx"'
    return response


@require_GET
def reportes(request):
    if not acceso_reportes(request.user):
        raise PermissionDenied
    ahora = timezone.now()
    hoy = timezone.localdate(ahora, zona())
    reporte = request.GET.get("reporte", "personas")
    if reporte not in TITULOS:
        return HttpResponse("Tipo de reporte inválido.", status=400)
    data = {"desde": hoy.isoformat(), "hasta": hoy.isoformat(), "elemento": "personas"}
    data.update(request.GET.dict())
    filtros = FiltrosReportes(data, reporte=reporte, hoy=hoy)
    alcance = None if request.user.is_superuser else recintos_permitidos(request.user)
    if alcance is not None:
        filtros.fields["recinto"].queryset = alcance
        filtros.fields["recinto"].empty_label = "Todos los recintos asignados"
    ctx = {**admin.site.each_context(request), "title": "Reportes", "filtros": filtros,
           "reporte": reporte, "titulo_reporte": TITULOS[reporte], "ahora": ahora,
           "tabs": [{"id": k, "label": v, "url": "?" + urlencode({"reporte": k, "recinto": data.get("recinto", "")})}
                    for k, v in TABS]}
    formato = request.GET.get("formato", "")
    if formato not in ("", "xlsx"):
        return HttpResponse("Formato inválido.", status=400)
    status = 200
    if filtros.is_valid():
        resultado = construir_reporte(reporte, {**filtros.cleaned_data, "_alcance": alcance, "_usuario": request.user}, ahora)
        params = {"reporte": reporte}
        params.update({k: (v.pk if k == "recinto" and v else v)
                       for k, v in filtros.cleaned_data.items() if v not in (None, "")})
        ctx["base_query"] = urlencode(params)
        ctx["export_url"] = "?" + urlencode({**params, "formato": "xlsx"})
        if formato == "xlsx":
            if resultado.qs.count() <= MAX_EXPORT:
                response = exportar(resultado, reporte, filtros, ahora)
                if response is not None:
                    return response
            ctx["export_error"] = "El reporte supera 50.000 filas. Reduce los filtros y vuelve a exportar."
            status = 400
        page = Paginator(resultado.qs, PAGE_SIZE).get_page(request.GET.get("page"))
        ctx.update({"resultado": resultado, "page_obj": page,
                    "filas": [[_visual(v) for v in resultado.fila(obj)] for obj in page.object_list]})
    elif formato == "xlsx":
        status = 400
    return render(request, "admin/orion_reportes.html", ctx, status=status)

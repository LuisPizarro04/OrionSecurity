"""Panel administrativo de solo lectura, con fechas civiles de Chile."""
from datetime import date, datetime, time, timedelta

from django import forms
from django.db.models import Count
from django.db.models.functions import TruncHour
from django.urls import reverse
from django.utils import timezone

from .alcance import puede_administrar, recintos_permitidos
from .models import AutorizacionAcceso, Recinto, RegistroAcceso, RegistroVehiculo


class RecintoChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.nombre if obj.activo else f"{obj.nombre} (inactivo)"


class DashboardFiltros(forms.Form):
    recinto = RecintoChoiceField(
        queryset=Recinto.objects.all(), required=False, empty_label="Todos los recintos",
        label="Recinto",
    )
    fecha = forms.DateField(
        label="Fecha de movimientos", input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, hoy, **kwargs):
        super().__init__(*args, **kwargs)
        self.hoy = hoy
        self.fields["fecha"].widget.attrs["max"] = hoy.isoformat()
        self.fields["fecha"].widget.attrs["min"] = "1900-01-01"

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha < date(1900, 1, 1):
            raise forms.ValidationError("Selecciona una fecha desde 1900.")
        if fecha > self.hoy:
            raise forms.ValidationError("Selecciona una fecha hasta hoy.")
        return fecha


def _movimientos_del_dia(qs, campo, inicio, fin):
    return qs.filter(**{f"{campo}__gte": inicio, f"{campo}__lt": fin})


def _por_hora(qs, campo, inicio, fin, zona):
    # TruncHour aplica la zona explícita también en PostgreSQL. Agrupamos
    # las horas civiles en franjas de dos horas, incluyendo las vacías.
    filas = (_movimientos_del_dia(qs, campo, inicio, fin)
             .order_by().annotate(hora=TruncHour(campo, tzinfo=zona))
             .values("hora").annotate(total=Count("pk")))
    totales = [0] * 12
    for fila in filas:
        totales[fila["hora"].hour // 2] += fila["total"]
    return totales


def _recientes(personas, vehiculos, inicio, fin):
    eventos = []
    for qs, modelo, tipo, campo_nombre in (
        (personas, "registroacceso", "Persona", "persona__nombre"),
        (vehiculos, "registrovehiculo", "Vehículo", "patente"),
    ):
        for campo, accion in (("fecha_hora_entrada", "Ingreso"), ("fecha_hora_salida", "Salida")):
            filas = (_movimientos_del_dia(qs, campo, inicio, fin)
                     .order_by(f"-{campo}", "-pk")
                     .values("pk", "recinto__nombre", campo, campo_nombre)[:10])
            for fila in filas:
                eventos.append({
                    "nombre": fila[campo_nombre], "recinto": fila["recinto__nombre"] or "Sin recinto",
                    "tipo": tipo, "accion": accion, "fecha": fila[campo],
                    "url": reverse(f"admin:acceso_obra_{modelo}_change", args=[fila["pk"]]),
                })
    return sorted(eventos, key=lambda e: e["fecha"], reverse=True)[:10]


def _ocupacion(qs):
    return dict(qs.filter(fecha_hora_salida__isnull=True).order_by()
                .values_list("recinto_id").annotate(total=Count("pk")))


def construir_dashboard(fecha, recinto, ahora, *, alcance=None):
    zona = timezone.get_default_timezone()
    inicio = timezone.make_aware(datetime.combine(fecha, time.min), zona)
    fin = timezone.make_aware(datetime.combine(fecha + timedelta(days=1), time.min), zona)
    # Para la fecha de hoy no se incluyen registros futuros anómalos.
    fin = min(fin, ahora)
    personas = RegistroAcceso.objects.all()
    vehiculos = RegistroVehiculo.objects.all()
    autorizaciones = AutorizacionAcceso.objects.all()
    recintos = Recinto.objects.all()
    if alcance is not None:
        personas = personas.filter(recinto__in=alcance)
        vehiculos = vehiculos.filter(recinto__in=alcance)
        autorizaciones = autorizaciones.filter(recinto__in=alcance)
        recintos = recintos.filter(pk__in=alcance)
    if recinto is not None:
        personas = personas.filter(recinto=recinto)
        vehiculos = vehiculos.filter(recinto=recinto)
        autorizaciones = autorizaciones.filter(recinto=recinto)
        recintos = recintos.filter(pk=recinto.pk)

    # Ocupación actual: incluye entradas de días anteriores y registros
    # de recintos inactivos, para no esconder personas aún sin salida.
    ocup_p = _ocupacion(personas.filter(fecha_hora_entrada__lte=ahora))
    ocup_v = _ocupacion(vehiculos.filter(fecha_hora_entrada__lte=ahora))
    filas = [{"nombre": r.nombre, "personas": ocup_p.get(r.pk, 0),
              "vehiculos": ocup_v.get(r.pk, 0), "activo": r.activo}
             for r in recintos]
    if recinto is None and (ocup_p.get(None, 0) or ocup_v.get(None, 0)):
        filas.append({"nombre": "Sin recinto", "personas": ocup_p.get(None, 0),
                      "vehiculos": ocup_v.get(None, 0), "activo": True})
    filas.sort(key=lambda r: -(r["personas"] + r["vehiculos"]))

    entradas_p = _por_hora(personas, "fecha_hora_entrada", inicio, fin, zona)
    entradas_v = _por_hora(vehiculos, "fecha_hora_entrada", inicio, fin, zona)
    salidas_p = _por_hora(personas, "fecha_hora_salida", inicio, fin, zona)
    salidas_v = _por_hora(vehiculos, "fecha_hora_salida", inicio, fin, zona)
    entradas = [p + v for p, v in zip(entradas_p, entradas_v)]
    salidas = [p + v for p, v in zip(salidas_p, salidas_v)]
    escala = max(1, *entradas, *salidas)
    grafico = [{"hora": f"{i*2:02d}:00", "ingresos": e, "salidas": s,
                "ingresos_pct": round(e * 100 / escala), "salidas_pct": round(s * 100 / escala)}
               for i, (e, s) in enumerate(zip(entradas, salidas))]
    vigentes = autorizaciones.filter(
        consumida_at__isnull=True, revocada_at__isnull=True,
        vigencia_desde__lte=ahora, vigencia_hasta__gt=ahora,
        persona__activo=True, recinto__activo=True,
    ).count()
    return {
        "fecha": fecha, "ahora": ahora,
        "personas_dentro": sum(ocup_p.values()), "vehiculos_dentro": sum(ocup_v.values()),
        "ingresos": sum(entradas), "salidas": sum(salidas),
        "ingresos_personas": sum(entradas_p), "ingresos_vehiculos": sum(entradas_v),
        "salidas_personas": sum(salidas_p), "salidas_vehiculos": sum(salidas_v),
        "autorizaciones_vigentes": vigentes, "recintos": filas,
        "grafico": grafico, "escala": escala,
        "recientes": _recientes(personas, vehiculos, inicio, fin),
    }


def dashboard_callback(request, context):
    # Las vistas de los modelos aún no tienen aislamiento por recinto
    # para supervisores. No exponer datos globales a staff ni a guardias.
    user = request.user
    if not puede_administrar(user):
        return context
    ahora = timezone.now()
    hoy = timezone.localdate(ahora, timezone.get_default_timezone())
    data = {"fecha": request.GET.get("fecha", hoy.isoformat()),
            "recinto": request.GET.get("recinto", "")}
    filtros = DashboardFiltros(data, hoy=hoy)
    alcance = None if user.is_superuser else recintos_permitidos(user)
    if alcance is not None:
        filtros.fields["recinto"].queryset = alcance
        filtros.fields["recinto"].empty_label = "Todos los recintos asignados"
    context["orion_dashboard_habilitado"] = True
    context["orion_filtros"] = filtros
    if filtros.is_valid():
        context["orion_dashboard"] = construir_dashboard(
            filtros.cleaned_data["fecha"], filtros.cleaned_data["recinto"], ahora, alcance=alcance,
        )
    return context


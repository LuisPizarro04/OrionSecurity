"""Vista administrativa de previsualización y confirmación."""
from datetime import datetime
from io import BytesIO

from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError
from django.http import FileResponse, HttpResponseNotAllowed
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from openpyxl import Workbook

from .models import Recinto
from .alcance import recintos_permitidos
from .services.importacion import leer_excel, previsualizar, confirmar_importacion, comprobar_permiso

SALT = "orion.importacion.autorizaciones.v1"
LISTA = "admin:acceso_obra_autorizacionacceso_changelist"
VISTA = "admin:acceso_obra_autorizacionacceso_importar"


class ImportacionForm(forms.Form):
    archivo = forms.FileField(label="Excel (.xlsx)", widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}))
    recinto = forms.ModelChoiceField(queryset=Recinto.objects.filter(activo=True))
    fecha = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                            input_formats=["%Y-%m-%d"])
    hora_inicio = forms.TimeField(initial="07:00", widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    hora_fin = forms.TimeField(initial="19:00", widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    motivo = forms.CharField(max_length=250, initial="Trabajo extraordinario autorizado")

    def clean(self):
        datos = super().clean()
        if all(datos.get(k) is not None for k in ("fecha", "hora_inicio", "hora_fin")):
            for clave, campo in (("desde", "hora_inicio"), ("hasta", "hora_fin")):
                local = datetime.combine(datos["fecha"], datos[campo])
                datos[clave] = forms.DateTimeField().clean(local)
            if datos["hasta"] <= datos["desde"] or datos["hasta"] <= timezone.now():
                raise forms.ValidationError("El horario de término debe ser posterior al inicio y no estar vencido.")
        return datos


def vista_importacion(model_admin, request):
    comprobar_permiso(request.user)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    contexto = {**model_admin.admin_site.each_context(request),
                "title": "Importar autorizaciones desde Excel",
                "opts": model_admin.model._meta, "url_lista": reverse(LISTA),
                "url_importar": reverse(VISTA),
                "url_plantilla": reverse("admin:acceso_obra_autorizacionacceso_plantilla")}
    if request.method == "POST" and request.POST.get("accion") == "confirmar":
        try:
            datos = signing.loads(request.POST.get("preview", ""), salt=SALT, max_age=900)
            if datos["usuario"] != request.user.pk:
                raise signing.BadSignature
            creadas, nuevas = confirmar_importacion(
                datos["filas"], datos["esperado"], recinto_id=datos["recinto"],
                desde=parse_datetime(datos["desde"]), hasta=parse_datetime(datos["hasta"]),
                motivo=datos["motivo"], usuario=request.user)
        except signing.BadSignature:
            messages.error(request, "La vista previa expiró o no es válida. Carga nuevamente el Excel.")
            return redirect(VISTA)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect(VISTA)
        except (IntegrityError, OperationalError):
            messages.error(request, "Conflicto al guardar. No se importaron filas; vuelve a comprobar el archivo.")
            return redirect(VISTA)
        messages.success(request, f"Autorizaciones creadas: {creadas}. Colaboradores nuevos: {nuevas}. No se enviaron mensajes.")
        return redirect(LISTA)

    form = ImportacionForm(request.POST if request.method == "POST" else None,
                           request.FILES if request.method == "POST" else None)
    form.fields["recinto"].queryset = recintos_permitidos(request.user).filter(activo=True)
    contexto["form"] = form
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            filas = leer_excel(d["archivo"])
            opciones = dict(recinto=d["recinto"], desde=d["desde"], hasta=d["hasta"],
                            motivo=d["motivo"], usuario=request.user)
            esperado = previsualizar(filas, **opciones)
            contexto.update(filas=esperado, recinto=d["recinto"], fecha=d["fecha"],
                            hora_inicio=d["hora_inicio"], hora_fin=d["hora_fin"], motivo=d["motivo"])
            if not any(r["error"] for r in esperado):
                contexto["preview"] = signing.dumps({
                    "usuario": request.user.pk, "filas": filas, "esperado": esperado,
                    "recinto": d["recinto"].pk, "desde": d["desde"].isoformat(),
                    "hasta": d["hasta"].isoformat(), "motivo": d["motivo"],
                }, salt=SALT, compress=True)
        except ValidationError as exc:
            form.add_error(None, exc)
    response = TemplateResponse(request, "admin/acceso_obra/autorizacionacceso/importar.html", contexto)
    response["Cache-Control"] = "no-store, private"
    return response


def descargar_plantilla(request):
    comprobar_permiso(request.user)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Colaboradores"
    hoja.append(["RUT", "Nombre", "Teléfono"])
    for columna, ancho in (("A", 22), ("B", 35), ("C", 24)):
        hoja.column_dimensions[columna].width = ancho
        # Formato texto para conservar ceros y el signo +.
        hoja.column_dimensions[columna].number_format = "@"
        for fila in range(2, 502):
            hoja[f"{columna}{fila}"].number_format = "@"
    hoja.freeze_panes = "A2"
    buffer = BytesIO()
    libro.save(buffer)
    libro.close()
    buffer.seek(0)
    respuesta = FileResponse(buffer, as_attachment=True, filename="plantilla_autorizaciones.xlsx",
                             content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    respuesta["Cache-Control"] = "no-store, private"
    return respuesta


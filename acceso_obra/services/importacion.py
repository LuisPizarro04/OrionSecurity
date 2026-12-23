"""Importación de autorizaciones. La previsualización no realiza escrituras."""
import re
from zipfile import ZipFile

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook

from acceso_obra.models import AutorizacionAcceso, PersonaAcceso, Recinto
from .identificaciones import normalizar_identificacion

MAX_FILAS = 500
MAX_ARCHIVO = 2 * 1024 * 1024
MAX_DESCOMPRIMIDO = 20 * 1024 * 1024
ENCABEZADOS = ("rut", "nombre", "telefono")


def _texto(celda):
    if celda.data_type in ("f", "e"):
        raise ValidationError("No se admiten fórmulas ni celdas con error.")
    valor = celda.value
    if valor is None:
        return ""
    if isinstance(valor, bool) or not isinstance(valor, (str, int)):
        raise ValidationError("Utiliza texto o números enteros, sin decimales.")
    return str(valor).strip()


def normalizar_telefono(valor):
    if not valor:
        return ""
    if not re.fullmatch(r"\+?[0-9 ()-]+", valor):
        raise ValidationError("Teléfono inválido.")
    numero = re.sub(r"[ ()-]", "", valor)
    if numero.startswith("+"):
        numero = numero[1:]
    elif len(numero) == 9:
        numero = "56" + numero
    if not re.fullmatch(r"569[0-9]{8}", numero):
        raise ValidationError("Usa un celular chileno: +569XXXXXXXX o 9XXXXXXXX.")
    return "+" + numero


def leer_excel(archivo):
    if archivo.size > MAX_ARCHIVO or not archivo.name.lower().endswith(".xlsx"):
        raise ValidationError("Selecciona un archivo .xlsx de hasta 2 MB.")
    try:
        with ZipFile(archivo) as zipf:
            entradas = zipf.infolist()
            if len(entradas) > 200 or sum(e.file_size for e in entradas) > MAX_DESCOMPRIMIDO:
                raise ValidationError("El archivo Excel es demasiado grande.")
            if any(e.flag_bits & 1 for e in entradas):
                raise ValidationError("El archivo no puede estar cifrado.")
        archivo.seek(0)
        libro = load_workbook(archivo, read_only=True, data_only=False, keep_links=False)
        try:
            hoja = libro.worksheets[0]
            if hoja.max_row and hoja.max_row > MAX_FILAS + 1:
                raise ValidationError(f"Se admiten hasta {MAX_FILAS} filas por archivo.")
            if hoja.max_column and hoja.max_column > 3:
                raise ValidationError("La primera hoja debe tener solo las tres columnas indicadas.")
            iterador = hoja.iter_rows(min_row=1, max_col=3)
            cabecera = next(iterador, ())
            cabecera = tuple(_texto(c).lower().replace("é", "e") for c in cabecera)
            if cabecera != ENCABEZADOS:
                raise ValidationError("Encabezados requeridos: RUT, Nombre, Teléfono.")
            filas = []
            for numero, celdas in enumerate(iterador, start=2):
                if numero > MAX_FILAS + 1:
                    raise ValidationError(f"Se admiten hasta {MAX_FILAS} filas.")
                try:
                    valores = [_texto(c) for c in celdas]
                    if not any(valores):
                        continue
                    filas.append(dict(zip(ENCABEZADOS, valores), fila=numero))
                except ValidationError as exc:
                    filas.append({"fila": numero, "error": " ".join(exc.messages)})
            if not filas:
                raise ValidationError("El Excel no contiene colaboradores.")
            return filas
        finally:
            libro.close()
    except ValidationError:
        raise
    except Exception as exc:
        # El parser puede lanzar errores XML o de formato; no mostrar detalles internos.
        raise ValidationError("No se pudo leer el Excel. Guarda el archivo como .xlsx e inténtalo nuevamente.") from exc


def comprobar_permiso(usuario):
    if not (usuario.is_authenticated and usuario.is_active and usuario.is_staff
            and usuario.has_perms(("acceso_obra.add_autorizacionacceso",
                                    "acceso_obra.view_personaacceso",
                                    "acceso_obra.view_recinto"))):
        raise PermissionDenied("No tienes permiso para importar autorizaciones.")


def _comprobar_periodo(recinto, desde, hasta, motivo):
    if not recinto.activo:
        raise ValidationError("El recinto no está activo.")
    if hasta <= desde or hasta <= timezone.now():
        raise ValidationError("La vigencia debe ser válida y no estar vencida.")
    if not motivo.strip() or len(motivo) > 250:
        raise ValidationError("Indica un motivo de hasta 250 caracteres.")


def previsualizar(filas, *, recinto, desde, hasta, motivo, usuario):
    comprobar_permiso(usuario)
    _comprobar_periodo(recinto, desde, hasta, motivo)
    vistos = set()
    resultado = []
    for fila in filas:
        item = {"fila": fila["fila"], "rut": fila.get("rut", ""), "nombre": fila.get("nombre", ""),
                "telefono": fila.get("telefono", ""), "accion": "", "persona_id": None,
                "error": fila.get("error", ""), "aviso": ""}
        resultado.append(item)
        if item["error"]:
            continue
        try:
            rut = item["rut"]
            if not rut or len(rut) > 50:
                raise ValidationError("Identificación obligatoria, máximo 50 caracteres.")
            normalizada = normalizar_identificacion(rut)
            if normalizada in vistos:
                raise ValidationError("Identificación repetida en el Excel.")
            vistos.add(normalizada)
            nombre = item["nombre"]
            if len(nombre) > 100:
                raise ValidationError("El nombre supera los 100 caracteres.")
            telefono = normalizar_telefono(item["telefono"])
            persona = PersonaAcceso.objects.filter(identificacion_normalizada=normalizada).first()
            item["telefono"] = telefono
            if persona:
                if not persona.activo:
                    raise ValidationError("Persona inactiva.")
                item["persona_id"] = persona.pk
                item["nombre"] = persona.nombre
                if nombre and nombre.casefold() != persona.nombre.casefold():
                    item["aviso"] = "Se conserva el nombre registrado."
                existente = normalizar_telefono(persona.telefono)
                if existente and telefono and existente != telefono:
                    raise ValidationError("El teléfono no coincide con el registro. Revísalo en Personas.")
                if not existente and telefono:
                    if not usuario.has_perm("acceso_obra.change_personaacceso"):
                        raise ValidationError("Sin permiso para completar el teléfono.")
                    item["accion"] = "completar_telefono"
                else:
                    item["accion"] = "existente"
                item["telefono"] = existente or telefono
                if AutorizacionAcceso.objects.filter(
                    persona=persona, recinto=recinto, revocada_at__isnull=True,
                    vigencia_desde__lt=hasta, vigencia_hasta__gt=desde,
                ).exists():
                    raise ValidationError("Ya existe una autorización que se superpone a la vigencia.")
            else:
                if not usuario.has_perm("acceso_obra.add_personaacceso"):
                    raise ValidationError("Sin permiso para crear colaboradores.")
                if not nombre:
                    raise ValidationError("Indica el nombre del nuevo colaborador.")
                item["accion"] = "nueva"
            if not item["telefono"]:
                item["aviso"] += " Sin teléfono; no podrá enviarse por WhatsApp hasta completarlo."
        except ValidationError as exc:
            item["error"] = " ".join(exc.messages)
    return resultado


@transaction.atomic
def confirmar_importacion(filas, esperado, *, recinto_id, desde, hasta, motivo, usuario):
    comprobar_permiso(usuario)
    recinto = Recinto.objects.select_for_update().filter(pk=recinto_id).first()
    if recinto is None:
        raise ValidationError("El recinto ya no existe.")
    # Bloquear personas existentes en PostgreSQL. En SQLite una escritura concurrente
    # puede producir OperationalError; la vista devuelve un aviso sin guardar parcialmente.
    ids = [r["persona_id"] for r in esperado if r["persona_id"] is not None]
    list(PersonaAcceso.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    resultado = previsualizar(filas, recinto=recinto, desde=desde, hasta=hasta,
                             motivo=motivo, usuario=usuario)
    if any(r["error"] for r in resultado) or resultado != esperado:
        raise ValidationError("Los datos cambiaron o existen errores. Vuelve a cargar el Excel.")
    creadas = 0
    nuevas = 0
    for item in resultado:
        if item["accion"] == "nueva":
            persona = PersonaAcceso(nombre=item["nombre"], identificacion=item["rut"],
                                     telefono=item["telefono"], tipo_persona="empleado",
                                     es_interno=True)
            persona.full_clean(validate_unique=False)
            persona.save()
            nuevas += 1
        else:
            persona = PersonaAcceso.objects.get(pk=item["persona_id"])
            if item["accion"] == "completar_telefono":
                persona.telefono = item["telefono"]
                persona.save(update_fields=["telefono"])
        autorizacion = AutorizacionAcceso(persona=persona, recinto=recinto, vigencia_desde=desde,
                                           vigencia_hasta=hasta, motivo=motivo, creada_por=usuario)
        autorizacion.full_clean()
        autorizacion.save()
        creadas += 1
    return creadas, nuevas

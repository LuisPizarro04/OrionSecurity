"""Envío síncrono, sin reintentos automáticos, mediante n8n.

El token se reserva antes de la operación externa, nunca se guarda en claro.
Un resultado ambiguo conserva el hash y bloquea los siguientes envíos.
"""
import base64
from io import BytesIO
from urllib.parse import urlsplit

import requests
from PIL import Image
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from acceso_obra.models import AutorizacionAcceso, IntentoEnvioWhatsApp
from .importacion import normalizar_telefono
from .qr import generar_token, calcular_hash, generar_imagen_qr

ESTADO = IntentoEnvioWhatsApp.Estado
ENVIO = AutorizacionAcceso.EstadoEnvio
RECHAZOS = {
    "payload_invalido", "envios_deshabilitados", "error_carga_media", "meta_rechazo"
}


def verificar_permiso(usuario):
    if not (usuario.is_authenticated and usuario.is_active and usuario.is_staff
            and usuario.has_perm("acceso_obra.change_autorizacionacceso")):
        raise PermissionDenied("No tienes permiso para enviar autorizaciones.")


def configuracion(simular):
    url = settings.ORION_WHATSAPP_WEBHOOK_URL
    clave = settings.ORION_WHATSAPP_API_KEY
    try:
        parsed = urlsplit(url)
        valida = parsed.scheme == "https" and parsed.hostname and not (
            parsed.username or parsed.password or parsed.query or parsed.fragment
        )
    except ValueError:
        valida = False
    if not valida or not clave:
        raise ValidationError("Configura la URL HTTPS y la API Key de n8n.")
    if not simular and not settings.ORION_WHATSAPP_REAL_ENABLED:
        raise ValidationError("Los envíos reales están deshabilitados en Django.")
    return url, clave


def imagen_whatsapp(token):
    """QR completo, con márgenes y fondo horizontal; sin interpolación borrosa."""
    with Image.open(generar_imagen_qr(token)) as qr:
        qr = qr.convert("RGB")
        escala = max(1, 490 // qr.width)
        qr = qr.resize((qr.width * escala, qr.height * escala), Image.Resampling.NEAREST)
        if qr.width > 560:
            raise ValidationError("El tamaño del QR supera el límite previsto.")
        canvas = Image.new("RGB", (1200, 630), "white")
        canvas.paste(qr, ((1200 - qr.width) // 2, (630 - qr.height) // 2))
        output = BytesIO()
        canvas.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def _validar_autorizacion(a):
    if not a or a.consumida_at or a.revocada_at or a.vigencia_hasta <= timezone.now():
        raise ValidationError("La autorización no está disponible o expiró.")
    if not a.persona.activo or not a.recinto.activo:
        raise ValidationError("La persona o el recinto no están activos.")
    telefono = normalizar_telefono(a.persona.telefono)
    if not telefono:
        raise ValidationError("El colaborador no tiene teléfono.")
    return telefono


@transaction.atomic
def _reservar(autorizacion_id, usuario, simular, token_hash):
    # No se incluye network I/O dentro de la transacción.
    a = (AutorizacionAcceso.objects.select_for_update()
         .filter(pk=autorizacion_id).first())
    telefono = _validar_autorizacion(a)
    if not simular:
        # CAS también evita reservas duplicadas en SQLite.
        count = AutorizacionAcceso.objects.filter(
            pk=a.pk, consumida_at__isnull=True, revocada_at__isnull=True,
            vigencia_hasta__gt=timezone.now(), persona__activo=True, recinto__activo=True,
            token_hash__isnull=True,
            estado_envio__in=[ENVIO.PENDIENTE, ENVIO.ERROR],
        ).update(token_hash=token_hash, estado_envio=ENVIO.PROCESANDO,
                 whatsapp_message_id="", enviada_at=None)
        if count != 1:
            raise ValidationError("Ya hay un QR emitido, un envío realizado o un intento en revisión. No se ha enviado otro.")
    intento = IntentoEnvioWhatsApp.objects.create(
        autorizacion=a, usuario=usuario, simulacion=simular,
        telefono_final=telefono[-4:],
    )
    # No guardar el teléfono completo ni el QR en la auditoría.
    datos = {
        "solicitud_id": str(intento.pk), "autorizacion_id": str(a.pk),
        "telefono": telefono, "nombre": a.persona.nombre, "recinto": a.recinto.nombre,
        "desde": timezone.localtime(a.vigencia_desde).strftime("%d/%m/%Y %H:%M"),
        "hasta": timezone.localtime(a.vigencia_hasta).strftime("%d/%m/%Y %H:%M"),
        "simular": simular,
    }
    return intento.pk, datos


def _entero(v):
    return v if type(v) is int and 0 <= v <= 2147483647 else None


def interpretar_respuesta(respuesta, datos):
    """No aceptar un resultado que no pertenezca a la solicitud actual."""
    status = respuesta.status_code
    try:
        body = respuesta.json()
    except ValueError:
        body = None
    base = dict(estado=ESTADO.INCIERTO, codigo="resultado_incierto",
                http_status=status, meta_codigo=None, meta_subcodigo=None, whatsapp_message_id="")
    if not isinstance(body, dict) or (
        type(body.get("contrato")) is not int or body.get("contrato") != 1
        or body.get("solicitud_id") != datos["solicitud_id"]
        or body.get("autorizacion_id") != datos["autorizacion_id"]
    ):
        return base
    base.update(meta_codigo=_entero(body.get("meta_codigo")),
                meta_subcodigo=_entero(body.get("meta_subcodigo")))
    estado, codigo, wamid = body.get("estado"), body.get("codigo"), body.get("whatsapp_message_id")
    if status == 200 and datos["simular"] and estado == "simulado" and codigo == "simulacion_correcta" and wamid is None:
        base.update(estado=ESTADO.SIMULADO, codigo=codigo)
    elif (status == 200 and not datos["simular"] and estado == "aceptado" and codigo == "meta_aceptado"
          and isinstance(wamid, str) and wamid.startswith("wamid.") and 6 < len(wamid) <= 255
          and not any(c.isspace() for c in wamid)):
        base.update(estado=ESTADO.ACEPTADO, codigo=codigo, whatsapp_message_id=wamid)
    elif (estado == "rechazado" and wamid is None and isinstance(codigo, str) and
          (codigo, status) in {("payload_invalido",422),("envios_deshabilitados",409),
                               ("error_carga_media",502),("meta_rechazo",502)}):
        base.update(estado=ESTADO.RECHAZADO, codigo=codigo)
    return base


@transaction.atomic
def _finalizar(intento_id, token_hash, resultado):
    intento = IntentoEnvioWhatsApp.objects.select_for_update().get(pk=intento_id)
    if intento.estado != ESTADO.PROCESANDO:
        raise ValidationError("El intento ya fue resuelto.")
    if not intento.simulacion:
        estado = resultado["estado"]
        cambios = {"estado_envio": ENVIO.INCIERTO}
        if estado == ESTADO.ACEPTADO:
            cambios.update(estado_envio=ENVIO.ENVIADO, whatsapp_message_id=resultado["whatsapp_message_id"],
                           enviada_at=timezone.now())
        elif estado == ESTADO.RECHAZADO:
            # Rechazo explícito: no hay QR entregado. Permite nuevo intento.
            cambios.update(estado_envio=ENVIO.ERROR, token_hash=None)
        actualizados = AutorizacionAcceso.objects.filter(
            pk=intento.autorizacion_id, estado_envio=ENVIO.PROCESANDO, token_hash=token_hash,
        ).update(**cambios)
        if actualizados != 1:
            resultado = dict(resultado, estado=ESTADO.INCIERTO, codigo="reserva_modificada")
    for key,value in resultado.items():
        setattr(intento,key,value)
    intento.finalizado_at = timezone.now()
    intento.save(update_fields=[*resultado, "finalizado_at"])
    return intento


def enviar_autorizacion(autorizacion_id, usuario, *, simular=True):
    verificar_permiso(usuario)
    if type(simular) is not bool:
        raise ValidationError("Modo de envío inválido.")
    url, clave = configuracion(simular)
    token = generar_token()
    token_hash = calcular_hash(token)
    qr_texto = imagen_whatsapp(token)
    intento_id, datos = _reservar(autorizacion_id, usuario, simular, token_hash)
    datos["qr_base64"] = qr_texto
    try:
        respuesta = requests.post(url, json=datos, headers={"X-Orion-Key": clave},
                                  timeout=(5, 60), allow_redirects=False)
        resultado = interpretar_respuesta(respuesta, datos)
    except requests.RequestException:
        resultado = dict(estado=ESTADO.INCIERTO, codigo="sin_respuesta_confirmada", http_status=None,
                         meta_codigo=None, meta_subcodigo=None, whatsapp_message_id="")
    return _finalizar(intento_id, token_hash, resultado)

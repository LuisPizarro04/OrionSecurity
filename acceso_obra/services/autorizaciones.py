from django.db import OperationalError, IntegrityError
from .integridad import conflicto_unicidad
from acceso_obra.models import RegistroAcceso
from io import BytesIO

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from acceso_obra.models import (
    AutorizacionAcceso,
    EventoAccesoQR,
    PersonaAcceso,
    Recinto,
)

from .qr import (
    generar_token,
    calcular_hash,
    generar_imagen_qr,
)
from guardias.models import Guardia

from .qr import extraer_token

def _autorizaciones_activas():
    """Filtros sin JOIN en la tabla que se modifica.

    En PostgreSQL, una actualización con JOIN puede convertirse en un
    UPDATE ... WHERE id IN (SELECT ...), cuya subconsulta conserva la
    instantánea anterior a un bloqueo concurrente. Los predicados sobre
    token_hash, consumida_at y revocada_at deben permanecer en el WHERE
    exterior del UPDATE, para que se vuelvan a comprobar al desbloquear.
    """
    return AutorizacionAcceso.objects.filter(
        persona_id__in=PersonaAcceso.objects.filter(activo=True).values("pk"),
        recinto_id__in=Recinto.objects.filter(activo=True).values("pk"),
    )


@transaction.atomic
def emitir_qr(
    autorizacion_id,
    usuario,
    *,
    reemitir=False,
) -> BytesIO:
    """
    Emite un QR para una autorización existente.

    Si reemitir=True, reemplaza el token anterior,
    invalidando el QR previamente generado.
    """

    if (
        not usuario.is_authenticated
        or not usuario.is_active
        or not usuario.has_perm(
            "acceso_obra.change_autorizacionacceso"
        )
    ):
        raise PermissionDenied(
            "No tienes permisos para emitir códigos QR."
        )

    token = generar_token()
    token_hash = calcular_hash(token)
    imagen = generar_imagen_qr(token)

    ahora = timezone.now()

    queryset = _autorizaciones_activas().filter(
        pk=autorizacion_id,
        consumida_at__isnull=True,
        revocada_at__isnull=True,
        vigencia_hasta__gt=ahora,
    )

    # Una regeneración durante un envío podría invalidar el QR entregado.
    queryset = queryset.exclude(estado_envio__in=[
        AutorizacionAcceso.EstadoEnvio.PROCESANDO,
        AutorizacionAcceso.EstadoEnvio.INCIERTO,
    ])

    if reemitir:
        queryset = queryset.filter(
            token_hash__isnull=False
        )
    else:
        queryset = queryset.filter(
            token_hash__isnull=True
        )

    actualizadas = queryset.update(
        token_hash=token_hash,
        estado_envio=AutorizacionAcceso.EstadoEnvio.PENDIENTE,
        whatsapp_message_id="",
        enviada_at=None,
    )

    if actualizadas != 1:
        raise ValidationError(
            "No es posible emitir el QR. "
            "Revisa la vigencia, el estado de la autorización "
            "y si ya tiene un código emitido."
        )

    autorizacion = AutorizacionAcceso.objects.get(
        pk=autorizacion_id
    )

    EventoAccesoQR.objects.create(
        autorizacion=autorizacion,
        usuario=usuario,
        recinto=autorizacion.recinto,
        accion=(
            EventoAccesoQR.Accion.REENVIO
            if reemitir
            else EventoAccesoQR.Accion.EMISION
        ),
        resultado=EventoAccesoQR.Resultado.EXITOSO,
        detalle=(
            "QR anterior invalidado y reemplazado."
            if reemitir
            else "Código QR emitido correctamente."
        ),
    )

    return imagen
def registrar_evento(
    *,
    usuario,
    accion,
    resultado,
    autorizacion=None,
    guardia=None,
    recinto=None,
    detalle="",
):
    return EventoAccesoQR.objects.create(
        usuario=usuario,
        autorizacion=autorizacion,
        guardia=guardia,
        recinto=recinto,
        accion=accion,
        resultado=resultado,
        detalle=detalle,
    )

def obtener_guardia(usuario):
    if (
        not usuario.is_authenticated
        or not usuario.is_active
    ):
        return None

    return Guardia.objects.select_related(
        "recinto_asignado"
    ).filter(
        user=usuario,
        recinto_asignado__isnull=False,
        recinto_asignado__activo=True,
    ).first()



def comprobar_autorizacion(
    autorizacion,
    guardia,
    ahora=None,
):
    resultado = EventoAccesoQR.Resultado
    ahora = ahora or timezone.now()

    if autorizacion is None:
        return resultado.NO_ENCONTRADO

    if autorizacion.recinto_id != guardia.recinto_asignado_id:
        return resultado.RECINTO_INCORRECTO

    if not autorizacion.persona.activo:
        return resultado.INACTIVO

    if not autorizacion.recinto.activo:
        return resultado.INACTIVO

    if autorizacion.revocada_at:
        return resultado.REVOCADO

    if autorizacion.consumida_at:
        return resultado.UTILIZADO

    if ahora < autorizacion.vigencia_desde:
        return resultado.NO_VIGENTE

    if ahora >= autorizacion.vigencia_hasta:
        return resultado.EXPIRADO

    return resultado.VALIDO


def validar_qr(payload, usuario):

    resultado = EventoAccesoQR.Resultado
    accion = EventoAccesoQR.Accion.VALIDACION

    if (
        not usuario.is_authenticated
        or not usuario.is_active
    ):
        raise PermissionDenied(
            "Debes iniciar sesión."
        )

    guardia = obtener_guardia(usuario)

    if guardia is None:
        registrar_evento(
            usuario=usuario,
            accion=accion,
            resultado=resultado.NO_AUTORIZADO,
            detalle="Usuario sin recinto habilitado.",
        )

        return {
            "valido": False,
            "codigo": resultado.NO_AUTORIZADO,
        }

    recinto = guardia.recinto_asignado

    try:
        token = extraer_token(payload)

    except ValueError:
        registrar_evento(
            usuario=usuario,
            guardia=guardia,
            recinto=recinto,
            accion=accion,
            resultado=resultado.INVALIDO,
        )

        return {
            "valido": False,
            "codigo": resultado.INVALIDO,
        }

    token_hash = calcular_hash(token)

    autorizacion = (
        AutorizacionAcceso.objects
        .select_related("persona", "recinto")
        .filter(token_hash=token_hash)
        .first()
    )

    codigo = comprobar_autorizacion(
        autorizacion,
        guardia,
    )

    registrar_evento(
        usuario=usuario,
        guardia=guardia,
        recinto=recinto,
        autorizacion=autorizacion,
        accion=accion,
        resultado=codigo,
    )

    if codigo != resultado.VALIDO:
        return {
            "valido": False,
            "codigo": codigo,
        }

    identificacion = autorizacion.persona.identificacion

    identificacion_enmascarada = (
        "*" * max(0, len(identificacion) - 4)
        + identificacion[-4:]
    )

    return {
        "valido": True,
        "codigo": resultado.VALIDO,
        "autorizacion_id": str(autorizacion.pk),
        "persona": {
            "nombre": autorizacion.persona.nombre,
            "identificacion": identificacion_enmascarada,
            "empresa": autorizacion.persona.empresa,
            "tipo_persona": autorizacion.persona.tipo_persona,
        },
        "recinto": autorizacion.recinto.nombre,
        "vigencia_desde": (
            autorizacion.vigencia_desde.isoformat()
        ),
        "vigencia_hasta": (
            autorizacion.vigencia_hasta.isoformat()
        ),
        "motivo": autorizacion.motivo,
    }


def confirmar_ingreso(
    payload,
    usuario,
    *,
    identidad_confirmada=False,
):
    resultado = EventoAccesoQR.Resultado
    accion = EventoAccesoQR.Accion.CONFIRMACION

    if (
        not usuario.is_authenticated
        or not usuario.is_active
    ):
        raise PermissionDenied(
            "Debes iniciar sesión."
        )

    guardia = obtener_guardia(usuario)

    def rechazar(codigo, autorizacion=None):
        registrar_evento(
            usuario=usuario,
            guardia=guardia,
            recinto=(
                guardia.recinto_asignado
                if guardia else None
            ),
            autorizacion=autorizacion,
            accion=accion,
            resultado=codigo,
        )

        return {
            "exitoso": False,
            "codigo": codigo,
        }

    if guardia is None:
        return rechazar(resultado.NO_AUTORIZADO)

    if identidad_confirmada is not True:
        return rechazar(
            resultado.IDENTIDAD_NO_CONFIRMADA
        )

    try:
        token = extraer_token(payload)

    except ValueError:
        return rechazar(resultado.INVALIDO)

    token_hash = calcular_hash(token)
    ahora = timezone.now()
    autorizacion = None

    try:
        with transaction.atomic():

            actualizadas = (
                _autorizaciones_activas().filter(
                    token_hash=token_hash,
                    recinto_id=guardia.recinto_asignado_id,
                    consumida_at__isnull=True,
                    revocada_at__isnull=True,
                    vigencia_desde__lte=ahora,
                    vigencia_hasta__gt=ahora,
                ).update(
                    consumida_at=ahora
                )
            )

            if actualizadas != 1:
                autorizacion = (
                    AutorizacionAcceso.objects
                    .select_related("persona", "recinto")
                    .filter(token_hash=token_hash)
                    .first()
                )

                codigo = comprobar_autorizacion(
                    autorizacion,
                    guardia,
                )

                if codigo == resultado.VALIDO:
                    codigo = resultado.ERROR

                return rechazar(
                    codigo,
                    autorizacion,
                )

            autorizacion = (
                AutorizacionAcceso.objects
                .select_related(
                    "persona",
                    "recinto",
                    "creada_por",
                )
                .get(token_hash=token_hash)
            )

            registro = RegistroAcceso.objects.create(
                persona=autorizacion.persona,
                recinto=autorizacion.recinto,
                guardia=guardia,
                autorizacion=autorizacion,
                motivo_visita="trabajo_autorizado",
                metodo_verificacion="qr",
                comentario=autorizacion.motivo,
                autorizado_por=(
                    autorizacion.creada_por.get_username()
                ),
            )

            registrar_evento(
                usuario=usuario,
                guardia=guardia,
                recinto=autorizacion.recinto,
                autorizacion=autorizacion,
                accion=accion,
                resultado=resultado.INGRESO_REGISTRADO,
                detalle=(
                    "Identidad confirmada por el guardia. "
                    "QR consumido correctamente."
                ),
            )

            return {
                "exitoso": True,
                "codigo": resultado.INGRESO_REGISTRADO,
                "registro_id": str(registro.pk),
                "autorizacion_id": str(autorizacion.pk),
                "fecha_hora_entrada": (
                    registro.fecha_hora_entrada.isoformat()
                ),
            }

    except IntegrityError as exc:
        # El bloque atomic ya hizo rollback, incluido consumida_at.
        # No ocultar conflictos de constraints ajenos a este ingreso.
        duplicado_persona = conflicto_unicidad(
            exc, "persona_ingreso_activo_unico",
            "acceso_obra_registroacceso.persona_id, acceso_obra_registroacceso.recinto_id",
        )
        duplicado_autorizacion = conflicto_unicidad(
            exc, "acceso_obra_registroacceso_autorizacion_id_key",
            "acceso_obra_registroacceso.autorizacion_id",
        )
        if autorizacion is None or not (duplicado_persona or duplicado_autorizacion):
            raise

        # La misma autorización tiene prioridad sobre un ingreso activo
        # de otra autorización. Comprobarlo fuera de la transacción fallida.
        if RegistroAcceso.objects.filter(autorizacion_id=autorizacion.pk).exists():
            return rechazar(resultado.UTILIZADO, autorizacion)
        if duplicado_persona:
            return rechazar(resultado.INGRESO_DUPLICADO, autorizacion)
        # Una violación sin registro verificable requiere investigación.
        raise

    except OperationalError as exc:
        if "locked" not in str(exc).lower():
            raise

        return {
            "exitoso": False,
            "codigo": "reintentar",
        }


@transaction.atomic
def revocar_autorizacion(
    autorizacion_id,
    usuario,
):
    if (
        not usuario.is_authenticated
        or not usuario.is_active
        or not usuario.has_perm(
            "acceso_obra.change_autorizacionacceso"
        )
    ):
        raise PermissionDenied(
            "No tienes permisos para revocar autorizaciones."
        )

    ahora = timezone.now()

    actualizadas = (
        AutorizacionAcceso.objects.filter(
            pk=autorizacion_id,
            consumida_at__isnull=True,
            revocada_at__isnull=True,
            vigencia_hasta__gt=ahora,
        ).update(
            revocada_at=ahora,
            revocada_por=usuario,
        )
    )

    if actualizadas != 1:
        raise ValidationError(
            "No es posible revocar esta autorización. "
            "Puede estar utilizada, expirada, revocada "
            "o no existir."
        )

    autorizacion = AutorizacionAcceso.objects.get(
        pk=autorizacion_id
    )

    registrar_evento(
        usuario=usuario,
        autorizacion=autorizacion,
        recinto=autorizacion.recinto,
        accion=EventoAccesoQR.Accion.REVOCACION,
        resultado=EventoAccesoQR.Resultado.EXITOSO,
        detalle="Autorización revocada por el usuario.",
    )

    return autorizacion

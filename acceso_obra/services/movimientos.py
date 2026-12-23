from datetime import datetime, time, timedelta
from django.db.models import Q
from .jornada import evaluar_jornada, ZONA_HORARIA
from django.utils import timezone
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, OperationalError, IntegrityError
from .integridad import conflicto_unicidad
from django.db.models import Value
from django.db.models.functions import Replace, Upper

from acceso_obra.models import (
    PersonaAcceso,
    RegistroAcceso,
    RegistroVehiculo,
)
from .autorizaciones import obtener_guardia


def normalizar_identificacion(identificacion):

    if not isinstance(identificacion, str):
        raise ValidationError("Identificación inválida.")

    identificacion = identificacion.strip().upper()

    # Normalizar identificaciones con formato de RUT.
    if re.fullmatch(r"[0-9.\-\s]+[0-9K]", identificacion):
        identificacion = re.sub(
            r"[.\-\s]",
            "",
            identificacion,
        )

    if not identificacion or len(identificacion) > 50:
        raise ValidationError("Identificación inválida.")

    return identificacion


def exigir_guardia(usuario):

    guardia = obtener_guardia(usuario)

    if guardia is None:
        raise PermissionDenied(
            "El usuario no tiene un recinto habilitado."
        )

    return guardia


def respuesta(codigo, exitoso=False, **datos):

    return {
        "exitoso": exitoso,
        "codigo": codigo,
        **datos,
    }


def obtener_persona(identificacion):

    identificacion = normalizar_identificacion(
        identificacion
    )

    queryset = PersonaAcceso.objects.annotate(
        identificacion_mayuscula=Upper("identificacion")
    )

    if re.fullmatch(r"[0-9]+[0-9K]", identificacion):

        queryset = queryset.annotate(
            identificacion_normalizada=Replace(
                Replace(
                    Replace(
                        "identificacion_mayuscula",
                        Value("."),
                        Value(""),
                    ),
                    Value("-"),
                    Value(""),
                ),
                Value(" "),
                Value(""),
            )
        ).filter(
            identificacion_normalizada=identificacion
        )

    else:

        queryset = queryset.filter(
            identificacion_mayuscula=identificacion
        )

    coincidencias = list(queryset[:2])

    if len(coincidencias) > 1:
        raise ValidationError(
            "Existen identificaciones duplicadas. "
            "Contacta a administración."
        )

    return coincidencias[0] if coincidencias else None


def datos_persona(persona):

    return {
        "id": persona.pk,
        "nombre": persona.nombre,
        "identificacion": persona.identificacion,
        "tipo_persona": persona.tipo_persona,
        "empresa": persona.empresa,
        "es_interno": persona.es_interno,
        "activo": persona.activo,
    }


def buscar_persona(identificacion, usuario):

    guardia = exigir_guardia(usuario)

    persona = obtener_persona(identificacion)

    if persona is None:
        return respuesta("persona_no_encontrada")

    ingreso_activo = RegistroAcceso.objects.filter(
        persona=persona,
        recinto_id=guardia.recinto_asignado_id,
        fecha_hora_salida__isnull=True,
    ).exists()

    return respuesta(
        "persona_encontrada",
        exitoso=True,
        persona=datos_persona(persona),
        ingreso_activo=ingreso_activo,
        jornada=evaluar_jornada(
            guardia.recinto_asignado
        ),
    )


def registrar_ingreso_persona(
    usuario,
    *,
    identificacion,
    motivo_visita,
    autorizado_por,
    comentario="",
    nombre=None,
    tipo_persona=None,
    empresa=None,
):

    try:

        with transaction.atomic():

            guardia = exigir_guardia(usuario)
            recinto = guardia.recinto_asignado

            identificacion = normalizar_identificacion(
                identificacion
            )

            persona = obtener_persona(identificacion)

            if persona is not None:

                persona = (
                    PersonaAcceso.objects
                    .select_for_update()
                    .get(pk=persona.pk)
                )

                if not persona.activo:
                    return respuesta("persona_inactiva")

                if persona.es_interno:

                    jornada = evaluar_jornada(recinto)

                    if jornada["es_habitual"]:

                        return respuesta(
                            "no_requiere_registro",
                            persona=datos_persona(persona),
                            jornada=jornada,
                        )

                    return respuesta(
                        "requiere_qr",
                        persona=datos_persona(persona),
                        jornada=jornada,
                    )

            motivos_permitidos = {
                "entrevista",
                "contratacion",
                "entrega_material",
                "visita_general",
            }

            if motivo_visita not in motivos_permitidos:
                raise ValidationError(
                    "Motivo de visita no permitido."
                )

            if not isinstance(autorizado_por, str):
                raise ValidationError(
                    "Debes indicar quién autoriza el ingreso."
                )

            autorizado_por = autorizado_por.strip()

            if not autorizado_por or len(autorizado_por) > 100:
                raise ValidationError(
                    "Debes indicar quién autoriza el ingreso."
                )

            if not isinstance(comentario, str):
                raise ValidationError(
                    "Comentario inválido."
                )

            if persona is None:

                if not isinstance(nombre, str):
                    raise ValidationError(
                        "Debes indicar el nombre de la persona."
                    )

                nombre = nombre.strip()

                if not nombre or len(nombre) > 100:
                    raise ValidationError(
                        "Nombre inválido."
                    )

                tipos_permitidos = {
                    "visitante",
                    "proveedor",
                    "empleado",
                }

                if tipo_persona not in tipos_permitidos:
                    raise ValidationError(
                        "Tipo de persona inválido."
                    )

                if empresa is not None:
                    if not isinstance(empresa, str):
                        raise ValidationError(
                            "Empresa inválida."
                        )

                    empresa = empresa.strip()

                    if len(empresa) > 100:
                        raise ValidationError(
                            "Empresa inválida."
                        )

                persona = PersonaAcceso(
                    nombre=nombre,
                    identificacion=identificacion,
                    tipo_persona=tipo_persona,
                    empresa=empresa,
                    es_interno=False,
                    activo=True,
                )

                persona.full_clean()
                persona.save()

            ingreso_activo = RegistroAcceso.objects.filter(
                persona=persona,
                recinto=recinto,
                fecha_hora_salida__isnull=True,
            ).exists()

            if ingreso_activo:
                return respuesta("ingreso_duplicado")

            registro = RegistroAcceso.objects.create(
                persona=persona,
                recinto=recinto,
                guardia=guardia,
                motivo_visita=motivo_visita,
                comentario=comentario.strip(),
                metodo_verificacion="manual",
                autorizado_por=autorizado_por,
            )

            return respuesta(
                "ingreso_registrado",
                exitoso=True,
                registro_id=str(registro.pk),
                persona=datos_persona(persona),
                recinto=recinto.nombre,
                fecha_hora_entrada=(
                    registro.fecha_hora_entrada.isoformat()
                ),
            )

    except IntegrityError as exc:
        if conflicto_unicidad(
            exc, "persona_ingreso_activo_unico",
            "acceso_obra_registroacceso.persona_id, acceso_obra_registroacceso.recinto_id",
        ):
            return respuesta("ingreso_duplicado")

        if conflicto_unicidad(
            exc, "acceso_obra_personaacceso_identificacion_key",
            "acceso_obra_personaacceso.identificacion",
        ):
            return respuesta("reintentar")

        raise

    except OperationalError as exc:

        if "locked" not in str(exc).lower():
            raise

        return respuesta("reintentar")
def normalizar_patente(patente):

    if not isinstance(patente, str):
        raise ValidationError("Patente inválida.")

    patente = re.sub(
        r"[\s.\-]",
        "",
        patente.upper(),
    )

    if not re.fullmatch(r"[A-Z0-9]{4,10}", patente):
        raise ValidationError("Patente inválida.")

    return patente


def registrar_ingreso_vehiculo(
    usuario,
    *,
    patente,
    persona,
    tipo_vehiculo,
    motivo_visita,
    autorizado_por,
    empresa=None,
    comentario="",
):

    try:

        with transaction.atomic():

            guardia = exigir_guardia(usuario)
            recinto = guardia.recinto_asignado

            patente = normalizar_patente(patente)

            if not isinstance(persona, str):
                raise ValidationError(
                    "Debes indicar el nombre del conductor."
                )

            persona = persona.strip()

            if not persona or len(persona) > 200:
                raise ValidationError(
                    "Nombre del conductor inválido."
                )

            tipos_permitidos = dict(
                RegistroVehiculo.TIPO_VEHICULO_CHOICES
            )

            if tipo_vehiculo not in tipos_permitidos:
                raise ValidationError(
                    "Tipo de vehículo inválido."
                )

            motivos_permitidos = {
                "entrevista",
                "contratacion",
                "entrega_material",
                "visita_general",
            }

            if motivo_visita not in motivos_permitidos:
                raise ValidationError(
                    "Motivo de visita inválido."
                )

            if not isinstance(autorizado_por, str):
                raise ValidationError(
                    "Debes indicar quién autoriza el ingreso."
                )

            autorizado_por = autorizado_por.strip()

            if not autorizado_por or len(autorizado_por) > 100:
                raise ValidationError(
                    "Responsable de autorización inválido."
                )

            if empresa is not None:

                if not isinstance(empresa, str):
                    raise ValidationError("Empresa inválida.")

                empresa = empresa.strip()

                if len(empresa) > 200:
                    raise ValidationError("Empresa inválida.")

            if not isinstance(comentario, str):
                raise ValidationError("Comentario inválido.")

            ingreso_activo = (
                RegistroVehiculo.objects.annotate(
                    patente_normalizada=Replace(
                        Replace(
                            Replace(
                                Upper("patente"),
                                Value("-"),
                                Value(""),
                            ),
                            Value("."),
                            Value(""),
                        ),
                        Value(" "),
                        Value(""),
                    )
                ).filter(
                    patente_normalizada=patente,
                    recinto=recinto,
                    fecha_hora_salida__isnull=True,
                ).exists()
            )

            if ingreso_activo:
                return respuesta("ingreso_duplicado")

            registro = RegistroVehiculo.objects.create(
                persona=persona,
                empresa=empresa,
                patente=patente,
                tipo_vehiculo=tipo_vehiculo,
                motivo_visita=motivo_visita,
                autorizado_por=autorizado_por,
                comentario=comentario.strip(),
                recinto=recinto,
                guardia=guardia,
                es_interno=False,
            )

            return respuesta(
                "ingreso_registrado",
                exitoso=True,
                registro_id=str(registro.pk),
                patente=registro.patente,
                conductor=registro.persona,
                recinto=recinto.nombre,
                fecha_hora_entrada=(
                    registro.fecha_hora_entrada.isoformat()
                ),
            )

    except IntegrityError as exc:
        if conflicto_unicidad(exc, "vehiculo_ingreso_activo_unico"):
            return respuesta("ingreso_duplicado")
        raise

    except OperationalError as exc:

        if "locked" not in str(exc).lower():
            raise

        return respuesta("reintentar")

def _registrar_salida(modelo, registro_id, usuario):

    try:

        with transaction.atomic():

            guardia = exigir_guardia(usuario)

            queryset = modelo.objects.filter(
                pk=registro_id,
                recinto_id=guardia.recinto_asignado_id,
            )

            ahora = timezone.now()

            actualizados = queryset.filter(
                fecha_hora_salida__isnull=True,
                fecha_hora_entrada__lte=ahora,
            ).update(
                fecha_hora_salida=ahora,
                guardia_salida=guardia,
            )

            if actualizados != 1:

                registro = queryset.first()

                if registro is None:
                    return respuesta(
                        "registro_no_encontrado"
                    )

                if registro.fecha_hora_salida:
                    return respuesta(
                        "salida_ya_registrada"
                    )

                return respuesta(
                    "fecha_entrada_invalida"
                )

            return respuesta(
                "salida_registrada",
                exitoso=True,
                registro_id=str(registro_id),
                fecha_hora_salida=ahora.isoformat(),
                recinto=guardia.recinto_asignado.nombre,
            )

    except OperationalError as exc:

        if "locked" not in str(exc).lower():
            raise

        return respuesta("reintentar")


def registrar_salida_persona(registro_id, usuario):

    return _registrar_salida(
        RegistroAcceso,
        registro_id,
        usuario,
    )


def registrar_salida_vehiculo(registro_id, usuario):

    return _registrar_salida(
        RegistroVehiculo,
        registro_id,
        usuario,
    )

def serializar_fecha(fecha):

    if fecha is None:
        return None

    return timezone.localtime(
        fecha,
        ZONA_HORARIA,
    ).isoformat()


def serializar_guardia(guardia):

    if guardia is None:
        return None

    return (
        guardia.user.get_full_name()
        or guardia.user.get_username()
    )


def serializar_movimiento_persona(registro):

    return {
        "id": registro.pk,
        "tipo_movimiento": "persona",
        "persona_id": registro.persona_id,
        "nombre": registro.persona.nombre,
        "identificacion": registro.persona.identificacion,
        "tipo_persona": registro.persona.tipo_persona,
        "empresa": registro.persona.empresa,
        "es_interno": registro.persona.es_interno,
        "motivo_visita": registro.motivo_visita,
        "motivo_visita_display": (
            registro.get_motivo_visita_display()
        ),
        "metodo_verificacion": (
            registro.metodo_verificacion
        ),
        "autorizado_por": registro.autorizado_por,
        "comentario": registro.comentario,
        "fecha_hora_entrada": serializar_fecha(
            registro.fecha_hora_entrada
        ),
        "fecha_hora_salida": serializar_fecha(
            registro.fecha_hora_salida
        ),
        "guardia_entrada": serializar_guardia(
            registro.guardia
        ),
        "guardia_salida": serializar_guardia(
            registro.guardia_salida
        ),
        "estado": (
            "dentro"
            if registro.fecha_hora_salida is None
            else "fuera"
        ),
    }


def serializar_movimiento_vehiculo(registro):

    return {
        "id": registro.pk,
        "tipo_movimiento": "vehiculo",
        "patente": registro.patente,
        "conductor": registro.persona,
        "empresa": registro.empresa,
        "tipo_vehiculo": registro.tipo_vehiculo,
        "tipo_vehiculo_display": (
            registro.get_tipo_vehiculo_display()
        ),
        "es_interno": registro.es_interno,
        "motivo_visita": registro.motivo_visita,
        "motivo_visita_display": (
            registro.get_motivo_visita_display()
        ),
        "autorizado_por": registro.autorizado_por,
        "comentario": registro.comentario,
        "fecha_hora_entrada": serializar_fecha(
            registro.fecha_hora_entrada
        ),
        "fecha_hora_salida": serializar_fecha(
            registro.fecha_hora_salida
        ),
        "guardia_entrada": serializar_guardia(
            registro.guardia
        ),
        "guardia_salida": serializar_guardia(
            registro.guardia_salida
        ),
        "estado": (
            "dentro"
            if registro.fecha_hora_salida is None
            else "fuera"
        ),
    }

def queryset_personas(recinto_id):

    return RegistroAcceso.objects.filter(
        recinto_id=recinto_id,
    ).select_related(
        "persona",
        "guardia__user",
        "guardia_salida__user",
    ).order_by(
        "-fecha_hora_entrada"
    )


def queryset_vehiculos(recinto_id):

    return RegistroVehiculo.objects.filter(
        recinto_id=recinto_id,
    ).select_related(
        "guardia__user",
        "guardia_salida__user",
    ).order_by(
        "-fecha_hora_entrada"
    )


def obtener_movimientos_activos(usuario):

    guardia = exigir_guardia(usuario)
    recinto = guardia.recinto_asignado

    personas = queryset_personas(
        recinto.pk
    ).filter(
        fecha_hora_salida__isnull=True,
    )

    vehiculos = queryset_vehiculos(
        recinto.pk
    ).filter(
        fecha_hora_salida__isnull=True,
    )

    datos_personas = [
        serializar_movimiento_persona(registro)
        for registro in personas
    ]

    datos_vehiculos = [
        serializar_movimiento_vehiculo(registro)
        for registro in vehiculos
    ]

    return respuesta(
        "movimientos_activos",
        exitoso=True,
        recinto=recinto.nombre,
        resumen={
            "personas_dentro": len(datos_personas),
            "vehiculos_dentro": len(datos_vehiculos),
        },
        personas=datos_personas,
        vehiculos=datos_vehiculos,
    )


def obtener_movimientos_hoy(usuario):

    guardia = exigir_guardia(usuario)
    recinto = guardia.recinto_asignado

    ahora_local = timezone.localtime(
        timezone.now(),
        ZONA_HORARIA,
    )

    fecha = ahora_local.date()

    inicio = datetime.combine(
        fecha,
        time.min,
        tzinfo=ZONA_HORARIA,
    )

    fin = datetime.combine(
        fecha + timedelta(days=1),
        time.min,
        tzinfo=ZONA_HORARIA,
    )

    filtro_entrada = Q(
        fecha_hora_entrada__gte=inicio,
        fecha_hora_entrada__lt=fin,
    )

    filtro_salida = Q(
        fecha_hora_salida__gte=inicio,
        fecha_hora_salida__lt=fin,
    )

    personas = queryset_personas(
        recinto.pk
    ).filter(
        filtro_entrada | filtro_salida
    )

    vehiculos = queryset_vehiculos(
        recinto.pk
    ).filter(
        filtro_entrada | filtro_salida
    )

    personas = list(personas)
    vehiculos = list(vehiculos)

    def contar_eventos(registros, campo):

        return sum(
            1
            for registro in registros
            if getattr(registro, campo) is not None
            and inicio <= getattr(registro, campo) < fin
        )

    return respuesta(
        "movimientos_hoy",
        exitoso=True,
        recinto=recinto.nombre,
        fecha=fecha.isoformat(),
        resumen={
            "ingresos_personas": contar_eventos(
                personas,
                "fecha_hora_entrada",
            ),
            "salidas_personas": contar_eventos(
                personas,
                "fecha_hora_salida",
            ),
            "ingresos_vehiculos": contar_eventos(
                vehiculos,
                "fecha_hora_entrada",
            ),
            "salidas_vehiculos": contar_eventos(
                vehiculos,
                "fecha_hora_salida",
            ),
        },
        personas=[
            serializar_movimiento_persona(registro)
            for registro in personas
        ],
        vehiculos=[
            serializar_movimiento_vehiculo(registro)
            for registro in vehiculos
        ],
    )

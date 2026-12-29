"""Datos sintéticos para el entorno de desarrollo. Nunca invoca servicios de envío."""
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from acceso_obra.models import AutorizacionAcceso, PersonaAcceso, Recinto, RegistroAcceso, RegistroVehiculo
from guardias.models import Guardia

MARCA = "ORION-DEMO-V1"
RECINTOS = [f"ODV1-R{i:02d}" for i in range(1, 4)]
PERSONAS = [f"ODV1-P{i:03d}" for i in range(1, 51)]
GUARDIAS = [f"ODV1-G{i:02d}" for i in range(1, 7)]
USUARIOS = [f"orion_demo_g{i:02d}" for i in range(1, 7)]
PATENTES = [f"ODV1V{i:03d}" for i in range(1, 16)]
NOMBRES_RECINTO = ["DEMO · Obra Norte", "DEMO · Obra Centro", "DEMO · Obra Sur"]
NOMBRES = ["Camila", "Mateo", "Valentina", "Gabriel", "Sofía", "Diego", "Antonia", "Benjamín", "Isabel", "Tomás"]
APELLIDOS = ["Alerce", "Montaña", "Estero", "Bosque", "Mar"]
EMPRESA = "ORION-DEMO-V1"


def validar_entorno():
    # Una configuración ausente o ambigua debe fallar de forma segura.
    if getattr(settings, "PRODUCTION", True) or not settings.DEBUG:
        raise CommandError("Disponible únicamente en desarrollo (DJANGO_ENV=development y DJANGO_DEBUG=True).")
    nombre = str(connection.settings_dict["NAME"])
    if connection.vendor != "postgresql" or nombre not in {"orionsecurity_dev", "test_orionsecurity_dev"}:
        raise CommandError("Sólo se permite la base PostgreSQL orionsecurity_dev (o su base de pruebas).")
    return nombre


def _reservados():
    User = get_user_model()
    return (
        Recinto.objects.filter(codigo__in=RECINTOS),
        PersonaAcceso.objects.filter(identificacion_normalizada__in=PERSONAS),
        Guardia.objects.filter(dni__in=GUARDIAS),
        User.objects.filter(username__in=USUARIOS),
        RegistroAcceso.objects.filter(comentario=MARCA),
        RegistroVehiculo.objects.filter(comentario=MARCA),
        AutorizacionAcceso.objects.filter(motivo=MARCA),
    )


def _registrar_persona(persona, recinto, guardia, entrada, salida):
    registro = RegistroAcceso.objects.create(
        persona=persona, recinto=recinto, guardia=guardia,
        motivo_visita="trabajo_autorizado" if persona.es_interno else "visita_general",
        comentario=MARCA, metodo_verificacion="manual", autorizado_por=MARCA,
    )
    # auto_now_add se aplica al insertar; actualizar ambas marcas juntas
    # mantiene el CheckConstraint de orden cronológico.
    RegistroAcceso.objects.filter(pk=registro.pk).update(
        fecha_hora_entrada=entrada, fecha_hora_salida=salida,
        guardia_salida=guardia if salida else None,
    )


def _registrar_vehiculo(indice, recinto, guardia, entrada, salida):
    registro = RegistroVehiculo.objects.create(
        persona=f"Conductor DEMO {indice + 1:02d}",
        empresa=EMPRESA, patente=PATENTES[indice],
        tipo_vehiculo=["camioneta", "camion", "automovil"][indice % 3],
        recinto=recinto, guardia=guardia, motivo_visita="entrega_material",
        autorizado_por=MARCA, comentario=MARCA, es_interno=indice % 2 == 0,
    )
    RegistroVehiculo.objects.filter(pk=registro.pk).update(
        fecha_hora_entrada=entrada, fecha_hora_salida=salida,
        guardia_salida=guardia if salida else None,
    )


@transaction.atomic
def crear(admin):
    if any(qs.exists() for qs in _reservados()):
        raise CommandError("Ya existen datos o identificadores DEMO reservados. No se ha modificado nada.")
    User = get_user_model()
    # Revalidar la autorización dentro de la transacción.
    admin = User.objects.select_for_update().filter(
        pk=admin.pk, is_active=True, is_staff=True, is_superuser=True,
    ).first()
    if admin is None:
        raise CommandError("El creador debe ser un superusuario activo.")

    recintos = [
        Recinto.objects.create(codigo=codigo, nombre=nombre, direccion=MARCA)
        for codigo, nombre in zip(RECINTOS, NOMBRES_RECINTO)
    ]
    guardias = []
    for i, (usuario, dni) in enumerate(zip(USUARIOS, GUARDIAS)):
        user = User.objects.create_user(
            username=usuario, password=None, first_name=f"Guardia DEMO {i+1:02d}",
            last_name=MARCA, is_staff=False, is_superuser=False,
        )
        guardias.append(Guardia.objects.create(
            user=user, dni=dni, tipo_contrato="indefinido",
            recinto_asignado=recintos[i // 2],
        ))

    personas = [
        PersonaAcceso.objects.create(
            nombre=f"DEMO {NOMBRES[i % 10]} {APELLIDOS[i // 10]}",
            identificacion=identificacion, tipo_persona="empleado" if i < 40 else "visitante",
            es_interno=i < 10, empresa=EMPRESA, telefono="",
        )
        for i, identificacion in enumerate(PERSONAS)
    ]

    zona = timezone.get_default_timezone()
    ahora = timezone.localtime(timezone.now(), zona)
    hoy = ahora.date()

    # 90 accesos de personas + 36 vehículos, repartidos en 3 días pasados.
    for dias_atras in (3, 2, 1):
        fecha = hoy - timedelta(days=dias_atras)
        inicio = timezone.make_aware(datetime.combine(fecha, time(7, 15)), zona)
        for i in range(30):
            indice = 10 + (i + (dias_atras - 1) * 10) % 40
            r = indice % 3
            entrada = inicio + timedelta(minutes=9 * i)
            salida = entrada + timedelta(hours=3 + i % 5)
            _registrar_persona(personas[indice], recintos[r], guardias[2*r], entrada, salida)
        for i in range(12):
            indice = (i + dias_atras) % 15
            r = indice % 3
            entrada = inicio + timedelta(minutes=23 * i)
            salida = entrada + timedelta(minutes=45 + (i % 4)*30)
            _registrar_vehiculo(indice, recintos[r], guardias[2*r+1], entrada, salida)

    # 24 entradas del día. Se distribuyen entre las 07:00 (o medianoche
    # si aún no son las 07:00) y ahora; no se inventan entradas futuras.
    inicio = timezone.make_aware(datetime.combine(hoy, time(7)), zona)
    if inicio >= ahora:
        inicio = timezone.make_aware(datetime.combine(hoy, time.min), zona)
    transcurrido = max(timedelta(), ahora - inicio)
    for i in range(15):
        # Incluye cinco visitantes en los movimientos actuales.
        indice = 10 + i if i < 10 else i + 30
        r = i % 3
        entrada = inicio + transcurrido * ((i + 1) / 20)
        salida = entrada + (ahora - entrada) / 2 if i < 6 else None
        _registrar_persona(personas[indice], recintos[r], guardias[2*r], min(entrada, ahora), salida)
    for i in range(9):
        r = i % 3
        entrada = inicio + transcurrido * ((i + 1) / 13)
        salida = entrada + (ahora - entrada) / 2 if i < 5 else None
        _registrar_vehiculo(i, recintos[r], guardias[2*r+1], min(entrada, ahora), salida)

    # 12 vigentes, 8 programadas, 6 expiradas, 4 revocadas.
    # No se emiten tokens QR ni se crean intentos/llamadas WhatsApp.
    for i in range(30):
        revocada = None
        if i < 12:
            desde, hasta = ahora - timedelta(hours=1), ahora + timedelta(hours=4)
        elif i < 20:
            desde, hasta = ahora + timedelta(days=1), ahora + timedelta(days=1, hours=8)
        elif i < 26:
            desde, hasta = ahora - timedelta(days=2), ahora - timedelta(days=1)
        else:
            desde, hasta = ahora - timedelta(hours=2), ahora + timedelta(hours=3)
            revocada = ahora - timedelta(minutes=30)
        AutorizacionAcceso.objects.create(
            persona=personas[i], recinto=recintos[i % 3], creada_por=admin,
            vigencia_desde=desde, vigencia_hasta=hasta, motivo=MARCA,
            revocada_at=revocada, revocada_por=admin if revocada else None,
        )


def _bloquear(qs, cantidad, nombre):
    ids = list(qs.select_for_update().order_by("pk").values_list("pk", flat=True))
    if len(ids) != cantidad:
        raise CommandError(f"El conjunto DEMO de {nombre} no coincide con el generado. No se elimina nada.")
    return qs.model._default_manager.filter(pk__in=ids)


def _borrar_sin_dependencias(qs):
    # Previene CASCADE y SET_NULL sobre objetos que no son del lote.
    # En PostgreSQL las filas del lote permanecen bloqueadas hasta commit.
    for relacion in qs.model._meta.related_objects:
        if not (relacion.one_to_many or relacion.one_to_one):
            continue
        if relacion.related_model._base_manager.filter(
            **{f"{relacion.field.name}__in": qs.values("pk")}
        ).exists():
            raise CommandError(
                f"Hay registros vinculados en {relacion.related_model._meta.label}. "
                "Limpieza cancelada; no se elimina nada."
            )
    qs.delete()


@transaction.atomic
def limpiar():
    User = get_user_model()
    recintos = _bloquear(Recinto.objects.filter(codigo__in=RECINTOS, direccion=MARCA), 3, "recintos")
    if recintos.filter(supervisores__isnull=False).exists():
        raise CommandError("Hay supervisores asignados a recintos DEMO. Retira esas asignaciones antes de limpiar.")
    personas = _bloquear(PersonaAcceso.objects.filter(
        identificacion_normalizada__in=PERSONAS, empresa=EMPRESA, telefono="",
    ), 50, "personas")
    usuarios = _bloquear(User.objects.filter(
        username__in=USUARIOS, last_name=MARCA, is_staff=False, is_superuser=False,
    ), 6, "usuarios")
    guardias = _bloquear(Guardia.objects.filter(dni__in=GUARDIAS, user__in=usuarios,
                                                recinto_asignado__in=recintos), 6, "guardias")
    if usuarios.filter(groups__isnull=False).exists() or usuarios.filter(user_permissions__isnull=False).exists():
        raise CommandError("Un usuario DEMO tiene permisos asignados. Limpieza cancelada.")
    accesos = _bloquear(RegistroAcceso.objects.filter(
        comentario=MARCA, persona__in=personas, recinto__in=recintos, guardia__in=guardias,
    ), 105, "accesos de personas")
    vehiculos = _bloquear(RegistroVehiculo.objects.filter(
        comentario=MARCA, patente__in=PATENTES, recinto__in=recintos, guardia__in=guardias,
    ), 45, "accesos de vehículos")
    autorizaciones = _bloquear(AutorizacionAcceso.objects.filter(
        motivo=MARCA, persona__in=personas, recinto__in=recintos,
    ), 30, "autorizaciones")
    # El orden evita eliminar padres antes de hijos. Si existen registros
    # manuales/QR nuevos, PROTECT o la revisión de relaciones impiden borrar
    # esos registros; el atomic revierte incluso las eliminaciones previas.
    for qs in (accesos, vehiculos, autorizaciones, guardias, personas, recintos, usuarios):
        _borrar_sin_dependencias(qs)


class Command(BaseCommand):
    help = "Crea o elimina un conjunto fijo de datos ficticios en PostgreSQL de desarrollo."

    def add_arguments(self, parser):
        opciones = parser.add_mutually_exclusive_group(required=True)
        opciones.add_argument("--crear", action="store_true")
        opciones.add_argument("--limpiar", action="store_true")
        parser.add_argument("--admin", default="admin", help="Usuario administrador existente (sólo para crear).")
        parser.add_argument("--confirmar", action="store_true", help="Obligatorio para limpiar.")

    def handle(self, *args, **options):
        nombre = validar_entorno()
        self.stdout.write(f"Base de datos: {nombre}")
        if options["crear"]:
            admin = get_user_model().objects.filter(
                username=options["admin"], is_active=True, is_staff=True, is_superuser=True,
            ).first()
            if admin is None:
                raise CommandError("No existe ese superusuario activo. Indica --admin USUARIO.")
            crear(admin)
            self.stdout.write(self.style.SUCCESS(
                "DEMO creado: 3 recintos, 6 guardias, 50 personas, 15 patentes, 150 movimientos y 30 autorizaciones."
            ))
            self.stdout.write("Usuarios de guardia sin contraseña utilizable: " + ", ".join(USUARIOS))
            self.stdout.write("No se emitieron QR ni se enviaron mensajes.")
        else:
            if not options["confirmar"]:
                raise CommandError("Para confirmar la limpieza utiliza --limpiar --confirmar.")
            limpiar()
            self.stdout.write(self.style.SUCCESS("Datos DEMO eliminados."))


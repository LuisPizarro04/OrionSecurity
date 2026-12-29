from django.db import models
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from datetime import time
from django.db.models import Q, F, Value
from django.db.models.functions import Replace, Upper

class Recinto(models.Model):
    nombre = models.CharField(
        max_length=150,
        verbose_name="Nombre"
    )
    codigo = models.CharField(
        max_length=30,
        unique=True,
        verbose_name="Código"
    )
    direccion = models.CharField(
        max_length=250,
        blank=True,
        verbose_name="Dirección"
    )
    activo = models.BooleanField(
        default=True,
        verbose_name="Activo"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha de creación"
    )
    hora_apertura = models.TimeField(
        default=time(7, 0),
        verbose_name="Inicio jornada habitual"
    )

    hora_cierre = models.TimeField(
        default=time(19, 0),
        verbose_name="Fin jornada habitual"
    )

    def clean(self):
        super().clean()

        if self.hora_apertura >= self.hora_cierre:
            raise ValidationError({
                "hora_cierre": (
                    "La hora de cierre debe ser posterior "
                    "a la hora de apertura."
                )
            })

    def __str__(self):
        return self.nombre

    class Meta:
        verbose_name = "Recinto"
        verbose_name_plural = "Recintos"
        ordering = ["nombre"]


from .services.identificaciones import normalizar_identificacion


class PersonaAccesoQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {"identificacion", "identificacion_normalizada"} & kwargs.keys():
            raise ValueError("Modifica la identificación mediante save().")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, **kwargs):
        if {"identificacion", "identificacion_normalizada"} & set(fields):
            raise ValueError("Modifica la identificación mediante save().")
        return super().bulk_update(objs, fields, **kwargs)

    def bulk_create(self, objs, **kwargs):
        if kwargs.get("ignore_conflicts") or kwargs.get("update_conflicts"):
            raise ValueError("No se permiten operaciones masivas con conflictos.")
        objs = list(objs)
        for obj in objs:
            obj.identificacion_normalizada = normalizar_identificacion(obj.identificacion)
        return super().bulk_create(objs, **kwargs)


class PersonaAcceso(models.Model):
    objects = PersonaAccesoQuerySet.as_manager()
    TIPO_PERSONA_CHOICES = [
        ('empleado', 'Empleado'),
        ('proveedor', 'Proveedor'),
        ('visitante', 'Visitante'),
    ]

    nombre = models.CharField(max_length=100, verbose_name="Nombre")
    identificacion = models.CharField(max_length=50, unique=True, verbose_name="Número de identificación")
    identificacion_normalizada = models.CharField(max_length=50, unique=True, editable=False)
    tipo_persona = models.CharField(max_length=10, choices=TIPO_PERSONA_CHOICES, verbose_name="Tipo de persona")
    empresa = models.CharField(max_length=100, blank=True, null=True, verbose_name="Empresa (si aplica)")
    telefono = models.CharField(
        max_length=20,
        blank=True,
        verbose_name="Teléfono WhatsApp"
    )

    activo = models.BooleanField(
        default=True,
        verbose_name="Activo"
    )

    es_interno = models.BooleanField(
        default=False,
        verbose_name="Personal interno",
        help_text="Indica si pertenece a nuestra organización."
    )

    def clean(self):
        super().clean()
        try:
            self.identificacion_normalizada = normalizar_identificacion(self.identificacion)
        except ValidationError as exc:
            raise ValidationError({"identificacion": exc.messages}) from exc
        if type(self).objects.filter(
            identificacion_normalizada=self.identificacion_normalizada
        ).exclude(pk=self.pk).exists():
            raise ValidationError({"identificacion": "Ya existe una persona con esta identificación."})

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is None or "identificacion" in update_fields:
            self.identificacion_normalizada = normalizar_identificacion(self.identificacion)
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"identificacion_normalizada"}
        elif "identificacion_normalizada" in update_fields:
            raise ValueError("No se permite modificar solo la identificación normalizada.")
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombre} - {self.tipo_persona}"

    class Meta:
        verbose_name = "Persona Autorizada"
        verbose_name_plural = "Personas Autorizadas"
        ordering = ['nombre']


class AutorizacionAcceso(models.Model):

    class EstadoEnvio(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PROCESANDO = "procesando", "Procesando"
        ENVIADO = "enviado", "Aceptado por Meta"
        INCIERTO = "incierto", "Resultado incierto"
        ERROR = "error", "Error de envío"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    persona = models.ForeignKey(
        PersonaAcceso,
        on_delete=models.PROTECT,
        related_name="autorizaciones",
        verbose_name="Persona"
    )

    recinto = models.ForeignKey(
        Recinto,
        on_delete=models.PROTECT,
        related_name="autorizaciones",
        verbose_name="Recinto"
    )

    vigencia_desde = models.DateTimeField(
        verbose_name="Válida desde"
    )

    vigencia_hasta = models.DateTimeField(
        verbose_name="Válida hasta"
    )

    motivo = models.CharField(
        max_length=250,
        verbose_name="Motivo de autorización"
    )

    token_hash = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="autorizaciones_creadas",
        verbose_name="Creada por"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha de creación"
    )

    consumida_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Fecha de utilización"
    )

    revocada_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Fecha de revocación"
    )

    revocada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="autorizaciones_revocadas",
        verbose_name="Revocada por"
    )

    estado_envio = models.CharField(
        max_length=15,
        choices=EstadoEnvio.choices,
        default=EstadoEnvio.PENDIENTE,
        editable=False,
        verbose_name="Estado del envío"
    )

    whatsapp_message_id = models.CharField(
        max_length=255,
        blank=True,
        editable=False
    )

    enviada_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Fecha de envío"
    )

    @property
    def estado(self):
        ahora = timezone.now()

        if self.consumida_at:
            return "utilizada"

        if self.revocada_at:
            return "revocada"

        if ahora >= self.vigencia_hasta:
            return "expirada"

        if ahora < self.vigencia_desde:
            return "programada"

        return "vigente"

    def clean(self):
        super().clean()

        if self.vigencia_desde and self.vigencia_hasta:
            if self.vigencia_hasta <= self.vigencia_desde:
                raise ValidationError({
                    "vigencia_hasta":
                        "Debe ser posterior al inicio de vigencia."
                })

    def __str__(self):
        return f"{self.persona.nombre} - {self.recinto.nombre}"

    class Meta:
        verbose_name = "Autorización de acceso"
        verbose_name_plural = "Autorizaciones de acceso"

        ordering = ["-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    vigencia_hasta__gt=models.F("vigencia_desde")
                ),
                name="autorizacion_vigencia_valida"
            )
        ]

        indexes = [
            models.Index(
                fields=["recinto", "vigencia_desde"]
            ),
            models.Index(
                fields=["persona", "vigencia_desde"]
            )
        ]

class RegistroAcceso(models.Model):
    METODO_VERIFICACION_CHOICES = [
        ('qr', 'Código QR'),
        ('pin', 'PIN'),
        ('credencial', 'Credencial'),
        ('manual', 'Registro manual'),
    ]
    MOTIVO_VISITA = [
        ('entrevista', 'Entrevista'),
        ('contratacion', 'Contratación'),
        ('entrega_material', 'Entrega material'),
        ('visita_general', 'Visita general'),
        ('trabajo_autorizado', 'Trabajo autorizado'),
    ]

    persona = models.ForeignKey(PersonaAcceso, on_delete=models.CASCADE, verbose_name="Persona")
    motivo_visita = models.CharField(
        max_length=30,
        choices=MOTIVO_VISITA,
        verbose_name="Motivo Visita"
    )
    comentario = models.TextField(verbose_name="Comentario")
    fecha_hora_entrada = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y hora de entrada")
    fecha_hora_salida = models.DateTimeField(blank=True, null=True, verbose_name="Fecha y hora de salida")
    metodo_verificacion = models.CharField(max_length=15, choices=METODO_VERIFICACION_CHOICES,
                                           verbose_name="Método de verificación")
    autorizado_por = models.CharField(max_length=100, blank=True, null=True, verbose_name="Autorizado por")
    autorizacion = models.OneToOneField(
        AutorizacionAcceso,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registro_acceso",
        verbose_name="Autorización"
    )

    guardia = models.ForeignKey(
        "guardias.Guardia",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registros_acceso",
        verbose_name="Guardia"
    )

    recinto = models.ForeignKey(
        Recinto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registros_acceso",
        verbose_name="Recinto"
    )
    guardia_salida = models.ForeignKey(
        "guardias.Guardia",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="salidas_personas",
        verbose_name="Guardia que registra salida"
    )

    def __str__(self):
        return f"{self.persona} - Entrada: {self.fecha_hora_entrada}"

    class Meta:
        verbose_name = "Registro de Acceso"
        verbose_name_plural = "Registros de Acceso"
        ordering = ["-fecha_hora_entrada"]

        constraints = [
            models.UniqueConstraint(
                fields=["persona", "recinto"],
                condition=Q(
                    fecha_hora_salida__isnull=True,
                    recinto__isnull=False,
                ),
                name="persona_ingreso_activo_unico",
            ),
            models.CheckConstraint(
                condition=(
                        Q(fecha_hora_salida__isnull=True)
                        | Q(
                    fecha_hora_salida__gte=F(
                        "fecha_hora_entrada"
                    )
                )
                ),
                name="persona_salida_fecha_valida",
            ),
        ]

        indexes = [
            models.Index(
                fields=["recinto", "fecha_hora_entrada"],
                name="persona_recinto_entrada_idx",
            ),
            models.Index(
                fields=["recinto", "fecha_hora_salida"],
                name="persona_recinto_salida_idx",
            ),
        ]


class RegistroVehiculo(models.Model):
    MOTIVO_VISITA = [
        ('entrevista', 'Entrevista'),
        ('contratacion', 'Contratación'),
        ('entrega_material', 'Entrega material'),
        ('visita_general', 'Visita general'),
        ('trabajo_autorizado', 'Trabajo autorizado'),
    ]

    TIPO_VEHICULO_CHOICES = [
        ('automovil', 'Automóvil'),
        ('camioneta', 'Camioneta'),
        ('camion', 'Camión'),
        ('moto', 'Motocicleta'),
        ('maquinaria', 'Maquinaria Pesada'),
        ('otro', 'Otro'),
    ]
    persona = models.CharField(max_length=200, verbose_name="Conductor")
    empresa = models.CharField(max_length=200,blank=True, null=True, verbose_name="Empresa")
    motivo_visita = models.CharField(
        max_length=30,
        choices=MOTIVO_VISITA,
        verbose_name="Motivo Visita"
    )
    patente = models.CharField(max_length=10, verbose_name="Patente del vehículo")
    tipo_vehiculo = models.CharField(max_length=50, choices=TIPO_VEHICULO_CHOICES, verbose_name="Tipo de vehículo")
    fecha_hora_entrada = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y hora de entrada")
    fecha_hora_salida = models.DateTimeField(blank=True, null=True, verbose_name="Fecha y hora de salida")
    autorizado_por = models.CharField(max_length=100, blank=True, null=True, verbose_name="Autorizado por")
    comentario = models.TextField(verbose_name="Comentario")
    es_interno = models.BooleanField(
        default=False,
        verbose_name="Vehículo de la organización"
    )

    recinto = models.ForeignKey(
        Recinto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registros_vehiculos",
        verbose_name="Recinto"
    )

    guardia = models.ForeignKey(
        "guardias.Guardia",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ingresos_vehiculos",
        verbose_name="Guardia que registra ingreso"
    )

    guardia_salida = models.ForeignKey(
        "guardias.Guardia",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="salidas_vehiculos",
        verbose_name="Guardia que registra salida"
    )

    def __str__(self):
        return f"{self.patente} - Entrada: {self.fecha_hora_entrada}"

    class Meta:
        verbose_name = "Registro de Vehículo"
        verbose_name_plural = "Registros de Vehículos"
        ordering = ["-fecha_hora_entrada"]

        constraints = [
            models.UniqueConstraint(
                Replace(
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
                ),
                F("recinto"),
                condition=Q(
                    fecha_hora_salida__isnull=True,
                    recinto__isnull=False,
                ),
                name="vehiculo_ingreso_activo_unico",
            ),
            models.CheckConstraint(
                condition=(
                        Q(fecha_hora_salida__isnull=True)
                        | Q(
                    fecha_hora_salida__gte=F(
                        "fecha_hora_entrada"
                    )
                )
                ),
                name="vehiculo_salida_fecha_valida",
            ),
        ]

        indexes = [
            models.Index(
                fields=["recinto", "fecha_hora_entrada"],
                name="vehiculo_recinto_entrada_idx",
            ),
            models.Index(
                fields=["recinto", "fecha_hora_salida"],
                name="vehiculo_recinto_salida_idx",
            ),
        ]


class EventoAccesoQR(models.Model):

    class Accion(models.TextChoices):
        VALIDACION = "validacion", "Validación QR"
        CONFIRMACION = "confirmacion", "Confirmación de ingreso"
        EMISION = "emision", "Emisión QR"
        REENVIO = "reenvio", "Reenvío QR"
        REVOCACION = "revocacion", "Revocación"

    class Resultado(models.TextChoices):
        VALIDO = "valido", "QR válido"
        INGRESO_REGISTRADO = "ingreso_registrado", "Ingreso registrado"
        INGRESO_DUPLICADO = "ingreso_duplicado", "Ingreso activo duplicado"
        INVALIDO = "invalido", "QR inválido"
        NO_ENCONTRADO = "no_encontrado", "QR no encontrado"
        EXPIRADO = "expirado", "QR expirado"
        NO_VIGENTE = "no_vigente", "QR aún no vigente"
        REVOCADO = "revocado", "QR revocado"
        UTILIZADO = "utilizado", "QR utilizado"
        RECINTO_INCORRECTO = "recinto_incorrecto", "Recinto incorrecto"
        NO_AUTORIZADO = "no_autorizado", "Usuario no autorizado"
        INACTIVO = "inactivo", "Persona o recinto inactivo"
        IDENTIDAD_NO_CONFIRMADA = (
            "identidad_no_confirmada",
            "Identidad no confirmada"
        )
        EXITOSO = "exitoso", "Operación exitosa"
        ERROR = "error", "Error de operación"

    autorizacion = models.ForeignKey(
        AutorizacionAcceso,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eventos",
        verbose_name="Autorización"
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="eventos_acceso_qr",
        verbose_name="Usuario responsable"
    )

    guardia = models.ForeignKey(
        "guardias.Guardia",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eventos_qr",
        verbose_name="Guardia"
    )

    recinto = models.ForeignKey(
        Recinto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="eventos_qr",
        verbose_name="Recinto"
    )

    accion = models.CharField(
        max_length=20,
        choices=Accion.choices,
        verbose_name="Acción"
    )

    resultado = models.CharField(
        max_length=30,
        choices=Resultado.choices,
        verbose_name="Resultado"
    )

    detalle = models.CharField(
        max_length=500,
        blank=True,
        verbose_name="Detalle"
    )

    fecha_hora = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha y hora"
    )

    def __str__(self):
        return (
            f"{self.get_accion_display()} - "
            f"{self.get_resultado_display()}"
        )

    class Meta:
        verbose_name = "Evento de acceso QR"
        verbose_name_plural = "Eventos de acceso QR"

        ordering = ["-fecha_hora"]

        indexes = [
            models.Index(fields=["recinto", "fecha_hora"]),
            models.Index(fields=["resultado", "fecha_hora"]),
        ]


class IntentoEnvioWhatsApp(models.Model):
    class Estado(models.TextChoices):
        PROCESANDO = "procesando", "Procesando"
        SIMULADO = "simulado", "Simulado"
        ACEPTADO = "aceptado", "Aceptado por Meta"
        RECHAZADO = "rechazado", "Rechazado"
        INCIERTO = "incierto", "Resultado incierto"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    autorizacion = models.ForeignKey(AutorizacionAcceso, on_delete=models.PROTECT,
                                     related_name="intentos_whatsapp")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name="intentos_whatsapp_orion")
    simulacion = models.BooleanField(default=True)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PROCESANDO)
    telefono_final = models.CharField(max_length=4, blank=True)
    codigo = models.CharField(max_length=50, blank=True)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    meta_codigo = models.IntegerField(null=True, blank=True)
    meta_subcodigo = models.IntegerField(null=True, blank=True)
    whatsapp_message_id = models.CharField(max_length=255, blank=True)
    creado_at = models.DateTimeField(auto_now_add=True)
    finalizado_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Intento de envío WhatsApp"
        verbose_name_plural = "Intentos de envío WhatsApp"
        ordering = ["-creado_at"]
        constraints = [
            models.UniqueConstraint(fields=["autorizacion"],
                condition=Q(simulacion=False, estado="procesando"),
                name="qr_envio_real_procesando_uniq")
        ]

    def __str__(self):
        return f"{self.id} · {self.get_estado_display()}"



class SupervisorRecinto(models.Model):
    """Asignación explícita sobre el usuario real de autenticación de Django."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                   related_name="supervision_recintos")
    recintos = models.ManyToManyField(Recinto, related_name="supervisores", blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Supervisor de recintos"
        verbose_name_plural = "Supervisores de recintos"
        ordering = ("usuario__username",)

    def clean(self):
        super().clean()
        if self.usuario_id and (not self.usuario.is_staff or self.usuario.is_superuser):
            raise ValidationError({"usuario": "Selecciona un usuario staff que no sea superusuario."})

    def __str__(self):
        return self.usuario.get_username()

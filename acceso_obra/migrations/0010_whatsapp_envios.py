import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("acceso_obra", "0009_persona_identificacion_normalizada"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AlterField(
            model_name="autorizacionacceso",
            name="estado_envio",
            field=models.CharField(
                choices=[("pendiente", "Pendiente"), ("procesando", "Procesando"),
                         ("enviado", "Aceptado por Meta"), ("incierto", "Resultado incierto"),
                         ("error", "Error de envío")],
                default="pendiente", editable=False, max_length=15, verbose_name="Estado del envío"),
        ),
        migrations.CreateModel(
            name="IntentoEnvioWhatsApp",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("simulacion", models.BooleanField(default=True)),
                ("estado", models.CharField(choices=[("procesando","Procesando"),("simulado","Simulado"),
                    ("aceptado","Aceptado por Meta"),("rechazado","Rechazado"),("incierto","Resultado incierto")],
                    default="procesando", max_length=15)),
                ("telefono_final", models.CharField(blank=True, max_length=4)),
                ("codigo", models.CharField(blank=True, max_length=50)),
                ("http_status", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("meta_codigo", models.IntegerField(blank=True, null=True)),
                ("meta_subcodigo", models.IntegerField(blank=True, null=True)),
                ("whatsapp_message_id", models.CharField(blank=True, max_length=255)),
                ("creado_at", models.DateTimeField(auto_now_add=True)),
                ("finalizado_at", models.DateTimeField(blank=True, null=True)),
                ("autorizacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name="intentos_whatsapp", to="acceso_obra.autorizacionacceso")),
                ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name="intentos_whatsapp_orion", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Intento de envío WhatsApp",
                "verbose_name_plural": "Intentos de envío WhatsApp",
                "ordering": ["-creado_at"],
                "constraints": [models.UniqueConstraint(fields=("autorizacion",),
                    condition=models.Q(simulacion=False, estado="procesando"), name="qr_envio_real_procesando_uniq")],
            },
        ),
    ]

import re
from django.db import migrations, models
from django.core.exceptions import ValidationError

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


def poblar(apps, schema_editor):
    Persona = apps.get_model("acceso_obra", "PersonaAcceso")
    qs = Persona.objects.using(schema_editor.connection.alias)
    vistos = set()
    for persona in qs.all().iterator():
        valor = normalizar_identificacion(persona.identificacion)
        if valor in vistos:
            raise RuntimeError("Identificaciones equivalentes duplicadas; revisar antes de migrar.")
        vistos.add(valor)
        qs.filter(pk=persona.pk).update(identificacion_normalizada=valor)


class Migration(migrations.Migration):
    dependencies = [("acceso_obra", "0008_alter_eventoaccesoqr_resultado")]
    operations = [
        migrations.AddField(model_name="personaacceso", name="identificacion_normalizada",
                            field=models.CharField(max_length=50, null=True, editable=False)),
        migrations.RunPython(poblar, migrations.RunPython.noop),
        migrations.AlterField(model_name="personaacceso", name="identificacion_normalizada",
                              field=models.CharField(max_length=50, unique=True, editable=False)),
    ]

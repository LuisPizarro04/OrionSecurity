import re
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

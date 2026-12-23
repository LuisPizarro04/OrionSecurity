
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays

from django.utils import timezone


ZONA_HORARIA = ZoneInfo("America/Santiago")


@lru_cache(maxsize=10)
def obtener_festivos(anio):

    return holidays.country_holidays(
        "CL",
        years=[anio],
        expand=False,
    )


def evaluar_jornada(recinto, momento=None):

    momento = momento or timezone.now()

    momento_local = timezone.localtime(
        momento,
        ZONA_HORARIA,
    )

    fecha = momento_local.date()
    hora = momento_local.time()

    festivos = obtener_festivos(fecha.year)

    if fecha in festivos:

        return {
            "es_habitual": False,
            "codigo": "festivo",
            "detalle": festivos.get(fecha),
        }

    if fecha.weekday() >= 5:

        return {
            "es_habitual": False,
            "codigo": "fin_de_semana",
            "detalle": "Día no laboral",
        }

    if not (
        recinto.hora_apertura
        <= hora
        < recinto.hora_cierre
    ):

        return {
            "es_habitual": False,
            "codigo": "fuera_de_horario",
            "detalle": "Fuera de la jornada habitual",
        }

    return {
        "es_habitual": True,
        "codigo": "jornada_habitual",
        "detalle": "Dentro de la jornada habitual",
    }

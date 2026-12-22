
from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Guardia


@admin.register(Guardia)
class GuardiaAdmin(ModelAdmin):
    list_display = (
        "user",
        "dni",
        "recinto_asignado",
        "tipo_contrato",
        "fecha_contratacion",
        "fecha_examen_medico",
    )

    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "dni",
    )

    list_filter = (
        "recinto_asignado",
        "tipo_contrato",
        "fecha_contratacion",
        "fecha_examen_medico",
    )

    autocomplete_fields = ("recinto_asignado",)

    list_select_related = (
        "user",
        "recinto_asignado",
    )

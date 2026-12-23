from django.test import TestCase
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.forms import modelform_factory
from acceso_obra.models import PersonaAcceso
from acceso_obra.serializers import PersonaAccesoSerializer
from acceso_obra.services.movimientos import obtener_persona, normalizar_identificacion


class IdentificacionesTests(TestCase):
    def persona(self, identificacion):
        return PersonaAcceso(nombre="Prueba", identificacion=identificacion, tipo_persona="visitante")

    def test_rut(self):
        self.assertEqual(normalizar_identificacion(" 12.345.678-k "), "12345678K")

    def test_pasaporte(self):
        self.assertEqual(normalizar_identificacion(" ab-123 "), "AB-123")

    def test_vacia(self):
        with self.assertRaises(ValidationError):
            normalizar_identificacion(" ")

    def test_unicidad_db(self):
        self.persona("12.345.678-5").save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.persona("123456785").save()

    def test_busqueda(self):
        p = self.persona("12.345.678-5")
        p.es_interno = True
        p.save()
        self.assertEqual(obtener_persona("12345678-5"), p)
        self.assertTrue(obtener_persona("123456785").es_interno)

    def test_serializer(self):
        self.persona("12.345.678-5").save()
        s = PersonaAccesoSerializer(data={"nombre":"Otro", "identificacion":"123456785", "tipo_persona":"visitante"})
        self.assertFalse(s.is_valid())
        self.assertIn("identificacion", s.errors)

    def test_formulario(self):
        self.persona("12.345.678-5").save()
        Form = modelform_factory(PersonaAcceso, fields=["nombre", "identificacion", "tipo_persona"])
        f = Form(data={"nombre":"Otro", "identificacion":"123456785", "tipo_persona":"visitante"})
        self.assertFalse(f.is_valid())
        self.assertIn("identificacion", f.errors)

    def test_save_parcial(self):
        p = self.persona("AB123")
        p.save()
        p.identificacion = "cd456"
        p.save(update_fields=["identificacion"])
        p.refresh_from_db()
        self.assertEqual(p.identificacion_normalizada, "CD456")

    def test_update_bloqueado(self):
        with self.assertRaises(ValueError):
            PersonaAcceso.objects.update(identificacion="AB123")

    def test_bulk_create(self):
        PersonaAcceso.objects.bulk_create([self.persona("ab123")])
        self.assertEqual(PersonaAcceso.objects.get().identificacion_normalizada, "AB123")

    def test_bulk_update_bloqueado(self):
        p = self.persona("AB123")
        p.save()
        with self.assertRaises(ValueError):
            PersonaAcceso.objects.bulk_update([p], ["identificacion"])

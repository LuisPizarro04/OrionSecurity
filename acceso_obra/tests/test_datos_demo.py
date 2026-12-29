from datetime import datetime
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from acceso_obra.dashboard import construir_dashboard
from acceso_obra.management.commands import datos_demo as demo
from acceso_obra.models import (
    AutorizacionAcceso, EventoAccesoQR, IntentoEnvioWhatsApp,
    PersonaAcceso, Recinto, RegistroAcceso, RegistroVehiculo,
)
from guardias.models import Guardia


class DatosDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(
            username="admin_demo_test", password="test-password",
        )
        cls.recinto_real = Recinto.objects.create(codigo="REAL-01", nombre="Real")
        cls.persona_real = PersonaAcceso.objects.create(
            nombre="Persona ajena al lote", identificacion="REAL-TEST-1", tipo_persona="visitante",
        )
        cls.registro_real = RegistroAcceso.objects.create(
            persona=cls.persona_real, recinto=cls.recinto_real, motivo_visita="visita_general",
            comentario="Registro ajeno al lote", metodo_verificacion="manual",
        )
        cls.ahora = timezone.make_aware(datetime(2026, 12, 29, 17), timezone.get_default_timezone())
        RegistroAcceso.objects.filter(pk=cls.registro_real.pk).update(
            fecha_hora_entrada=cls.ahora.replace(hour=19),
        )
        with patch.object(demo, "validar_entorno", return_value="test_orionsecurity_dev"), \
             patch("acceso_obra.management.commands.datos_demo.timezone.now", return_value=cls.ahora):
            call_command("datos_demo", "--crear", "--admin", cls.admin.username, stdout=StringIO())

    def test_cantidades_y_datos_ficticios(self):
        self.assertEqual(Recinto.objects.filter(codigo__in=demo.RECINTOS).count(), 3)
        self.assertEqual(Guardia.objects.filter(dni__in=demo.GUARDIAS).count(), 6)
        self.assertEqual(PersonaAcceso.objects.filter(empresa=demo.EMPRESA).count(), 50)
        self.assertEqual(PersonaAcceso.objects.filter(empresa=demo.EMPRESA, tipo_persona="empleado").count(), 40)
        self.assertEqual(PersonaAcceso.objects.filter(empresa=demo.EMPRESA, tipo_persona="visitante").count(), 10)
        self.assertEqual(RegistroAcceso.objects.filter(comentario=demo.MARCA).count(), 105)
        vehiculos = RegistroVehiculo.objects.filter(comentario=demo.MARCA)
        self.assertEqual(vehiculos.count(), 45)
        self.assertEqual(vehiculos.order_by().values("patente").distinct().count(), 15)
        self.assertEqual(AutorizacionAcceso.objects.filter(motivo=demo.MARCA).count(), 30)

    def test_dashboard_tiene_ocupacion_y_movimientos(self):
        # El recinto ajeno al lote es posterior a la fecha fijada, por lo
        # que no se incluye en este resumen de datos DEMO.
        d = construir_dashboard(self.ahora.date(), None, self.ahora)
        self.assertEqual(d["personas_dentro"], 9)
        self.assertEqual(d["vehiculos_dentro"], 4)
        self.assertEqual(d["ingresos"], 24)
        self.assertEqual(d["salidas"], 11)
        self.assertEqual(d["autorizaciones_vigentes"], 12)
        self.assertTrue(d["recientes"])
        for modelo in (RegistroAcceso, RegistroVehiculo):
            self.assertFalse(modelo.objects.filter(
                comentario=demo.MARCA, fecha_hora_entrada__gt=self.ahora,
            ).exists())

    def test_no_tokens_ni_envios_ni_credenciales_habilitadas(self):
        usuarios = get_user_model().objects.filter(username__in=demo.USUARIOS)
        self.assertEqual(usuarios.count(), 6)
        self.assertTrue(all(not u.has_usable_password() and not u.is_staff and not u.is_superuser for u in usuarios))
        self.assertFalse(PersonaAcceso.objects.filter(empresa=demo.EMPRESA).exclude(telefono="").exists())
        self.assertFalse(AutorizacionAcceso.objects.filter(motivo=demo.MARCA, token_hash__isnull=False).exists())
        self.assertFalse(EventoAccesoQR.objects.exists())
        self.assertFalse(IntentoEnvioWhatsApp.objects.exists())

    def test_reejecucion_no_duplica(self):
        with self.assertRaises(CommandError):
            demo.crear(self.admin)
        self.assertEqual(RegistroAcceso.objects.filter(comentario=demo.MARCA).count(), 105)

    def test_limpieza_conserva_ajenos(self):
        with patch.object(demo, "validar_entorno", return_value="test_orionsecurity_dev"):
            call_command("datos_demo", "--limpiar", "--confirmar", stdout=StringIO())
        self.assertFalse(Recinto.objects.filter(codigo__in=demo.RECINTOS).exists())
        self.assertFalse(PersonaAcceso.objects.filter(empresa=demo.EMPRESA).exists())
        self.assertFalse(get_user_model().objects.filter(username__in=demo.USUARIOS).exists())
        self.assertFalse(AutorizacionAcceso.objects.filter(motivo=demo.MARCA).exists())
        self.assertTrue(RegistroAcceso.objects.filter(pk=self.registro_real.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.admin.pk).exists())

    def test_limpieza_cancela_si_hay_registros_ajenos_vinculados(self):
        objeto = RegistroAcceso.objects.create(
            persona=self.persona_real, recinto=Recinto.objects.get(codigo=demo.RECINTOS[0]),
            motivo_visita="visita_general", comentario="Ajeno", metodo_verificacion="manual",
        )
        with self.assertRaises(CommandError):
            demo.limpiar()
        self.assertTrue(RegistroAcceso.objects.filter(pk=objeto.pk).exists())
        self.assertEqual(RegistroAcceso.objects.filter(comentario=demo.MARCA).count(), 105)
        self.assertEqual(AutorizacionAcceso.objects.filter(motivo=demo.MARCA).count(), 30)
        self.assertEqual(Guardia.objects.filter(dni__in=demo.GUARDIAS).count(), 6)

    def test_limpieza_exige_confirmacion(self):
        with patch.object(demo, "validar_entorno", return_value="test_orionsecurity_dev"):
            with self.assertRaises(CommandError):
                call_command("datos_demo", "--limpiar", stdout=StringIO())

    @override_settings(PRODUCTION=True, DEBUG=True)
    def test_bloqueo_produccion(self):
        with self.assertRaises(CommandError):
            call_command("datos_demo", "--crear", stdout=StringIO())

    @override_settings(PRODUCTION=False, DEBUG=False)
    def test_bloqueo_sin_debug(self):
        with self.assertRaises(CommandError):
            call_command("datos_demo", "--limpiar", "--confirmar", stdout=StringIO())

    @override_settings(PRODUCTION=False, DEBUG=True)
    def test_bloqueo_base_distinta(self):
        with patch.dict(demo.connection.settings_dict, {"NAME": "orionsecurity_prod"}):
            with self.assertRaises(CommandError):
                demo.validar_entorno()

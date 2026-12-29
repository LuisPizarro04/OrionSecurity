from datetime import date, datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from acceso_obra.dashboard import construir_dashboard
from acceso_obra.models import AutorizacionAcceso, PersonaAcceso, Recinto, RegistroAcceso, RegistroVehiculo


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(username="dashboard_admin", password="test-password")
        cls.staff = User.objects.create_user(username="dashboard_staff", password="test-password", is_staff=True)
        cls.no_staff = User.objects.create_user(username="dashboard_guard", password="test-password")
        cls.a = Recinto.objects.create(nombre="Obra Alfa", codigo="DASH-A")
        cls.b = Recinto.objects.create(nombre="Obra Beta", codigo="DASH-B")
        cls.inactivo = Recinto.objects.create(nombre="Obra cerrada", codigo="DASH-C", activo=False)
        cls.persona = PersonaAcceso.objects.create(
            nombre="Colaborador ficticio", identificacion="TEST-DASH-001", tipo_persona="empleado",
        )

    def setUp(self):
        self.zona = timezone.get_default_timezone()
        self.hoy = date(2026, 12, 29)
        self.ahora = timezone.make_aware(datetime(2026, 12, 29, 17), self.zona)
        self.inicio = timezone.make_aware(datetime(2026, 12, 29, 0), self.zona)

    def persona_registro(self, recinto, entrada, salida=None):
        registro = RegistroAcceso.objects.create(
            recinto=recinto, persona=self.persona, motivo_visita="visita_general",
            metodo_verificacion="manual", comentario="Prueba",
        )
        RegistroAcceso.objects.filter(pk=registro.pk).update(
            fecha_hora_entrada=entrada, fecha_hora_salida=salida,
        )
        return registro

    def vehiculo_registro(self, recinto, entrada, salida=None, patente="TEST123"):
        registro = RegistroVehiculo.objects.create(
            recinto=recinto, persona="Conductor ficticio", patente=patente,
            tipo_vehiculo="automovil", motivo_visita="visita_general", comentario="Prueba",
        )
        RegistroVehiculo.objects.filter(pk=registro.pk).update(
            fecha_hora_entrada=entrada, fecha_hora_salida=salida,
        )
        return registro

    def autorizacion(self, recinto=None, **kw):
        datos = {
            "persona": self.persona, "recinto": recinto or self.a, "creada_por": self.admin,
            "vigencia_desde": self.ahora - timedelta(hours=1),
            "vigencia_hasta": self.ahora + timedelta(hours=1), "motivo": "Prueba",
        }
        datos.update(kw)
        return AutorizacionAcceso.objects.create(**datos)

    def test_ocupacion_actual_independiente_de_fecha(self):
        self.persona_registro(self.a, self.inicio - timedelta(days=1))
        self.vehiculo_registro(self.a, self.inicio + timedelta(hours=8))
        self.persona_registro(self.b, self.inicio + timedelta(hours=7), self.inicio + timedelta(hours=11))
        d = construir_dashboard(self.hoy, None, self.ahora)
        self.assertEqual((d["personas_dentro"], d["vehiculos_dentro"]), (1, 1))
        self.assertEqual((d["ingresos"], d["salidas"]), (2, 1))
        anterior = construir_dashboard(self.hoy - timedelta(days=1), None, self.ahora)
        self.assertEqual((anterior["personas_dentro"], anterior["vehiculos_dentro"]), (1, 1))
        self.assertEqual(anterior["ingresos"], 1)

    def test_filtro_recinto_aplica_a_todos_los_indicadores(self):
        self.persona_registro(self.a, self.inicio + timedelta(hours=8))
        self.vehiculo_registro(self.b, self.inicio + timedelta(hours=8))
        self.autorizacion(self.a)
        self.autorizacion(self.b)
        d = construir_dashboard(self.hoy, self.a, self.ahora)
        self.assertEqual((d["personas_dentro"], d["vehiculos_dentro"]), (1, 0))
        self.assertEqual(d["ingresos"], 1)
        self.assertEqual(d["autorizaciones_vigentes"], 1)
        self.assertEqual([r["nombre"] for r in d["recintos"]], [self.a.nombre])
        self.assertEqual({m["recinto"] for m in d["recientes"]}, {self.a.nombre})

    def test_vigencia_excluye_revocadas_consumidas_expiradas_y_programadas(self):
        self.autorizacion()  # válida
        self.autorizacion(consumida_at=self.ahora)
        self.autorizacion(revocada_at=self.ahora)
        self.autorizacion(vigencia_hasta=self.ahora)
        self.autorizacion(vigencia_desde=self.ahora + timedelta(minutes=10))
        self.autorizacion(self.inactivo)
        otra = PersonaAcceso.objects.create(
            nombre="Persona inactiva", identificacion="TEST-DASH-002", tipo_persona="empleado", activo=False,
        )
        self.autorizacion(persona=otra)
        d = construir_dashboard(self.hoy, None, self.ahora)
        self.assertEqual(d["autorizaciones_vigentes"], 1)

    def test_grafico_y_recientes_incluyen_salidas_de_entradas_antiguas(self):
        salida = self.inicio + timedelta(hours=9)
        self.persona_registro(self.a, self.inicio - timedelta(days=1), salida)
        self.vehiculo_registro(self.b, self.inicio + timedelta(hours=8))
        d = construir_dashboard(self.hoy, None, self.ahora)
        self.assertEqual(d["grafico"][4]["ingresos"], 1)
        self.assertEqual(d["grafico"][4]["salidas"], 1)
        self.assertEqual(len(d["grafico"]), 12)
        self.assertEqual([e["accion"] for e in d["recientes"]], ["Salida", "Ingreso"])
        self.assertEqual(d["recientes"][0]["nombre"], self.persona.nombre)

    def test_limite_dia_local_y_recintos_inactivos_o_sin_recinto(self):
        self.persona_registro(self.inactivo, self.inicio)
        self.vehiculo_registro(None, self.inicio - timedelta(minutes=1))
        self.vehiculo_registro(self.a, self.ahora + timedelta(hours=1), patente="TEST456")
        d = construir_dashboard(self.hoy, None, self.ahora)
        self.assertEqual(d["ingresos"], 1)
        self.assertEqual((d["personas_dentro"], d["vehiculos_dentro"]), (1, 1))
        por_nombre = {r["nombre"]: r for r in d["recintos"]}
        self.assertFalse(por_nombre[self.inactivo.nombre]["activo"])
        self.assertEqual(por_nombre["Sin recinto"]["vehiculos"], 1)

    def test_panel_vacio(self):
        d = construir_dashboard(self.hoy, None, self.ahora)
        self.assertEqual((d["personas_dentro"], d["vehiculos_dentro"], d["ingresos"], d["salidas"]), (0, 0, 0, 0))
        self.assertEqual(d["escala"], 1)
        self.assertEqual(d["recientes"], [])
        self.assertEqual(sum(b["ingresos"] for b in d["grafico"]), 0)

    def test_admin_renderiza_dashboard_y_conserva_acceso_a_modelos(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Resumen operativo")
        self.assertContains(response, "Personas dentro")
        self.assertContains(response, reverse("admin:acceso_obra_registroacceso_changelist"))
        self.assertTrue(response.context["orion_dashboard_habilitado"])

    def test_staff_sin_permiso_no_consulta_datos_y_conserva_admin(self):
        self.client.force_login(self.staff)
        with patch("acceso_obra.dashboard.construir_dashboard") as construir:
            response = self.client.get(reverse("admin:index"))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "Resumen operativo")
            construir.assert_not_called()

    def test_no_staff_y_anonimo_no_pueden_acceder(self):
        url = reverse("admin:index")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.no_staff)
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_filtros_invalidos_no_consultan_datos(self):
        self.client.force_login(self.admin)
        with patch("acceso_obra.dashboard.construir_dashboard") as construir:
            for query in ({"fecha": "invalida"}, {"recinto": "99999999"}, {"fecha": "9999-12-31"}, {"fecha": "0001-01-01"}):
                with self.subTest(query=query):
                    response = self.client.get(reverse("admin:index"), query)
                    self.assertContains(response, "Revisa los filtros")
                    self.assertNotContains(response, "Personas dentro")
            construir.assert_not_called()

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from acceso_obra.models import Recinto
from guardias.models import Guardia


class PortalMobileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.guardia = user.objects.create_user(username="guardia_mobile", password="test-password")
        cls.normal = user.objects.create_user(username="normal_mobile", password="test-password")
        cls.recinto = Recinto.objects.create(nombre="Recinto Mobile", codigo="MOBILE-01")
        Guardia.objects.create(
            user=cls.guardia, dni="MOBILE-G1", tipo_contrato="indefinido",
            recinto_asignado=cls.recinto,
        )

    def test_selector_ingresos_requiere_autenticacion(self):
        response = self.client.get(reverse("portal-ingresos"))
        self.assertRedirects(response, reverse("portal-login"))

    def test_selector_ingresos_requiere_guardia(self):
        self.client.force_login(self.normal)
        response = self.client.get(reverse("portal-ingresos"))
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(response, 'class="orion-nav"', status_code=403)

    def test_selector_ingresos_recinto_inactivo(self):
        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])
        self.client.force_login(self.guardia)
        response = self.client.get(reverse("portal-ingresos"))
        self.assertEqual(response.status_code, 403)

    def test_selector_ingresos_enlaces_y_cache(self):
        self.client.force_login(self.guardia)
        response = self.client.get(reverse("portal-ingresos"))
        self.assertContains(response, "Registrar ingreso")
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo", "portal-escaner"):
            self.assertContains(response, reverse(ruta))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.post(reverse("portal-ingresos")).status_code, 405)

    def test_navegacion_y_seccion_activa(self):
        self.client.force_login(self.guardia)
        rutas = (
            ("portal-dashboard", "inicio", "page"),
            ("portal-ingresos", "ingresos", "page"),
            ("portal-ingreso-persona", "ingresos", "location"),
            ("portal-ingreso-vehiculo", "ingresos", "location"),
            ("portal-escaner", "qr", "page"),
            ("portal-salidas", "salidas", "page"),
            ("portal-movimientos", "historial", "page"),
        )
        for ruta, seccion, current in rutas:
            with self.subTest(ruta=ruta):
                response = self.client.get(reverse(ruta))
                self.assertContains(response, 'aria-label="Navegación del guardia"')
                self.assertContains(response, f'data-nav="{seccion}" aria-current="{current}"')
                self.assertContains(response, "aria-current=", count=1)
                self.assertContains(response, self.recinto.nombre)
                for url in ("portal-dashboard", "portal-ingresos", "portal-escaner", "portal-salidas", "portal-movimientos"):
                    self.assertContains(response, reverse(url))

    def test_dashboard_conserva_indicadores(self):
        self.client.force_login(self.guardia)
        response = self.client.get(reverse("portal-dashboard"))
        for valor in ('id="personas"', 'id="vehiculos"', 'id="actualizar"', 'id="estado"'):
            self.assertContains(response, valor)
        self.assertContains(response, reverse("movimientos-activos"))
        self.assertEqual(response.context["resumen"]["personas_dentro"], 0)

    def test_login_sin_navegacion_y_mantiene_pwa(self):
        response = self.client.get(reverse("portal-login"))
        self.assertNotContains(response, 'class="orion-nav"')
        self.assertContains(response, 'rel="manifest"')
        self.assertContains(response, reverse("portal-manifest"))

    def test_cuenta_logout_sigue_protegido_por_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.guardia)
        response = client.get(reverse("portal-dashboard"))
        self.assertContains(response, 'aria-label="Menú de cuenta"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertEqual(client.get(reverse("portal-logout")).status_code, 405)
        self.assertEqual(client.post(reverse("portal-logout")).status_code, 403)

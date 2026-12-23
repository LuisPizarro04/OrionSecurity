from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from acceso_obra.models import Recinto
from guardias.models import Guardia


class IngresosPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="ingreso_guardia")
        cls.normal = get_user_model().objects.create_user(username="ingreso_normal")
        cls.recinto = Recinto.objects.create(nombre="Ingresos", codigo="ING-01")
        Guardia.objects.create(user=cls.usuario, dni="ING-G1", tipo_contrato="indefinido", recinto_asignado=cls.recinto)

    def test_anonimo(self):
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo"):
            self.assertRedirects(self.client.get(reverse(ruta)), reverse("portal-login"))

    def test_sin_guardia(self):
        self.client.force_login(self.normal)
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo"):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 403)

    def test_recinto_inactivo(self):
        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])
        self.client.force_login(self.usuario)
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo"):
            self.assertEqual(self.client.get(reverse(ruta)).status_code, 403)

    def test_persona(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-ingreso-persona"))
        for nombre in ("persona-buscar", "persona-ingreso", "portal-escaner"):
            self.assertContains(r, reverse(nombre))
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertIn("no-store", r["Cache-Control"])

    def test_vehiculo(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-ingreso-vehiculo"))
        self.assertContains(r, reverse("vehiculo-ingreso"))
        self.assertContains(r, "camioneta")
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertIn("no-store", r["Cache-Control"])

    def test_dashboard(self):
        self.client.force_login(self.usuario)
        r = self.client.get(reverse("portal-dashboard"))
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo"):
            self.assertContains(r, reverse(ruta))

    def test_post_no_permitido(self):
        self.client.force_login(self.usuario)
        for ruta in ("portal-ingreso-persona", "portal-ingreso-vehiculo"):
            self.assertEqual(self.client.post(reverse(ruta)).status_code, 405)

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from acceso_obra.models import Recinto
from guardias.models import Guardia


class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.usuario = User.objects.create_user(username="guardia_portal", password="test-password")
        cls.normal = User.objects.create_user(username="normal_portal", password="test-password")
        cls.recinto = Recinto.objects.create(nombre="Recinto Portal", codigo="PORTAL-01")
        Guardia.objects.create(user=cls.usuario, dni="PORTAL-G1", tipo_contrato="indefinido", recinto_asignado=cls.recinto)

    def test_anonimo_redirigido(self):
        self.assertRedirects(self.client.get(reverse("portal-dashboard")), reverse("portal-login"))

    def test_login_visible(self):
        self.assertEqual(self.client.get(reverse("portal-login")).status_code, 200)

    def test_login_guardia(self):
        response = self.client.post(reverse("portal-login"), {"username": self.usuario.username, "password": "test-password"})
        self.assertRedirects(response, reverse("portal-dashboard"))

    def test_login_usuario_normal(self):
        response = self.client.post(reverse("portal-login"), {"username": self.normal.username, "password": "test-password"})
        self.assertContains(response, "No tienes un perfil")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dashboard_usuario_normal(self):
        self.client.force_login(self.normal)
        self.assertEqual(self.client.get(reverse("portal-dashboard")).status_code, 403)

    def test_dashboard_recinto_inactivo(self):
        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("portal-dashboard")).status_code, 403)

    def test_dashboard_guardia(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("portal-dashboard"))
        self.assertContains(response, self.recinto.nombre)
        self.assertEqual(response.context["resumen"]["personas_dentro"], 0)
        self.assertIn("no-store", response["Cache-Control"])

    def test_logout_solo_post(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("portal-logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("portal-logout")), reverse("portal-login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_csrf_login_logout(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("portal-login"), {}).status_code, 403)
        client.force_login(self.usuario)
        self.assertEqual(client.post(reverse("portal-logout")).status_code, 403)

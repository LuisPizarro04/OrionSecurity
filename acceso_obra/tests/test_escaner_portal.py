from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from acceso_obra.models import Recinto
from guardias.models import Guardia

class EscanerPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.guardia = get_user_model().objects.create_user(username="scan_guard")
        cls.normal = get_user_model().objects.create_user(username="scan_normal")
        cls.recinto = Recinto.objects.create(nombre="Scan", codigo="SCAN-01")
        Guardia.objects.create(user=cls.guardia, dni="SCAN-G1", tipo_contrato="indefinido", recinto_asignado=cls.recinto)

    def test_anonimo(self):
        self.assertRedirects(self.client.get(reverse("portal-escaner")), reverse("portal-login"))

    def test_sin_guardia(self):
        self.client.force_login(self.normal)
        self.assertEqual(self.client.get(reverse("portal-escaner")).status_code, 403)

    def test_recinto_inactivo(self):
        self.recinto.activo = False
        self.recinto.save(update_fields=["activo"])
        self.client.force_login(self.guardia)
        self.assertEqual(self.client.get(reverse("portal-escaner")).status_code, 403)

    def test_escaner(self):
        self.client.force_login(self.guardia)
        r = self.client.get(reverse("portal-escaner"))
        self.assertContains(r, reverse("qr-validar"))
        self.assertContains(r, reverse("qr-confirmar"))
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertIn("no-store", r["Cache-Control"])

    def test_dashboard_enlace(self):
        self.client.force_login(self.guardia)
        self.assertContains(self.client.get(reverse("portal-dashboard")), reverse("portal-escaner"))

    def test_post_no_permitido(self):
        self.client.force_login(self.guardia)
        self.assertEqual(self.client.post(reverse("portal-escaner")).status_code, 405)

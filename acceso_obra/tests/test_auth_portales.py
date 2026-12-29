from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import Client, TestCase
from django.urls import reverse

from acceso_obra.models import Recinto
from guardias.models import Guardia


class AuthPortalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(
            username="admin_auth_prueba", password="test-password",
        )
        cls.guardia = User.objects.create_user(
            username="guardia_auth_prueba", password="test-password",
        )
        recinto = Recinto.objects.create(nombre="Recinto Auth", codigo="AUTH-01")
        Guardia.objects.create(
            user=cls.guardia, dni="AUTH-G-01", tipo_contrato="indefinido",
            recinto_asignado=recinto,
        )

    def test_accesos_distintos_y_recursos(self):
        admin = self.client.get(reverse("admin:login"))
        self.assertContains(admin, "Acceso administrativo")
        self.assertContains(admin, reverse("portal-login"))
        self.assertNotContains(admin, 'rel="manifest"')
        portal = self.client.get(reverse("portal-login"))
        self.assertContains(portal, "Acceso de guardias")
        self.assertContains(portal, reverse("admin:login"))
        self.assertContains(portal, 'rel="manifest"')
        self.assertContains(portal, 'rel="apple-touch-icon"')
        self.assertIn("no-store", admin["Cache-Control"])
        self.assertIn("no-store", portal["Cache-Control"])
        for name in ("orion/auth.css", "orion/auth.js"):
            self.assertTrue(finders.find(name))

    def test_login_admin_valido_con_destino(self):
        url = reverse("admin:acceso_obra_recinto_changelist")
        response = self.client.post(reverse("admin:login"), {
            "username": self.admin.username, "password": "test-password", "next": url,
        })
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.admin.pk))

    def test_admin_rechaza_guardia_no_staff(self):
        response = self.client.post(reverse("admin:login"), {
            "username": self.guardia.username, "password": "test-password",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_admin_destino_externo_rechazado(self):
        response = self.client.post(reverse("admin:login"), {
            "username": self.admin.username, "password": "test-password",
            "next": "https://example.invalid/externo",
        })
        self.assertIn(response.status_code, (302, 303))
        self.assertNotIn("example.invalid", response["Location"])

    def test_login_admin_contrasena_incorrecta(self):
        response = self.client.post(reverse("admin:login"), {
            "username": self.admin.username, "password": "incorrecto",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_guardia_conserva_login_operativo(self):
        response = self.client.post(reverse("portal-login"), {
            "username": self.guardia.username, "password": "test-password",
        })
        self.assertRedirects(response, reverse("portal-dashboard"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.guardia.pk))

    def test_logout_admin_regresa_a_admin_y_muestra_aviso(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("admin:logout"), follow=True)
        self.assertRedirects(response, reverse("admin:login"))
        self.assertContains(response, "Sesión cerrada correctamente.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_portal_regresa_al_portal_y_muestra_aviso(self):
        self.client.force_login(self.guardia)
        response = self.client.post(reverse("portal-logout"), follow=True)
        self.assertRedirects(response, reverse("portal-login"))
        self.assertContains(response, "Sesión cerrada correctamente.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_admin_solo_post_con_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        url = reverse("admin:logout")
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        self.assertIn("_auth_user_id", client.session)
        client.get(reverse("admin:index"))
        token = client.cookies["csrftoken"].value
        response = client.post(url, {"csrfmiddlewaretoken": token})
        self.assertRedirects(response, reverse("admin:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", client.session)

    def test_logout_admin_ignora_next_y_cierra_sesion_compartida(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("admin:logout"), {"next": reverse("portal-login")})
        self.assertRedirects(response, reverse("admin:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.get(reverse("portal-dashboard")), reverse("portal-login"))

    def test_portada_se_carga_solo_en_administracion(self):
        from django.templatetags.static import static
        portada_css = static("orion/admin-cover.css")
        admin = self.client.get(reverse("admin:login"))
        self.assertContains(admin, portada_css)
        self.assertContains(admin, "auth-admin-cover")
        self.assertContains(admin, "auth-card-brand")
        portal = self.client.get(reverse("portal-login"))
        self.assertNotContains(portal, portada_css)
        self.assertNotContains(portal, "auth-admin-cover")
        self.assertContains(portal, 'rel="manifest"')

    def test_recursos_portada_disponibles(self):
        from pathlib import Path
        from PIL import Image
        css = finders.find("orion/admin-cover.css")
        foto = finders.find("orion/obra-portada.webp")
        self.assertTrue(css)
        self.assertTrue(foto)
        self.assertIn("obra-portada.webp", Path(css).read_text(encoding="utf-8"))
        with Image.open(foto) as imagen:
            self.assertEqual(imagen.format, "WEBP")
            self.assertGreaterEqual(imagen.width, 1500)

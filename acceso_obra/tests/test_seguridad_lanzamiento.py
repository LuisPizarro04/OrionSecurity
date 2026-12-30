from datetime import timedelta
from unittest.mock import patch

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from acceso_obra.models import Recinto
from guardias.models import Guardia


class SeguridadLanzamientoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("admin_lanzamiento", password="prueba_seguridad_908!")
        cls.guard = get_user_model().objects.create_user("guardia_lanzamiento", password="prueba_seguridad_908!")
        recinto = Recinto.objects.create(nombre="Obra de prueba", codigo="SEC-TEST")
        Guardia.objects.create(user=cls.guard, dni="SEC-GUARD", tipo_contrato="indefinido", recinto_asignado=recinto)

    @override_settings(PRODUCTION=True)
    def test_api_legada_no_disponible_ni_admin(self):
        self.client.force_login(self.admin)
        for url in ("/api/users/login/", "/api/v1/guardias/", "/api/v1/acceso_obra/",
                    "/api/v1/acceso_obra/PersonaAcceso/", "/api/v1/acceso_obra/RegistroAcceso/",
                    "/api/v1/libro_novedades/", "/api/v1/notificaciones/", "/api/v1/turnos/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post("/api/users/login/", {"username":self.admin.username,
                     "password":"prueba_seguridad_908!"}).status_code, 404)

    @override_settings(PRODUCTION=True)
    def test_api_portal_conserva_permisos_y_no_cache(self):
        self.assertEqual(self.client.get(reverse("movimientos-activos")).status_code, 403)
        self.client.force_login(self.guard)
        response = self.client.get(reverse("movimientos-activos"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("camera=(self)", response["Permissions-Policy"])

    def test_bloqueo_compartido_admin_guardia_y_recuperacion(self):
        datos = {"username":self.guard.username, "password":"incorrecta-no-almacenar"}
        for _ in range(4):
            self.assertEqual(self.client.post(reverse("portal-login"), datos).status_code, 200)
        self.assertEqual(self.client.post(reverse("admin:login"), datos).status_code, 429)
        datos["password"] = "prueba_seguridad_908!"
        r = self.client.post(reverse("portal-login"), datos)
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "temporalmente limitado", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)
        for intento in AccessAttempt.objects.all():
            self.assertNotIn("incorrecta-no-almacenar", intento.post_data)
            self.assertNotIn("prueba_seguridad_908!", intento.post_data)
        # Distinta cuenta no bloqueada, incluso desde la misma IP.
        r = self.client.post(reverse("admin:login"), {"username":self.admin.username,
                        "password":"prueba_seguridad_908!"})
        self.assertEqual(r.status_code, 302)
        self.client.logout()
        AccessAttempt.objects.update(attempt_time=timezone.now()-timedelta(minutes=16))
        r = self.client.post(reverse("portal-login"), datos)
        self.assertEqual(r.status_code, 302)

    def test_recursos_locales(self):
        self.client.force_login(self.guard)
        r = self.client.get(reverse("portal-escaner"))
        self.assertContains(r, "vendor/html5-qrcode-2.3.8/html5-qrcode.min.js")
        self.assertContains(r, "vendor/bootstrap-5.3.3/bootstrap.min.css")
        self.assertNotContains(r, "cdn.jsdelivr.net")
        for path in ("html5-qrcode-2.3.8/html5-qrcode.min.js", "bootstrap-5.3.3/bootstrap.min.css"):
            self.assertTrue(finders.find("acceso_obra/vendor/"+path))

    def test_salud_sin_datos_sensibles(self):
        r = self.client.get(reverse("healthz"))
        self.assertEqual(r.json(), {"estado":"ok"})
        self.assertIn("no-store", r["Cache-Control"])
        with patch("OrionSecurity.seguridad.connection.cursor", side_effect=OperationalError("secreto interno")):
            r = self.client.get(reverse("healthz"))
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json(), {"estado":"no_disponible"})
        self.assertEqual(self.client.post(reverse("healthz")).status_code, 405)

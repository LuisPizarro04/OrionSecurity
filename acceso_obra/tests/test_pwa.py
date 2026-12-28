from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse
from PIL import Image


class PortalPWATests(TestCase):
    def test_manifest_publico_instalable(self):
        response = self.client.get(reverse("portal-manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        manifest = response.json()
        self.assertEqual(manifest["name"], "OrionSecurity")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], reverse("portal-inicio"))
        self.assertEqual(manifest["scope"], reverse("portal-inicio"))
        self.assertEqual(manifest["id"], reverse("portal-dashboard"))
        self.assertEqual({icon["sizes"] for icon in manifest["icons"]}, {"192x192", "512x512"})
        self.assertIn("maskable", {icon["purpose"] for icon in manifest["icons"]})

    def test_manifest_solo_metodos_seguros(self):
        self.assertEqual(self.client.post(reverse("portal-manifest")).status_code, 405)

    def test_login_enlaza_manifest_e_icono_apple(self):
        response = self.client.get(reverse("portal-login"))
        self.assertContains(response, 'rel="manifest"')
        self.assertContains(response, reverse("portal-manifest"))
        self.assertContains(response, 'rel="apple-touch-icon"')
        self.assertIn("no-store", response["Cache-Control"])

    def test_inicio_conserva_autenticacion(self):
        self.assertRedirects(self.client.get(reverse("portal-inicio")), reverse("portal-login"))
        self.assertRedirects(self.client.get(reverse("portal-dashboard")), reverse("portal-login"))

    def test_iconos_png_disponibles(self):
        for name, size in (
            ("icon-192.png", 192),
            ("icon-512.png", 512),
            ("icon-maskable-512.png", 512),
            ("apple-touch-icon.png", 180),
        ):
            with self.subTest(name=name):
                path = finders.find("acceso_obra/pwa/" + name)
                self.assertTrue(path)
                with Image.open(Path(path)) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(image.size, (size, size))
